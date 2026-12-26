"""A document's work and metadata through the API (plan M1 9.6, Paket 9b H3, H4): the editors set its
work - one there is or one made -, its owner and the editors its issuer, edition and title; neither on
a frozen document or beside its job, nor what its IRI is made of once it has one."""

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import documents as documents_api
from tests.api.test_document_tree import a_document
from tests.api.test_documents import an_account, client, rows, url

pytestmark = pytest.mark.pg
__all__ = ["client", "url"]  # the fixtures, shared with test_documents

PHYSICS = {"title": "Lehrplan Physik", "region": "DE-NW", "short_title": "lp-physik"}
IRI = "https://example.org/kk/doc/de-nw/ministerium/lp-physik/2024"


def named(url: str, document: str, *, frozen: bool = False) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE document SET iri = %s, frozen_at = CASE WHEN %s THEN now() END WHERE id = %s",
            (IRI, frozen, document),
        )


def test_an_editor_makes_the_document_s_work_and_sets_one_there_is_on_another(
    client: TestClient, url: str
) -> None:
    document, _ = a_document(client, url)
    other, _ = a_document(client, url, name="Lehrkraft 2", digest=b"\x02" * 32)
    editor_id, editor = an_account(url, "Redaktion", ("redaktion",))

    made = client.patch(f"/api/v1/documents/{document}/work", headers=editor, json=PHYSICS)
    [(work,)] = rows(url, "SELECT id FROM work")
    again = client.patch(f"/api/v1/documents/{other}/work", headers=editor, json={"work_id": str(work)})

    assert (made.status_code, made.json()["id"]) == (200, document), made.text
    assert again.status_code == 200, again.text
    assert rows(url, "SELECT title, region, short_title, owner_id FROM work") == [
        ("Lehrplan Physik", "DE-NW", "lp-physik", editor_id)
    ]
    assert rows(url, "SELECT count(*) FROM document WHERE work_id = %s", work) == [(2,)]
    assert rows(url, "SELECT subject, details->>'work', details->>'made' FROM audit_log"
                     " WHERE action = 'document.work' ORDER BY id") == [
        (f"document:{document}", str(work), "true"), (f"document:{other}", str(work), "false"),
    ]  # fmt: skip


def test_a_work_is_the_editors_to_set_and_refused_as_it_may_not_be(client: TestClient, url: str) -> None:
    document, owner = a_document(client, url)
    _, editor = an_account(url, "Redaktion", ("redaktion",))
    _, stranger = an_account(url, "Fremde")
    path = f"/api/v1/documents/{document}/work"

    by_owner = client.patch(path, headers=owner, json=PHYSICS)
    by_stranger = client.patch(path, headers=stranger, json=PHYSICS)
    nowhere = client.patch(path, headers=editor, json={"work_id": str(uuid.uuid4())})
    both = client.patch(path, headers=editor, json=PHYSICS | {"work_id": str(uuid.uuid4())})
    no_country = client.patch(path, headers=editor, json=PHYSICS | {"region": "Nordrhein-Westfalen"})
    unknown_country = client.patch(path, headers=editor, json=PHYSICS | {"region": "DE-XX"})
    unstorable = client.patch(path, headers=editor, json=PHYSICS | {"title": "Lehrplan\u0000Physik"})
    named(url, document)
    is_named = client.patch(path, headers=editor, json=PHYSICS)

    assert (by_owner.status_code, by_owner.json()["code"]) == (403, "not_editor")
    assert (by_stranger.status_code, by_stranger.json()["code"]) == (404, "no_document")
    assert (nowhere.status_code, nowhere.json()["code"]) == (404, "no_work")
    assert [answer.status_code for answer in (both, no_country)] == [422, 422]
    assert [(answer.status_code, answer.json()["code"], answer.json()["details"]) for answer in (
        unknown_country, unstorable,
    )] == [
        (422, "invalid_field", {"field": "region", "problem": "not_offered"}),
        (422, "invalid_field", {"field": "title", "problem": "not_storable"}),
    ]  # fmt: skip
    assert (is_named.status_code, is_named.json()["code"]) == (409, "named")
    assert rows(url, "SELECT count(*) FROM work") == [(0,)]


