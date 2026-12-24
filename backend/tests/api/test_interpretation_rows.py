"""A statement's interpretation through the API (app/api/interpretation_rows.py; plan M3b F2): read with its
links, reviewed and linked otherwise by who may edit the document, each on the revision it was read at."""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.interpretation_rows import MOST_REVIEWED
from tests.api.interpreted import Interpreted, a_document, editor, interpreting, made, stranger
from tests.api.test_documents import client, rows, url
from tests.db.concept_rows import OP, add_competency, add_concept, merge
from tests.db.interpretation_rows import add_link
from tests.db.l1 import CV, add_statement

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared


def at(made: Interpreted) -> str:
    return f"/api/v1/documents/{made.document}/interpretation"


def read(client: TestClient, made: Interpreted) -> dict[str, Any]:
    answer = client.get(f"{at(made)}/statements/{made.statement}", headers=made.header)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def linked(
    client: TestClient, made: Interpreted, concept: UUID, kind: str = "decomposition", **beside: Any
) -> Any:
    holder = {"kind": kind, "id": str(getattr(made, kind))}
    body = {"holder": holder, "concept_id": str(concept)} | beside
    return client.put(f"{at(made)}/links", headers=made.header, json=body)


def review(client: TestClient, made: Interpreted, *items: tuple[str, UUID, int], status: str) -> Any:
    body = {
        "status": status,
        "items": [{"kind": kind, "id": str(row), "revision": revision} for kind, row, revision in items],
    }
    return client.post(f"{at(made)}/review", headers=made.header, json=body)


def test_a_statement_is_read_with_its_decompositions_and_links(
    client: TestClient, url: str, made: Interpreted
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        former, concept = add_concept(connection, made.document, "Plan"), add_concept(connection, None)
        merge(connection, former, concept)
        connection.execute(
            "UPDATE decomposition SET operator_iri = %s, checks = '{part_not_verbatim}'", (OP + "planen",)
        )
        link = add_link(
            connection, made.document, "decomposition_id", made.decomposition, former, confidence=0.7,
            candidate_rank=2, mention_text="Arbeit",
        )  # fmt: skip
        beside = add_link(connection, made.document, "statement_id", made.statement, concept)

    told = read(client, made)

    (decomposition,), (of_statement,) = told["decompositions"], told["links"]
    assert told["statement_id"] == str(made.statement)
    assert {name: decomposition[name] for name in (
        "id", "revision", "action_text", "object_text", "checks", "confidence", "stale", "applies",
        "review_status", "origin",
    )} == {
        "id": str(made.decomposition), "revision": 1, "action_text": "planen", "object_text": "ihre Arbeit",
        "checks": ["part_not_verbatim"], "confidence": "high", "stale": False, "applies": True,
        "review_status": CV + "rev_proposed", "origin": CV + "orig_model",
    }  # fmt: skip
    assert told["labels"][decomposition["operator_iri"]] == "planen"
    (of_decomposition,) = decomposition["links"]
    # what the concept chosen was merged into since is what the link names
    assert of_decomposition["concept"] == {
        "id": str(concept), "concept_class": "content", "label": "Stromstärke", "qualifier": "",
        "state": "confirmed",
    }  # fmt: skip
    assert (of_decomposition["id"], of_decomposition["confidence"], of_decomposition["mention_text"]) == (
        str(link), "middle", "Arbeit",
    )  # fmt: skip
    assert (of_statement["id"], of_statement["confidence"]) == (str(beside), None)

    # its wording changed since
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE statement SET text_hash = %s", ("0" * 64,))
    assert read(client, made)["decompositions"][0]["stale"] is True


def test_a_statement_of_another_document_is_none_here(
    client: TestClient, url: str, made: Interpreted
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)

    answer = client.get(f"{at(made)}/statements/{other.statement}", headers=made.header)

    assert (answer.status_code, answer.json()["code"]) == (404, "no_statement")
    # nor are its rows this one's to review
    refused = review(client, made, ("decomposition", other.decomposition, 1), status="confirmed")
    assert (refused.status_code, refused.json()["code"]) == (409, "stale_revision")


def test_rows_are_reviewed_all_or_none(client: TestClient, url: str, made: Interpreted) -> None:
    # by the owner as by the editors, with the service's switch off
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)
        link = add_link(connection, made.document, "decomposition_id", made.decomposition, concept)

    done = review(client, made, ("decomposition", made.decomposition, 1), ("concept_link", link, 1),
                  status="confirmed")  # fmt: skip

    assert done.status_code == 200, done.text
    assert done.json() == {
        "revisions": [{"id": str(made.decomposition), "revision": 2}, {"id": str(link), "revision": 2}]
    }
    audited = "SELECT subject, details FROM audit_log WHERE action = 'interpretation.review'"
    assert rows(url, audited) == [(f"document:{made.document}", {"status": "confirmed", "items": 2})]

    gone = uuid4()
    stale = review(client, made, ("decomposition", made.decomposition, 2), ("concept_link", link, 1),
                   ("concept_link", gone, 1), status="rejected")  # fmt: skip
    assert (stale.status_code, stale.json()["code"]) == (409, "stale_revision")
    told = {row["id"]: (row["kind"], row["current"]) for row in stale.json()["details"]["stale"]}
    assert told == {str(link): ("concept_link", 2), str(gone): ("concept_link", None)}
    assert rows(url, "SELECT revision FROM decomposition") == [(2,)]


