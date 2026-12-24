"""What the runs of N1's decomposition noted (app/db/decompose_notes.py; plan M3b E2): a statement asked in
vain is not due for the same asker while it reads the same, in every revision of the document."""

import uuid
from dataclasses import replace
from typing import Any

import psycopg
import pytest

from app.db.concept_review import reopen
from app.db.decompose_notes import Asker, begin_notes, held_back, held_entries, note, was_answered
from app.db.decompositions import REJECTED, count_due, due_statements, empty_answer
from app.db.draft_copy import copy_document
from app.db.freezing import freeze
from app.db.runs import RunStart, finish_run, start_run
from app.domain.wording import text_hash
from tests.db.concept_rows import add_concept
from tests.db.test_decompositions import WORDING, reworded, statement_id
from tests.db.test_editing import document, extracted
from tests.db.test_freeze import BASE, checked, ready
from tests.db.test_nodes import connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

ASKER = Asker("gpt-6-luna", "n1-decompose/1", 16_000)


async def noted(connection: psycopg.AsyncConnection, document: Any, asker: Asker, **notes: Any) -> Any:
    start = RunStart(document.id, None, None, "N1", asker.model, asker.prompt_version, None, None)
    run = await start_run(connection, start)
    await begin_notes(connection, run)
    await note(connection, run, **notes)
    return run


async def told(connection: psycopg.AsyncConnection, document: Any) -> dict[str, str]:
    target = await statement_id(connection, document.id, WORDING)
    return {"statement": str(target), "text_hash": text_hash(WORDING)}


async def due(connection: psycopg.AsyncConnection, document_id: Any, asker: Asker | None) -> list[str]:
    return [found.verbatim for found in await due_statements(connection, document_id, asker)]


