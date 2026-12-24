"""What the runs of N1's decomposition noted (app/db/decompose_notes.py; plan M3b E2): a statement asked in
vain is not due for the same asker while it reads the same, in every revision of the document."""

from dataclasses import replace
from typing import Any

import psycopg
import pytest

from app.db.decompose_notes import Asker, answered_before, begin_notes, held_back, note
from app.db.decompositions import due_statements
from app.db.draft_copy import copy_document
from app.db.freezing import freeze
from app.db.runs import RunStart, finish_run, start_run
from app.domain.wording import text_hash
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
    await begin_notes(connection, run, asker.cap)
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
            "part": "decompose", "cap": 16_000, "answered": True,
            "empty": [{"statement": "a"}, {"statement": "b"}],
            "cut": [{"statement": "c", "cap": 1}], "unformed": [],
        },
    )  # fmt: skip
    assert await held_back(connection, document.id, ASKER) == set()


async def test_an_answer_before_speaks_for_the_same_question_model_and_a_cap_no_lower(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    await noted(connection, document, ASKER)
    assert await answered_before(connection, document.id, ASKER) is False
    await noted(connection, document, ASKER, answered=True)

    askers = [
        ASKER, replace(ASKER, cap=20_000), replace(ASKER, cap=8_000), replace(ASKER, model="other"),
        replace(ASKER, prompt_version="next"),
    ]  # fmt: skip
    assert [await answered_before(connection, document.id, asker) for asker in askers] == [
        True, True, False, False, False,
    ]  # fmt: skip