def test_the_owner_sets_the_metadata_and_an_omitted_one_stays(client: TestClient, url: str) -> None:
    document, owner = a_document(client, url)
    path = f"/api/v1/documents/{document}"

    first = client.patch(
        path, headers=owner, json={"issuer": "Ministerium", "edition": "2024", "title": "Physik"}
    )
    second = client.patch(path, headers=owner, json={"edition": None})
    same = client.patch(path, headers=owner, json={"edition": None})  # no change: not audited

    assert (first.status_code, second.status_code, same.status_code) == (200, 200, 200), first.text
    assert rows(url, "SELECT issuer, edition, title, edited_at IS NOT NULL FROM document WHERE id = %s",
                document) == [("Ministerium", None, "Physik", True)]  # fmt: skip
    assert rows(
        url, "SELECT details->'fields' FROM audit_log WHERE action = 'document.edit' ORDER BY id"
    ) == [(["edition", "issuer", "title"],), (["edition"],)]


def test_metadata_are_refused_as_they_may_not_be_set(client: TestClient, url: str) -> None:
    document, owner = a_document(client, url)
    _, stranger = an_account(url, "Fremde")
    path = f"/api/v1/documents/{document}"

    too_long = client.patch(path, headers=owner, json={"issuer": "x" * 501})
    unknown = client.patch(path, headers=owner, json={"short_title": "lp"})
    by_stranger = client.patch(path, headers=stranger, json={"title": "Neu"})
    named(url, document)
    is_named = client.patch(path, headers=owner, json={"edition": "2025"})
    retitled = client.patch(path, headers=owner, json={"title": "Neu"})

    assert (too_long.status_code, too_long.json()["details"]) == (
        422, {"field": "issuer", "problem": "too_long"},
    )  # fmt: skip
    assert (unknown.status_code, unknown.json()["code"]) == (422, "validation_failed")
    assert (by_stranger.status_code, by_stranger.json()["code"]) == (404, "no_document")
    assert (is_named.status_code, is_named.json()["code"]) == (409, "named")
    assert retitled.status_code == 200, retitled.text


def test_neither_is_set_on_a_frozen_document_or_beside_its_job(client: TestClient, url: str) -> None:
    busy, owner = a_document(client, url, ended=False)
    _, editor = an_account(url, "Redaktion", ("redaktion",))
    frozen, _ = a_document(client, url, name="Lehrkraft 2", digest=b"\x02" * 32)
    named(url, frozen, frozen=True)

    answers = {
        (document, kind): client.patch(path, headers=editor, json=body)
        for document in (busy, frozen)
        for kind, path, body in (
            ("work", f"/api/v1/documents/{document}/work", PHYSICS),
            ("metadata", f"/api/v1/documents/{document}", {"title": "Neu"}),
        )
    }

    assert {key: (answer.status_code, answer.json()["code"]) for key, answer in answers.items()} == {
        (busy, "work"): (409, "job_open"),
        (busy, "metadata"): (409, "job_open"),
        (frozen, "work"): (409, "frozen"),
        (frozen, "metadata"): (409, "frozen"),
    }
    assert (
        client.patch(f"/api/v1/documents/{busy}", headers=owner, json={"title": "Neu"}).json()["details"]
        != {}
    )