@pytest.mark.parametrize("kind", ["cut", "unformed"])
async def test_a_statement_noted_is_not_due_for_the_same_asker_while_it_reads_the_same(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    await ready(connection, document)
    given = await told(connection, document) | ({"cap": ASKER.cap} if kind == "cut" else {})
    run = await noted(connection, document, ASKER, **{kind: [given]})
    await finish_run(connection, run, "failed", {"failure": "a neighbour's"})

    assert await due(connection, document.id, ASKER) == ["Sie prüfen."]
    assert await due(connection, document.id, None) == [WORDING, "Sie prüfen."]  # what any asker might ask

    target = await statement_id(connection, document.id, WORDING)
    await reworded(connection, document, target, "Sie messen genau.")
    assert await due(connection, document.id, ASKER) == ["Sie messen genau.", "Sie prüfen."]


async def test_a_note_holds_for_a_draft_copy_too(connection: psycopg.AsyncConnection, document: Any) -> None:
    await ready(connection, document)
    await extracted(connection, document)
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    await noted(connection, document, ASKER, unformed=[await told(connection, document)])

    copy = await copy_document(connection, document.id)

    assert await due(connection, copy, ASKER) == ["Sie prüfen."]
    assert await count_due(connection, copy) == {"due": 1, "cut": 0, "unformed": 1, "too_long": 0}
    # what was found empty is not due, whatever else was noted of it
    target, cut = await statement_id(connection, document.id, WORDING), await told(connection, document)
    empty = [empty_answer(target, text_hash(WORDING))]
    await noted(connection, document, ASKER, empty=empty, cut=[cut | {"cap": ASKER.cap}])
    assert await count_due(connection, copy) == {"due": 1, "cut": 0, "unformed": 0, "too_long": 0}


async def test_notes_are_added_to_those_there_until_the_run_ends(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    run = await noted(connection, document, ASKER, empty=[{"statement": "a"}])
    await note(connection, run, answered=True, empty=[{"statement": "b"}])
    await note(connection, run, cut=[{"statement": "c", "cap": 1}])
    await finish_run(connection, run, "done")
    await note(connection, run, empty=[{"statement": "d"}])

    cursor = await connection.execute("SELECT result FROM extraction_run WHERE id = %s", (run,))
    assert await cursor.fetchone() == (
        {
            "part": "decompose", "answered": True,
            "empty": [{"statement": "a"}, {"statement": "b"}],
            "cut": [{"statement": "c", "cap": 1}], "unformed": [], "too_long": [],
        },
    )  # fmt: skip
    assert await held_back(connection, document.id, ASKER) == set()


async def test_an_answer_before_speaks_for_the_same_question_and_model(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    await noted(connection, document, ASKER)
    assert await was_answered(connection, document.id, ASKER) is False
    await noted(connection, document, ASKER, answered=True)

    askers = [
        ASKER, replace(ASKER, cap=8_000), replace(ASKER, model="other"),
        replace(ASKER, prompt_version="next"),
    ]  # fmt: skip
    assert [await was_answered(connection, document.id, asker) for asker in askers] == [
        True, True, False, False,
    ]  # fmt: skip


async def test_the_notes_of_the_two_parts_are_told_apart(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    given = await told(connection, document)
    run = await start_run(
        connection,
        RunStart(document.id, None, None, "N1", ASKER.model, ASKER.prompt_version, None, None),
    )
    await begin_notes(connection, run, part="link")
    await note(connection, run, answered=True, unformed=[given])

    assert await held_back(connection, document.id, ASKER, part="link") == {uuid.UUID(given["statement"])}
    assert await was_answered(connection, document.id, ASKER, part="link") is True
    assert await held_back(connection, document.id, ASKER) == set()
    assert await was_answered(connection, document.id, ASKER) is False


async def test_an_entry_noted_is_held_for_the_same_asker_in_every_revision(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    await extracted(connection, document)
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    run = await start_run(
        connection,
        RunStart(document.id, None, None, "N1", ASKER.model, ASKER.prompt_version, None, None),
    )
    await begin_notes(connection, run, part="link")
    await note(
        connection, run, answered=True, empty=[{"entry": "a"}], unformed=[{"entry": "b"}],
        cut=[{"entry": "c", "cap": ASKER.cap}],
    )  # fmt: skip

    assert await held_entries(connection, document.id, ASKER) == {"a", "b", "c"}
    # a higher cap may hold the answer that was cut
    assert await held_entries(connection, document.id, replace(ASKER, cap=ASKER.cap + 1)) == {"a", "b"}
    assert await held_entries(connection, document.id, replace(ASKER, model="other")) == set()
    assert await held_entries(connection, document.id, replace(ASKER, prompt_version="next")) == set()

    copy = await copy_document(connection, document.id)
    assert await held_entries(connection, copy, ASKER) == {"a", "b", "c"}


async def test_an_entry_noted_for_a_rejected_concept_is_held_while_that_is_rejected(
    connection: psycopg.AsyncConnection, document: Any, database_url: str
) -> None:
    await ready(connection, document)
    await extracted(connection, document)
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    run = await start_run(
        connection,
        RunStart(document.id, None, None, "N1", ASKER.model, ASKER.prompt_version, None, None),
    )
    await begin_notes(connection, run, part="link")
    copy = await copy_document(connection, document.id)
    with psycopg.connect(database_url, autocommit=True) as sync:
        rejected = {"review_status_iri": REJECTED}
        one, two = (add_concept(sync, document.id, label, **rejected) for label in ("Strom", "Licht"))
        gone = add_concept(sync, document.id, "Kraft", **rejected)
        in_copy = add_concept(sync, copy, "Strom", **rejected)
        add_concept(sync, copy, "Licht", **rejected)
        sync.execute("DELETE FROM concept WHERE id = %s", (gone,))
    told = {"a": [one], "b": [one, two], "c": [gone], "d": [two]}
    await note(
        connection, run,
        empty=[{"entry": entry, "rejected": [str(each) for each in ids]} for entry, ids in told.items()],
    )  # fmt: skip

    assert await held_entries(connection, document.id, ASKER) == {"a", "b", "d"}
    assert await held_entries(connection, copy, ASKER) == {"a", "b", "d"}
    # each document's editors decide on its own proposal
    await reopen(connection, {in_copy: 1})
    assert await held_entries(connection, copy, ASKER) == {"d"}
    assert await held_entries(connection, document.id, ASKER) == {"a", "b", "d"}
