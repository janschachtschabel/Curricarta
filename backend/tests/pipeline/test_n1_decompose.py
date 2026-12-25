"""The job interpret.run (plan M3b E2): a checked document's statements decomposed, batch by batch, each batch
written on its own; nothing of the document or of its extraction changes. A model stands in (FunctionModel),
never a provider; where it fails: test_n1_provider.py."""

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db.decompositions import due_statements, empty_answer
from app.db.draft_copy import copy_document
from app.db.freezing import freeze
from app.db.interpretations import interpretation_of
from app.db.runs import done_stages, stages_done_by, x5_owed
from app.db.source_queries import SERVICE, Reader
from app.db.statement_editing import edit_statement
from app.exports.kern_rows import read_document
from app.jobs.queue import complete
from app.pipeline.interpretation import LINK_KIND
from app.pipeline.n1_decompose import interpret_document
from tests.db.test_editing import extracted as as_extracted
from tests.db.test_freeze import BASE, checked, ready
from tests.pipeline.n1_support import (
    Decomposer,
    a_plan,
    answered,
    asked_in,
    claimed,
    decomposed,
    entry,
    jobs_made,
    n1_context,
    n1_job,
    n1_runs,
    statement_named,
    wordings,
)
from tests.pipeline.provider_support import usage_rows
from tests.pipeline.test_run import CV, a_document, rows, setup
from tests.pipeline.test_x6_repair import extracted

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture, shared with test_run


