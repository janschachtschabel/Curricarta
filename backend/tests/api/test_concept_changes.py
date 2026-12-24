"""Two concepts merged and taken apart again, and one changed, through the API (app/api/concept_decisions.py;
plan M3b F2): what each leaves is said, what is refused has its code."""

from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import (
    CONCEPTS,
    Interpreted,
    a_document,
    editor,
    interpreting,
    made,
    post,
    refusal,
    seen,
)
from tests.api.test_documents import rows, url
from tests.db.concept_rows import add_competency, add_concept
from tests.db.l1 import CV

pytestmark = pytest.mark.pg
__all__ = ["editor", "interpreting", "made", "url"]  # the fixtures, shared


def test_a_merge_and_its_undoing_say_what_they_left(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        source, target = add_concept(connection, made.document, "Strom"), add_concept(connection, None)
        competency = add_competency(connection, made.document, source)

    merged = post(interpreting, editor, "merge", concept=seen(source)[0], target=str(target))
    assert merged.status_code == 200, merged.text
    assert (merged.json()["revision"], merged.json()["merged_into"]["id"]) == (2, str(target))
    # confirmed meanwhile, its competency took the target for its content and goes on naming it
    kept = post(interpreting, editor, "confirm", proposals=seen(competency), label="Strom anwenden")
    assert kept.status_code == 200, kept.text
    undone = post(interpreting, editor, "undo-merge", concept=seen(source, revision=2)[0])
    assert (undone.status_code, undone.json()["concept"]["merged_into"]) == (200, None)
    assert [(each["id"], each["label"]) for each in undone.json()["keeping"]] == [
        (str(competency), "Strom anwenden")
    ]
    audited = "SELECT action, subject, details FROM audit_log WHERE action LIKE 'concept.%%merge' ORDER BY id"
    assert rows(url, audited) == [
        ("concept.merge", f"concept:{source}", {"target": str(target)}),
        ("concept.undo_merge", f"concept:{source}", {"keeping": [str(competency)]}),
    ]


def test_what_does_not_merge_is_refused_by_name(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        known, area = (
            add_concept(connection, None),
            add_concept(connection, None, "Physik", concept_class="area"),
        )
        proposal = add_concept(connection, other.document)
        contents = [add_concept(connection, None, label) for label in ("Ladung", "Spannung")]
        competencies = [add_competency(connection, None, content) for content in contents]

    def merge(source: UUID, target: UUID, revision: int = 1) -> tuple[int, str, dict[str, Any]]:
        concept = seen(source, revision=revision)[0]
        return refusal(post(interpreting, editor, "merge", concept=concept, target=str(target)))

    assert merge(contents[0], contents[1], revision=4) == (
        409, "stale_revision", {"stale": [{"kind": "concept", "id": str(contents[0]), "current": 1}]},
    )  # fmt: skip
    assert merge(known, known) == (409, "merge_ring", {})
    assert merge(known, area) == (409, "merge_unfit", {"reason": "class"})
    assert merge(known, proposal) == (409, "merge_unfit", {"reason": "home"})
    # two of one identity merged under a merge of their contents: that rests on the first
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE concept SET review_status_iri = %s WHERE id = %s",
                           (CV + "rev_confirmed", competencies[0]))  # fmt: skip
    post(interpreting, editor, "merge", concept=seen(contents[0])[0], target=str(contents[1]))
    with psycopg.connect(url, autocommit=True) as connection:
        late = add_competency(connection, other.document, contents[0])
    post(interpreting, editor, "merge", concept=seen(late)[0], target=str(competencies[1]))
    undone = post(interpreting, editor, "undo-merge", concept=seen(contents[0], revision=2)[0])
    assert refusal(undone) == (409, "merge_built_upon", {"concepts": [str(late)]})


def test_a_name_taken_meanwhile_keeps_a_merge_together(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        source, target = add_concept(connection, None, "Strom"), add_concept(connection, None)
    post(interpreting, editor, "merge", concept=seen(source)[0], target=str(target))
    with psycopg.connect(url, autocommit=True) as connection:
        taking = add_concept(connection, None, "Strom")

    undone = post(interpreting, editor, "undo-merge", concept=seen(source, revision=2)[0])

    assert refusal(undone) == (409, "name_taken", {"concept_id": str(taking)})


def test_a_proposal_is_not_renamed_to_another_of_its_document(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        proposal = add_concept(connection, made.document)
        down = add_concept(connection, made.document, "Strom", review_status_iri=CV + "rev_rejected")

    body = {"revision": 1, "label": "Strom"}
    refused = interpreting.patch(f"{CONCEPTS}/{proposal}", headers=editor, json=body)

    assert refusal(refused) == (409, "proposal_exists", {"concept_id": str(down)})


def test_a_concept_is_changed(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept, above = add_concept(connection, None), add_concept(connection, None, "Elektrizität")
        private = add_concept(connection, made.document, "Eigenes")
        other = add_concept(connection, a_document(url, "Andere", b"\x02" * 32).document, "Fremdes")

    def change(which: UUID, revision: int, **fields: Any) -> Any:
        return interpreting.patch(f"{CONCEPTS}/{which}", headers=editor, json={"revision": revision} | fields)

    changed = change(
        concept, 1, label="Elektrische Stromstärke", definition="Ladung je Zeit.", broader=[str(above)],
        names=[{"label": "I", "role": "context"}],
    )  # fmt: skip
    assert changed.status_code == 200, changed.text
    told = changed.json()
    assert (told["label"], told["revision"], told["definition"]) == (
        "Elektrische Stromstärke", 2, "Ladung je Zeit.",
    )  # fmt: skip
    assert {(name["label"], name["role"]) for name in told["names"]} == {
        ("I", "context"), ("Stromstärke", "hidden"),
    }  # fmt: skip
    assert [each["id"] for each in told["broader"]] == [str(above)]
    # what is not named stays, null takes away, and a change of nothing is none
    assert change(concept, 2, definition=None).json()["label"] == "Elektrische Stromstärke"
    assert change(concept, 3, definition=None).json()["revision"] == 3
    audited = "SELECT subject, details FROM audit_log WHERE action = 'concept.edit' ORDER BY id"
    assert rows(url, audited) == [
        (f"concept:{concept}", {"fields": ["broader", "definition", "label", "names"]}),
        (f"concept:{concept}", {"fields": ["definition"]}),
    ]

    assert refusal(change(above, 1, broader=[str(concept)])) == (409, "broader_ring", {})
    assert refusal(change(private, 1, broader=[str(other)])) == (409, "broader_unfit", {})
    assert refusal(change(above, 1, label="Elektrische Stromstärke")) == (
        409, "concept_exists", {"concept_id": str(concept)},
    )  # fmt: skip
    assert refusal(change(above, 7, label="Strom")) == (
        409, "stale_revision", {"stale": [{"kind": "concept", "id": str(above), "current": 1}]},
    )  # fmt: skip
    name = {"label": "Strom", "role": "alt"}
    long_name = name | {"label": "a" * 501}
    for unbounded in ({"label": None}, {"definition": "a" * 5001}, {"names": [name] * 101}, {"other": 1},
                      {"names": [long_name]}, {"broader": [str(concept)] * 101}):  # fmt: skip
        assert refusal(change(above, 1, **unbounded))[:2] == (422, "validation_failed")


def test_a_text_the_stores_refuse_is_the_fields_fault(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, None)

    name = {"label": "Strom", "role": "alt"}
    unstorable: list[tuple[str, Any]] = [
        ("label", "a\x00"), ("qualifier", "a\x00"), ("definition", "a\x00"), ("granularity", "a\x00"),
        ("names", [name | {"label": "a\x00"}]), ("names", [name | {"language": "\x00"}]),
    ]  # fmt: skip
    for field, value in unstorable:
        refused = interpreting.patch(
            f"{CONCEPTS}/{concept}", headers=editor, json={"revision": 1, field: value}
        )
        assert (refused.status_code, refused.json()["code"]) == (422, "invalid_field"), field
        assert refused.json()["details"]["field"] == field
