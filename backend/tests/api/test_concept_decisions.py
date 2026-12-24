"""The editors' decisions on concepts through the API (app/api/concept_decisions.py; plan M3b F2): the open
proposals by group, confirmed, turned down and reopened (merged and changed: test_concept_changes.py) - by the
editors alone, audited without a word of theirs, each refusal by its code."""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.concept_decisions import MOST_DECIDED
from app.db import concept_proposals
from tests.api.interpreted import (
    BASE,
    CONCEPTS,
    Interpreted,
    a_document,
    admin,
    editor,
    interpreting,
    made,
    post,
    refusal,
    seen,
    stranger,
)
from tests.api.test_documents import client, rows, url
from tests.db.concept_rows import OP, add_competency, add_concept
from tests.db.interpretation_rows import add_link
from tests.db.l1 import CV

pytestmark = pytest.mark.pg
__all__ = ["admin", "client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared


def every_decision(client: TestClient, header: dict[str, str], concept: UUID) -> list[Any]:
    return [
        client.get(f"{CONCEPTS}/review", headers=header),
        post(client, header, "confirm", proposals=seen(concept), label="Strom"),
        post(client, header, "reject", concepts=seen(concept)),
        post(client, header, "reopen", concepts=seen(concept)),
        post(client, header, "merge", concept=seen(concept)[0], target=str(uuid4())),
        post(client, header, "undo-merge", concept=seen(concept)[0]),
        client.patch(f"{CONCEPTS}/{concept}", headers=header, json={"revision": 1, "label": "Strom"}),
    ]


def test_an_account_without_the_role_confirms_nothing(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, made.document)

    # the proposal's own document is theirs, a decision for everybody is not
    for answer in every_decision(interpreting, made.header, concept):
        assert refusal(answer) == (403, "not_editor", {})
    for answer in every_decision(interpreting, {}, concept):
        assert answer.status_code == 401
    assert rows(url, "SELECT revision, pref_label FROM concept") == [(1, "Stromstärke")]


def test_an_admin_decides_as_the_editors_do(
    interpreting: TestClient, url: str, made: Interpreted, admin: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, made.document)

    assert interpreting.get(f"{CONCEPTS}/review", headers=admin).status_code == 200
    assert post(interpreting, admin, "reject", concepts=seen(concept)).status_code == 200


def test_a_concept_named_twice_is_named_at_one_revision(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, made.document)
    twice = seen(concept, revision=2) + seen(concept)

    for answer in (
        post(interpreting, editor, "reject", concepts=twice),
        post(interpreting, editor, "reopen", concepts=twice),
        post(interpreting, editor, "confirm", proposals=twice, label="Strom"),
    ):
        assert (answer.status_code, answer.json()["code"]) == (422, "validation_failed")
    assert post(interpreting, editor, "reject", concepts=seen(concept, concept)).status_code == 200


def test_a_group_lists_as_many_as_one_decision_takes(
    interpreting: TestClient,
    url: str,
    made: Interpreted,
    editor: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    assert concept_proposals.MOST_PROPOSALS == MOST_DECIDED
    monkeypatch.setattr(concept_proposals, "MOST_PROPOSALS", 1)
    with psycopg.connect(url, autocommit=True) as connection:
        first = add_concept(connection, made.document)
        add_concept(connection, other.document)

    (group,) = interpreting.get(f"{CONCEPTS}/review", headers=editor).json()["groups"]

    assert ([row["id"] for row in group["proposals"]], group["count"]) == ([str(first)], 2)


def test_the_open_proposals_are_listed_by_group(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        first = add_concept(connection, made.document, confidence=0.7)
        second = add_concept(connection, other.document)
        competency = add_competency(connection, made.document, first)
        known = add_concept(connection, None)
        add_link(connection, made.document, "decomposition_id", made.decomposition, first)

    page = interpreting.get(f"{CONCEPTS}/review", headers=editor, params={"limit": 1}).json()

    (group,) = page["groups"]
    assert (group["concept_class"], group["label"], group["content"]) == ("content", "Stromstärke", None)
    assert group["confirmed"] == {
        "id": str(known), "concept_class": "content", "label": "Stromstärke", "qualifier": "",
        "language": "de", "state": "confirmed",
    }  # fmt: skip
    assert [(row["id"], row["document_id"], row["revision"], row["confidence"], row["links"])
            for row in group["proposals"]] == [
        (str(first), str(made.document), 1, "middle", 1), (str(second), str(other.document), 1, None, 0),
    ]  # fmt: skip
    assert group["proposals"][0]["passages"] == [
        {"statement_id": None, "node_id": None, "action_text": "planen", "object_text": "ihre Arbeit"}
        | {"statement_id": str(made.statement)}
    ]
    assert page["documents"] == {str(made.document): "Lernfeld 1", str(other.document): "Lernfeld 1"}
    assert CV + "gran_topic" in page["granularities"] and page["labels"][CV + "gran_topic"]

    following = interpreting.get(
        f"{CONCEPTS}/review", headers=editor, params={"limit": 1, "after": page["next"]}
    ).json()
    (group,) = following["groups"]
    assert (group["concept_class"], group["operator_iri"], group["content"]["id"]) == (
        "competency", OP + "anwenden", str(first),
    )  # fmt: skip
    assert [row["id"] for row in group["proposals"]] == [str(competency)]
    assert following["next"] is None
    areas = interpreting.get(f"{CONCEPTS}/review", headers=editor, params={"concept_class": "area"})
    assert areas.json()["groups"] == []


def test_a_group_is_confirmed_and_one_taken_out_again(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        first = add_concept(connection, made.document)
        second = add_concept(connection, other.document)

    confirmed = post(interpreting, editor, "confirm", proposals=seen(first, second), label="Stromstärke",
                     qualifier="Physik", granularity=CV + "gran_concept")  # fmt: skip

    assert confirmed.status_code == 200, confirmed.text
    told = confirmed.json()
    assert (told["id"], told["state"], told["iri"], told["qualifier"], told["granularity"]) == (
        str(first), "confirmed", f"{BASE}concept/{first}", "Physik", CV + "gran_concept",
    )  # fmt: skip
    assert rows(url, "SELECT subject, details FROM audit_log WHERE action = 'concept.confirm'") == [
        (f"concept:{first}", {"proposals": [str(first), str(second)]})
    ]
    twice = post(interpreting, editor, "confirm", proposals=seen(second, revision=2), label="Stromstärke")
    assert refusal(twice) == (409, "concept_decided", {"concept_id": str(second), "state": "merged"})

    apart = post(interpreting, editor, "undo-merge", concept=seen(second, revision=2)[0])
    assert (apart.status_code, apart.json()["concept"]["state"], apart.json()["concept"]["revision"]) == (
        200, "proposed", 3,
    )  # fmt: skip
    assert apart.json()["keeping"] == []
    again = post(interpreting, editor, "undo-merge", concept=seen(second, revision=3)[0])
    assert refusal(again) == (409, "not_merged", {})


def test_what_is_not_confirmed_is_refused_by_name(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        known, proposal = add_concept(connection, None), add_concept(connection, made.document)
        voltage = add_concept(connection, made.document, "Spannung")
        competency = add_competency(connection, made.document, voltage)

    def confirm(*proposals: UUID, revision: int = 1, **values: Any) -> tuple[int, str, dict[str, Any]]:
        body = {"proposals": seen(*proposals, revision=revision), "label": "Stromstärke"} | values
        return refusal(post(interpreting, editor, "confirm", **body))

    assert confirm(proposal) == (409, "concept_exists", {"concept_id": str(known)})
    with psycopg.connect(url, autocommit=True) as connection:
        there = add_competency(connection, None, known)
        again = add_competency(connection, made.document, known)
    assert confirm(again) == (409, "competency_exists", {"concept_id": str(there)})
    assert confirm(competency) == (409, "content_not_confirmed", {"concept_id": str(voltage)})
    assert confirm(proposal, voltage) == (409, "not_one_group", {})
    assert confirm(proposal, revision=4) == (
        409, "stale_revision", {"stale": [{"kind": "concept", "id": str(proposal), "current": 1}]},
    )  # fmt: skip
    assert confirm(uuid4()) == (404, "no_concept", {})
    assert confirm(voltage, label="...") == (422, "invalid_field", {"field": "label", "problem": "required"})
    assert confirm(voltage, granularity="none") == (
        422, "invalid_field", {"field": "granularity", "problem": "not_offered"},
    )  # fmt: skip
    unbounded: dict[str, Any]
    for unbounded in ({"label": "a" * 501}, {"qualifier": "a" * 101}, {"granularity": "a" * 2001},
                      {"proposals": []}, {"proposals": seen(*[voltage] * (MOST_DECIDED + 1))}):  # fmt: skip
        assert confirm(voltage, **unbounded)[:2] == (422, "validation_failed")
    assert rows(url, "SELECT count(*) FROM audit_log WHERE action LIKE 'concept.%%'") == [(0,)]


def test_without_an_iri_base_nothing_is_confirmed(
    client: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        proposal = add_concept(connection, made.document)

    refused = post(client, editor, "confirm", proposals=seen(proposal), label="Stromstärke")

    assert refusal(refused) == (409, "no_iri_base", {})


def test_a_proposal_is_turned_down_and_reopened(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        proposal, known = add_concept(connection, made.document), add_concept(connection, None)

    down = post(interpreting, editor, "reject", concepts=seen(proposal))
    assert (down.status_code, down.json()) == (200, {"revisions": [{"id": str(proposal), "revision": 2}]})
    assert interpreting.get(f"{CONCEPTS}/review", headers=editor).json()["groups"] == []
    opened = post(interpreting, editor, "reopen", concepts=seen(proposal, revision=2))
    assert (opened.status_code, opened.json()) == (200, {"revisions": [{"id": str(proposal), "revision": 3}]})

    audited = "SELECT action, details FROM audit_log WHERE action LIKE 'concept.%%' ORDER BY id"
    assert rows(url, audited) == [
        ("concept.reject", {"concepts": [str(proposal)]}), ("concept.reopen", {"concepts": [str(proposal)]}),
    ]  # fmt: skip
    refused = post(interpreting, editor, "reject", concepts=seen(known))
    assert refusal(refused) == (409, "concept_decided", {"concept_id": str(known), "state": "confirmed"})