def test_a_person_links_another_concept(client: TestClient, url: str, made: Interpreted) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        wrong, right = add_concept(connection, None), add_concept(connection, None, "Arbeit")
        link = add_link(connection, made.document, "decomposition_id", made.decomposition, wrong)

    replaced = linked(client, made, right, replaces={"id": str(link), "revision": 1})

    assert replaced.status_code == 200, replaced.text
    ((decomposition,), new) = read(client, made)["decompositions"], replaced.json()["id"]
    states = {row["id"]: (row["review_status"], row["origin"]) for row in decomposition["links"]}
    assert states == {
        str(link): (CV + "rev_rejected", CV + "orig_model"),
        new: (CV + "rev_confirmed", CV + "orig_human"),
    }
    audited = "SELECT subject, details FROM audit_log WHERE action = 'interpretation.link'"
    assert rows(url, audited) == [
        (f"document:{made.document}", {"link": new, "concept": str(right), "replaces": str(link)})
    ]
    again = linked(client, made, right, replaces={"id": str(link), "revision": 1})
    assert (again.status_code, again.json()["code"]) == (409, "stale_revision")
    assert again.json()["details"] == {"stale": [{"kind": "concept_link", "id": str(link), "current": 2}]}


def test_what_cannot_be_linked_is_refused_by_name(client: TestClient, url: str, made: Interpreted) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)
        private = add_concept(connection, other.document, "Geheimes")
        down = add_concept(connection, made.document, "Falsches", review_status_iri=CV + "rev_rejected")
        area = add_concept(connection, None, "Physik", concept_class="area")
        teacher = add_statement(
            connection, made.document, made.node, position=2, addressees=("addr_educator",)
        )
        competency = add_competency(connection, None, concept)

    def code(answer: Any) -> tuple[int, str, Any]:
        return answer.status_code, answer.json()["code"], answer.json()["details"]

    # another document's proposal is none, as one that is not there
    assert code(linked(client, made, private)) == code(linked(client, made, uuid4())) == (
        404, "no_concept", {},
    )  # fmt: skip
    assert code(linked(client, made, down)) == (
        409, "concept_decided", {"concept_id": str(down), "state": "rejected"},
    )  # fmt: skip
    assert code(linked(client, made, area)) == (409, "link_unfit", {"reason": "class"})
    of_statement = linked(client, made, competency, kind="statement")
    assert code(of_statement) == (409, "link_unfit", {"reason": "class"})
    assert code(linked(client, made, concept, replaces={"id": str(uuid4()), "revision": 1})) == (
        404, "no_link", {},
    )  # fmt: skip
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE decomposition SET statement_id = %s WHERE id = %s", (teacher, made.decomposition)
        )
    assert code(linked(client, made, competency)) == (409, "link_unfit", {"reason": "addressee"})
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE decomposition SET review_status_iri = %s", (CV + "rev_rejected",))
    assert code(linked(client, made, concept)) == (409, "holder_unfit", {})
    assert rows(url, "SELECT count(*) FROM concept_link") == [(0,)]


@pytest.mark.parametrize("many", [0, MOST_REVIEWED + 1])
def test_a_review_names_a_bounded_number_of_rows(client: TestClient, made: Interpreted, many: int) -> None:
    refused = review(client, made, *[("decomposition", made.decomposition, 1)] * many, status="confirmed")

    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")
