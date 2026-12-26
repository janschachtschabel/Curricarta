"""What a curriculum is counted by on the map set by hand (plan M4 A1, app/api/facets.py): by the editors
alone, on a draft and on a frozen document, on the revision read; what the body names, and nothing else."""

import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from tests.api.interpreted import BASE, editor, stranger
from tests.api.test_documents import PUBLIC, a_conversion, an_account, rows, url
from tests.api.test_publication import refused
from tests.api.test_sources_edit import until_waiting
from tests.db.l1 import add_document, add_specification, publish
from tests.support import lock_held, make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["editor", "stranger", "url"]  # the fixtures, shared

type Header = dict[str, str]
AUDITED = "SELECT action, subject, details FROM audit_log WHERE action = 'facet.set' ORDER BY at, id"


@pytest.fixture
def client(url: str, tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(database_url=url, storage_dir=tmp_path, iri_base=BASE)
    with selector_client(create_app(settings), base_url=PUBLIC) as opened:
        yield opened


@pytest.fixture
def held(url: str) -> tuple[UUID, UUID, Header]:
    """A draft with a curriculum, and its owner, who is no editor."""
    owner, header = an_account(url)
    made = a_conversion(url, owner)
    with psycopg.connect(url, autocommit=True) as connection:
        document = add_document(connection, made, title="Lehrplan")
        specification = add_specification(
            connection, document, title="Klassen 5\u201310", field_text="Physik"
        )
    return document, specification, header


def at(document: UUID, specification: UUID) -> str:
    return f"/api/v1/documents/{document}/facets/{specification}"


def test_an_editor_sets_what_the_body_names_on_a_draft_and_on_a_frozen_document(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    document, specification, _ = held
    path = at(document, specification)

    first = client.put(path, headers=editor, json={"revision": None, "subject": "chemie"})

    assert first.status_code == 200, first.text
    assert first.json() == {
        "specification_id": str(specification), "revision": 1,
        "subject": "chemie", "subject_basis": "human",
        "grades": {"grade_from": 5, "grade_to": 10}, "grades_basis": "wording",
        "stages": ["lower_secondary"], "stages_basis": "wording",
        "school_forms": [], "forms_basis": "none", "disagrees": [],
    }  # fmt: skip

    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE document SET iri = 'https://example.org/doc/1', frozen_at = now() WHERE id = %s",
            (document,),
        )
        publish(connection, document)
    second = client.put(path, headers=editor, json={
        "revision": 1, "subject": None, "grades": {"grade_from": 1, "grade_to": 4},
        "school_forms": ["realschule", "grundschule"],
    })  # fmt: skip

    told = second.json()
    assert (second.status_code, told["revision"]) == (200, 2), second.text
    assert (told["subject"], told["subject_basis"]) == ("physik", "wording")
    assert (told["stages"], told["grades_basis"]) == (["primary"], "human")
    assert told["school_forms"] == ["grundschule", "realschule"]  # each once, in the list's order
    # by the names of the facts and the row, never by what was set
    subject = f"document:{document}"
    assert rows(url, AUDITED) == [
        ("facet.set", subject,
         {"specification": str(specification), "revision": 1, "facts": ["subject"]}),
        ("facet.set", subject,
         {"specification": str(specification), "revision": 2,
          "facts": ["grades", "school_forms", "subject"]}),
    ]  # fmt: skip


def test_what_the_body_leaves_out_stays_by_hand(
    client: TestClient, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    path = at(*held[:2])
    by_hand = {"subject": "chemie", "stages": ["primary"], "school_forms": [],
               "grades": {"grade_from": 5, "grade_to": 6}}  # fmt: skip
    client.put(path, headers=editor, json={"revision": None} | by_hand)

    told = client.put(path, headers=editor, json={"revision": 1, "subject": "biologie"}).json()

    assert (told["revision"], told["subject"]) == (2, "biologie")
    assert {name: told[name] for name in by_hand} == by_hand | {"subject": "biologie"}
    assert {told[f"{fact}_basis"] for fact in ("subject", "grades", "stages", "forms")} == {"human"}


def test_none_by_hand_stays_apart_from_back_to_the_rule(
    client: TestClient, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    path = at(*held[:2])

    none = client.put(path, headers=editor, json={"revision": None, "subject": "none", "grades": "none"})
    told = none.json()
    assert (none.status_code, told["subject"], told["subject_basis"]) == (200, None, "human"), none.text
    assert (told["grades"], told["grades_basis"], told["stages"]) == (None, "human", [])

    # it stays as it is read again and another fact is set
    told = client.put(path, headers=editor, json={"revision": 1, "school_forms": ["gymnasium"]}).json()
    assert (told["revision"], told["subject"], told["subject_basis"]) == (2, None, "human")
    assert (told["grades"], told["grades_basis"]) == (None, "human")

    back = client.put(path, headers=editor, json={"revision": 2, "subject": None, "grades": None}).json()
    assert (back["subject"], back["subject_basis"], back["grades_basis"]) == ("physik", "wording", "wording")


def test_two_first_changes_at_once_by_two_replicas_are_one(
    url: str, tmp_path: Path, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    # both read that there was no row: the one that comes second is told of the first
    path = at(*held[:2])
    answers: list[Any] = []

    def send(client: TestClient, subject: str) -> None:
        answers.append(client.put(path, headers=editor, json={"revision": None, "subject": subject}))

    first, second = (create_app(make_settings(database_url=url, storage_dir=tmp_path)) for _ in range(2))
    with selector_client(first, base_url=PUBLIC) as one, selector_client(second, base_url=PUBLIC) as other:
        # an app builds its routes at its first request, and two at once in one process fail in pydantic
        for client in (one, other):
            assert client.get(f"/api/v1/documents/{held[0]}", headers=editor).status_code == 200
        sending = [
            threading.Thread(target=send, args=args) for args in ((one, "chemie"), (other, "biologie"))
        ]
        with lock_held(url, "LOCK audit_log IN EXCLUSIVE MODE", at_most_s=30):
            for each in sending:
                each.start()
            until_waiting(url, 2)
        for each in sending:
            each.join(30)

    assert sorted(answer.status_code for answer in answers) == [200, 409], [each.text for each in answers]
    assert len(rows(url, AUDITED)) == 1


def test_what_changes_nothing_is_not_noted(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    path = at(*held[:2])

    for body in ({"revision": None}, {"revision": None, "subject": None}):
        answer = client.put(path, headers=editor, json=body)
        assert (answer.status_code, answer.json()["revision"]) == (200, None), answer.text

    assert rows(url, AUDITED) == []


def test_a_facet_read_before_another_s_change_is_refused_with_what_stands(
    client: TestClient, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    path = at(*held[:2])
    first = client.put(path, headers=editor, json={"revision": None, "subject": "chemie"})

    late = client.put(path, headers=editor, json={"revision": None, "subject": "biologie"})

    assert refused(late) == (409, "stale_revision")
    assert late.json()["details"]["current"] == first.json()


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"subject": "alchemie"}, "subject"),
        ({"subject": "Physik"}, "subject"),
        ({"stages": ["primary", "kindergarten"]}, "stages"),
        ({"stages": ["none"]}, "stages"),
        ({"school_forms": ["msa"]}, "school_forms"),
        ({"grades": {"grade_from": 10, "grade_to": 5}}, "grades"),
        ({"grades": {"grade_from": 5, "grade_to": 14}}, "grades"),
    ],
)
def test_a_value_of_no_list_is_refused(
    client: TestClient,
    url: str,
    editor: Header,
    held: tuple[UUID, UUID, Header],
    body: dict[str, Any],
    field: str,
) -> None:
    answer = client.put(at(*held[:2]), headers=editor, json={"revision": None} | body)

    assert refused(answer) == (422, "invalid_field")
    assert answer.json()["details"] == {"field": field, "problem": "not_offered"}
    assert rows(url, "SELECT * FROM specification_facet") == []


def test_the_editors_alone_set_it(
    client: TestClient, url: str, editor: Header, stranger: Header, held: tuple[UUID, UUID, Header]
) -> None:
    document, specification, owner = held
    body = {"revision": None, "subject": "chemie"}

    assert refused(client.put(at(document, specification), headers=owner, json=body)) == (403, "not_editor")
    assert refused(client.put(at(document, specification), headers=stranger, json=body)) == (
        404,
        "no_document",
    )
    assert refused(client.put(at(uuid4(), specification), headers=editor, json=body)) == (404, "no_document")
    # of this document, not of any
    assert refused(client.put(at(document, uuid4()), headers=editor, json=body)) == (404, "no_specification")
    assert rows(url, "SELECT * FROM specification_facet") == []