def test_an_edition_is_set_to_supersede_a_frozen_one_of_its_work_and_said(
    client: TestClient, url: str
) -> None:
    older, _ = a_document(client, url)
    newer, owner = a_document(client, url, name="Lehrkraft 2", digest=b"\x02" * 32)
    _, editor = an_account(url, "Redaktion", ("redaktion",))
    client.patch(f"/api/v1/documents/{older}/work", headers=editor, json=PHYSICS)
    [(work,)] = rows(url, "SELECT id FROM work")
    client.patch(f"/api/v1/documents/{newer}/work", headers=editor, json={"work_id": str(work)})
    client.patch(f"/api/v1/documents/{older}", headers=editor, json={"edition": "2019"})
    named(url, older, frozen=True)
    path = f"/api/v1/documents/{newer}"

    # the owner of the newer reads no document of another's: one there is not, said alike
    hidden = client.patch(path, headers=owner, json={"supersedes": older})
    nowhere = client.patch(path, headers=owner, json={"supersedes": str(uuid.uuid4())})
    set_now = client.patch(path, headers=editor, json={"supersedes": older})
    read = client.get(path, headers=owner)

    for refused in (hidden, nowhere):
        assert (refused.status_code, refused.json()["code"], refused.json()["details"]) == (
            422, "invalid_field", {"field": "supersedes", "problem": "not_offered"},
        )  # fmt: skip
    assert set_now.status_code == 200, set_now.text
    said = {"id": older, "iri": IRI, "edition": "2019"}
    # nor is it named to them now: only to who reads it
    assert (set_now.json()["supersedes"], read.json()["supersedes"]) == (said, None)
    assert rows(
        url, "SELECT details->'fields' FROM audit_log WHERE action = 'document.edit' AND subject = %s",
        f"document:{newer}",
    ) == [(["supersedes"],)]  # fmt: skip
    cleared = client.patch(path, headers=editor, json={"supersedes": None})
    assert (cleared.status_code, cleared.json()["supersedes"]) == (200, None)
    assert client.get(f"/api/v1/documents/{older}", headers=editor).json()["supersedes"] is None