async def test_a_checked_document_is_decomposed_and_booked(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Ströme.", "Sie haben Freude.")
    job = await n1_job(connection, document)
    model = Decomposer(empty=["Sie haben Freude."])
    context = n1_context(pool, tmp_path, model, database_url)

    await interpret_document(context, job)

    [made] = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    assert (made.action_text, made.object_text, made.operator_iri, made.checks) == (
        "messen", "Ströme", "https://w3id.org/wlo/curriculum/operator/messen", (),
    )  # fmt: skip
    told = await statement_named(connection, document, "Sie haben Freude.")
    assert await n1_runs(connection, document) == [
        (
            "done",
            {
                "part": "decompose", "asked": 2, "made": 1, "dropped": 0, "reasons": {},
                "counts": {"decomposed": 1, "empty": 1, "cut": 0, "unformed": 0, "unanswered": 0,
                    "too_long": 0},
                "answered": True,
                "empty": [empty_answer(told[0], told[2])], "cut": [], "unformed": [], "too_long": [],
            },
        )
    ]  # fmt: skip
    [(run_id, name, prompt, release_id, key)] = await rows(
        connection,
        "SELECT id, model, prompt_version, lexicon_release, raw_response_key FROM extraction_run"
        " WHERE job_id = %s",
        job.id,
    )
    assert (name, prompt, release_id is not None) == ("gpt-6-luna", "n1-decompose/1", True)
    assert key == f"runs/{run_id}/n1"
    assert b"Str" in context.storage.sync.get(f"{key}/1.json")
    assert await usage_rows(connection, job, "n1.decompose") == [(1, 1_100, False), ("held", 0)]
    assert await rows(connection, "SELECT progress FROM job WHERE id = %s", job.id) == [
        ({"code": "interpret_decompose", "params": {"done": 2, "total": 2}},)
    ]


async def test_the_statements_are_asked_twenty_five_at_a_time_with_their_titles_and_the_lemmas(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = wordings(26)
    document = await a_plan(connection, *said)
    model = Decomposer()

    await interpret_document(
        n1_context(pool, tmp_path, model, database_url), await n1_job(connection, document)
    )

    assert model.asked == [said[:25], said[25:]]
    assert await decomposed(connection, document) == said
    assert "a1 | learningOutcome | Elektrik\nWortlaut: Sie messen Strom 26." in model.prompts[1]
    assert "messen, nennen" in model.prompts[0]  # the lemmas by their labels, in their order


async def test_a_statement_edited_while_the_model_answers_keeps_no_decomposition(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    edited, gone, kept = said = wordings(3)
    document = await a_plan(connection, *said)
    model = Decomposer()

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        target, revision, _ = await statement_named(connection, document, edited)
        reader = Reader(document.owner_id, sees_all=False)
        assert await edit_statement(connection, reader, target, revision, {"verbatim": "Sie prüfen Strom."})
        await connection.execute(
            "DELETE FROM statement WHERE id = %s", ((await statement_named(connection, document, gone))[0],)
        )
        return model(messages, info)

    await interpret_document(
        n1_context(pool, tmp_path, answer, database_url), await n1_job(connection, document)
    )

    assert await decomposed(connection, document) == [kept]
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["asked"], result["made"], result["dropped"], result["reasons"]) == (
        "done", 3, 1, 2, {"changed": 2},
    )  # fmt: skip
    assert [found.verbatim for found in await due_statements(connection, document.id)] == [
        "Sie prüfen Strom."
    ]


async def test_an_empty_answer_to_a_statement_edited_meanwhile_is_not_remembered(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.")
    model = Decomposer(empty=["Sie messen Strom."])

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        target, revision, _ = await statement_named(connection, document, "Sie messen Strom.")
        reader = Reader(document.owner_id, sees_all=False)
        assert await edit_statement(connection, reader, target, revision, {"verbatim": "Sie prüfen Strom."})
        return model(messages, info)

    await interpret_document(
        n1_context(pool, tmp_path, answer, database_url), await n1_job(connection, document)
    )

    [(_, result)] = await n1_runs(connection, document)
    assert (result["empty"], result["reasons"]) == ([], {"changed": 1})


async def test_a_statement_decided_on_while_the_model_answers_stays_as_it_was_decided(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.")
    first = await n1_job(connection, document)
    await interpret_document(n1_context(pool, tmp_path, Decomposer(), database_url), first)
    await complete(connection, first, None)
    # its wording changed since, so it is due; the editors confirm the old one while the model answers
    await connection.execute("UPDATE decomposition SET text_hash = %s", ("0" * 64,))
    model = Decomposer()

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        await connection.execute("UPDATE decomposition SET review_status_iri = %s", (CV + "rev_confirmed",))
        return model(messages, info)

    await interpret_document(
        n1_context(pool, tmp_path, answer, database_url), await n1_job(connection, document)
    )

    [kept] = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    assert (kept.review_status, kept.stale) == (CV + "rev_confirmed", True)
    _, (_, result) = await n1_runs(connection, document)
    assert (result["made"], result["dropped"], result["reasons"]) == (0, 1, {"decided": 1})


async def test_a_second_run_asks_nothing_more(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Ströme.", "Sie haben Freude.")
    context = n1_context(pool, tmp_path, Decomposer(empty=["Sie haben Freude."]), database_url)
    first = await n1_job(connection, document)
    await interpret_document(context, first)
    await complete(connection, first, None)
    await complete(connection, await claimed(connection, LINK_KIND), None)
    again = await n1_job(connection, document)

    # no model is needed either
    await interpret_document(n1_context(pool, tmp_path, None, database_url), again)

    assert len(await n1_runs(connection, document)) == 1
    assert await usage_rows(connection, again, "n1.decompose") == [("held", 0)]
    assert await jobs_made(connection, LINK_KIND) == 2  # the chain goes on: what stands may be unlinked


async def test_a_statement_the_answer_leaves_out_stays_due_and_ends_no_run(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    first, second = said = wordings(2)
    document = await a_plan(connection, *said)

    await interpret_document(
        n1_context(pool, tmp_path, Decomposer(left_out=[second]), database_url),
        await n1_job(connection, document),
    )

    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["counts"]["unanswered"], result["empty"], result["dropped"]) == ("done", 1, [], 0)
    assert await decomposed(connection, document) == [first]
    assert [found.verbatim for found in await due_statements(connection, document.id)] == [second]


async def test_an_n1_run_owes_no_check(
    in_process_shacl: None, setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await extracted(setup, tmp_path, database_url, invent=())
    [(extraction,)] = await rows(connection, "SELECT id FROM job WHERE kind = 'extract.run'")
    before = await stages_done_by(connection, extraction)
    stages = await done_stages(connection, document.id)
    exported = await read_document(connection, document.id, SERVICE)

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        entries = [entry(f"a{place}", "beschreiben") for place, _ in enumerate(asked_in(messages), 1)]
        return answered({"decompositions": entries}, info)

    await interpret_document(
        n1_context(pool, tmp_path, answer, database_url), await n1_job(connection, document)
    )

    [(outcome, result)] = await n1_runs(connection, document)
    assert outcome == "done" and result["made"] == result["asked"] > 0
    assert await x5_owed(connection, document.id) is False
    assert await stages_done_by(connection, extraction) == before == ["X1", "X2", "X3", "X4", "X5"]
    assert await done_stages(connection, document.id) - {"N1"} == stages
    assert await read_document(connection, document.id, SERVICE) == exported


async def test_a_frozen_document_is_interpreted(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_document(connection)
    await ready(connection, document)
    await as_extracted(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)

    await interpret_document(
        n1_context(pool, tmp_path, Decomposer(), database_url), await n1_job(connection, document)
    )

    assert await decomposed(connection, document) == ["Sie messen.", "Sie prüfen."]  # not the rejected one


async def test_a_draft_copy_takes_over_what_fits_and_asks_for_the_rest_alone(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    await ready(connection, document)
    await as_extracted(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    context = n1_context(pool, tmp_path, Decomposer(left_out=["Sie prüfen."]), database_url)
    await interpret_document(context, await n1_job(connection, document))
    [(copy, owner_id)] = await rows(
        connection,
        "SELECT id, owner_id FROM document WHERE id = %s",
        await copy_document(connection, document.id),
    )
    draft = type("Copy", (), {"id": copy, "owner_id": owner_id})
    await checked(connection, draft)
    model = Decomposer()

    await interpret_document(n1_context(pool, tmp_path, model, database_url), await n1_job(connection, draft))

    assert model.asked == [["Sie prüfen."]]
    assert await decomposed(connection, draft) == ["Sie messen.", "Sie prüfen."]