def test_the_list_by_work_gives_the_work_s_documents_the_caller_reads_however_many_are_listed(
    client: TestClient, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # all of them, past the cap of the list: the editions an edition may supersede are asked so
    monkeypatch.setattr(documents_api, "MOST_LISTED", 1)
    first, owner = a_document(client, url)
    second, _ = a_document(client, url, name="Lehrkraft 2", digest=b"\x02" * 32)
    elsewhere, _ = a_document(client, url, name="Lehrkraft 3", digest=b"\x03" * 32)
    _, editor = an_account(url, "Redaktion", ("redaktion",))
    _, stranger = an_account(url, "Fremde")
    client.patch(f"/api/v1/documents/{first}/work", headers=editor, json=PHYSICS)
    [(work,)] = rows(url, "SELECT id FROM work")
    client.patch(f"/api/v1/documents/{second}/work", headers=editor, json={"work_id": str(work)})
    client.patch(
        f"/api/v1/documents/{elsewhere}/work", headers=editor, json=PHYSICS | {"short_title": "lp-x"}
    )

    def listed(who: dict[str, str], work_id: object) -> list[str]:
        answer = client.get("/api/v1/documents", headers=who, params={"work_id": str(work_id)})
        assert answer.status_code == 200, answer.text
        return sorted(item["id"] for item in answer.json())

    assert listed(editor, work) == sorted([first, second])
    assert listed(owner, work) == [first]
    assert listed(stranger, work) == []
    assert listed(editor, uuid.uuid4()) == []
    assert len(client.get("/api/v1/documents", headers=editor).json()) == 1  # the cap, without a work


def test_the_countries_are_put_right_until_it_is_frozen_named_or_not(client: TestClient, url: str) -> None:
    document, owner = a_document(client, url)
    path = f"/api/v1/documents/{document}"
    named(url, document)  # a draft copy of a published one: its IRI holds the work's country, not its own

    moved = client.patch(path, headers=owner, json={"regions": ["DE-HE", "DE-BY", "DE-HE"]})
    same = client.patch(path, headers=owner, json={"regions": ["DE-HE", "DE-BY"]})  # not audited
    unknown = client.patch(path, headers=owner, json={"regions": ["DE-XX"]})
    none = client.patch(path, headers=owner, json={"regions": None})
    named(url, document, frozen=True)
    frozen = client.patch(path, headers=owner, json={"regions": ["DE-BY"]})

    assert (moved.status_code, moved.json()["regions"], moved.json()["iri"]) == (200, ["DE-HE", "DE-BY"], IRI)
    assert (same.status_code, none.json()["regions"]) == (200, [])
    assert (unknown.status_code, unknown.json()["details"]) == (
        422, {"field": "regions", "problem": "not_offered"},
    )  # fmt: skip
    assert (frozen.status_code, frozen.json()["code"]) == (409, "frozen")
    assert rows(
        url, "SELECT details->'fields' FROM audit_log WHERE action = 'document.edit' ORDER BY id"
    ) == [(["regions"],), (["regions"],)]
    assert rows(url, "SELECT edited_at IS NOT NULL FROM document WHERE id = %s", document) == [(True,)]


def test_countries_set_by_another_since_are_not_written_over(client: TestClient, url: str) -> None:
    document, owner = a_document(client, url)
    path = f"/api/v1/documents/{document}"
    assert client.patch(path, headers=owner, json={"regions": ["DE-HE", "DE-BY"]}).status_code == 200

    late = client.patch(
        path, headers=owner, json={"regions": ["DE-SN"], "instead_of": {"regions": ["DE-NW"]}}
    )
    unseen = client.patch(path, headers=owner, json={"regions": ["DE-SN"], "instead_of": {"regions": None}})

    for refused in (late, unseen):
        assert (refused.status_code, refused.json()["code"]) == (409, "metadata_changed")
        assert refused.json()["details"] == {"now": {"regions": ["DE-HE", "DE-BY"]}}
    # whatever the order they are named in; a repeat changes nothing, and is no conflict
    seen = {"regions": ["DE-SN"], "instead_of": {"regions": ["DE-BY", "DE-HE"]}}
    for _ in range(2):
        assert client.patch(path, headers=owner, json=seen).status_code == 200
    assert rows(url, "SELECT regions FROM document") == [(["DE-SN"],)]


def test_an_edition_superseded_that_another_chose_since_is_not_written_over(
    client: TestClient, url: str
) -> None:
    newer, owner = a_document(client, url)
    _, editor = an_account(url, "Redaktion", ("redaktion",))
    client.patch(f"/api/v1/documents/{newer}/work", headers=editor, json=PHYSICS)
    [(work,)] = rows(url, "SELECT id FROM work")
    older = []
    for number in (2, 3):
        document, _ = a_document(client, url, name=f"Lehrkraft {number}", digest=bytes([number]) * 32)
        client.patch(f"/api/v1/documents/{document}/work", headers=editor, json={"work_id": str(work)})
        with psycopg.connect(url, autocommit=True) as connection:
            connection.execute(
                "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s", (f"{IRI}/{number}", document)
            )
        older.append(document)
    path = f"/api/v1/documents/{newer}"
    first = {"supersedes": older[0], "instead_of": {"supersedes": None}}
    for _ in range(2):  # a repeat changes nothing, and is no conflict
        assert client.patch(path, headers=editor, json=first).status_code == 200

    late = client.patch(
        path, headers=editor, json={"supersedes": older[1], "instead_of": {"supersedes": None}}
    )
    emptied = client.patch(path, headers=editor, json={"supersedes": None, "instead_of": first["instead_of"]})

    for refused in (late, emptied):
        assert (refused.status_code, refused.json()["code"]) == (409, "metadata_changed"), refused.text
        assert refused.json()["details"] == {"now": {"supersedes": older[0]}}
    # its owner reads neither: the page shows them none, and the answer names none
    asked = {"title": "Neu", "instead_of": {"supersedes": older[1]}}
    unread = client.patch(path, headers=owner, json=asked)
    assert (unread.status_code, unread.json()["details"]) == (409, {"now": {"supersedes": None}})
    shown = client.patch(path, headers=owner, json=asked | {"instead_of": {"supersedes": None}})
    assert shown.status_code == 200, shown.text
    seen = {"supersedes": older[1], "instead_of": {"supersedes": older[0]}}
    assert client.patch(path, headers=editor, json=seen).json()["supersedes"]["id"] == older[1]
