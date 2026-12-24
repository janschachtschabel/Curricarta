"""interpret.link where the model, the account or the job fails it (plan M3b E5): what is written stays, and
nothing is paid for twice needlessly. A model stands in (FunctionModel)."""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Any

import psycopg
import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.jobs.queue import LeaseLost, complete, release
from app.llm.budget import RESERVE_TOKENS
from app.pipeline import n1_link_batches
from app.pipeline.interpretation import EMBED_KIND
from app.pipeline.n1_link import link_document
from app.usage.ledger import usage_of
from tests.db.concept_rows import add_concept
from tests.llm.test_client import llm_settings
from tests.pipeline.n1_link_support import (
    MEASURE,
    Chooser,
    a_plan_of,
    asked_in,
    choice,
    concepts_of,
    labels_linked,
    link_job,
    linked,
    links_of,
    meanwhile,
    new_label,
    sync,
)
from tests.pipeline.n1_support import cut, jobs_made, n1_context, n1_runs, unformed
from tests.pipeline.provider_support import refusal, waited
from tests.pipeline.test_run import rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync", "waited"]  # the fixtures


@pytest.fixture
def one_by_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(n1_link_batches, "ENTRIES_PER_REQUEST", 1)


async def test_a_run_broken_off_goes_on_with_what_is_unlinked(
    setup: Any, tmp_path: Path, database_url: str, one_by_one: None
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Spannung", "Licht", operator=MEASURE)
    model, asking = Chooser(), asyncio.Event()

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if asked_in(messages)[0].text == "Spannung" and not asking.is_set():
            asking.set()
            await asyncio.sleep(3600)
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    job = await link_job(connection, document)
    running = asyncio.create_task(link_document(context, job))
    await asyncio.wait_for(asking.wait(), 10)
    # nothing is held while the model is asked: neither a transaction nor a lock
    assert await rows(
        connection,
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
        " AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%%'",
    ) == [(0,)]
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert await labels_linked(connection, document) == {"Strom": ["Strom"]}
    await complete(connection, job, None)

    assert await linked(connection, document, context) == "done"

    assert model.texts == [["Strom"], ["Spannung"], ["Licht"]]
    assert set(await labels_linked(connection, document)) == {"Strom", "Spannung", "Licht"}
    assert len(await links_of(connection, document, "expresses")) == 3
    assert await concepts_of(connection, document.id) == [
        "Licht", "Licht messen", "Spannung", "Spannung messen", "Strom", "Strom messen",
    ]  # fmt: skip


async def test_the_budget_ends_the_run_and_keeps_what_is_written_and_noted(
    setup: Any, tmp_path: Path, database_url: str, one_by_one: None
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Aufgaben", "Strom", "Licht", operator=MEASURE)
    model = Chooser(lambda entry: choice(entry) if entry.text == "Aufgaben" else new_label(entry))

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(model.asked) == 1:  # the budget holds this request; answered, it leaves too little
            usage = await usage_of(connection, document.owner_id)
            await connection.execute(
                "UPDATE quota SET token_limit = %s WHERE account_id = %s",
                (usage.tokens_spent + usage.tokens_held, document.owner_id),
            )
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    assert await linked(connection, document, context) == "budget_exhausted"

    assert model.texts == [["Aufgaben"], ["Strom"]]
    # the competency of what is linked is made all the same
    assert len(await links_of(connection, document, "expresses")) == 1
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, len(result["empty"])) == ("budget_exhausted", 1)
    assert await jobs_made(connection, EMBED_KIND) == 0

    await connection.execute("UPDATE quota SET token_limit = NULL")
    assert await linked(connection, document, context) == "done"
    assert model.texts[2:] == [["Licht"]]


@pytest.mark.parametrize("status", [401, 503])
async def test_a_provider_s_error_ends_the_run_and_blames_no_text(
    setup: Any, tmp_path: Path, database_url: str, waited: list[float], one_by_one: None, status: int
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Spannung", "Licht", "Kraft")
    model, seen = Chooser(), []

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        text = asked_in(messages)[0].text
        seen.append(text)
        if text == "Spannung":
            return unformed(info)
        if text == "Licht":
            raise refusal(status)
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    if status == 401:
        assert await linked(connection, document, context) == "model_refused"
    else:
        with pytest.raises(ModelHTTPError):  # for the job's next attempt
            await linked(connection, document, context)

    assert await labels_linked(connection, document) == {"Strom": ["Strom"]}
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["unformed"]) == ("failed", [])
    assert "Kraft" not in seen  # nothing is asked after it


@pytest.mark.parametrize("kind", ["cut", "unformed"])
async def test_a_text_the_model_fails_on_alone_is_not_paid_for_again(
    setup: Any, tmp_path: Path, database_url: str, kind: str
) -> None:
    pool, connection = setup
    # a title as an object is
    document = await a_plan_of(connection, "Strom", "Licht", titles=["Spannung", "Kraft"])
    model, fails = Chooser(), cut if kind == "cut" else unformed

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if "Spannung" in [entry.text for entry in asked_in(messages)]:
            return fails(info)
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    assert await linked(connection, document, context) == "done"
    assert model.texts == [["Strom", "Licht"], ["Kraft"]]
    [(_, result)] = await n1_runs(connection, document)
    assert (len(result[kind]), result["counts"][kind], result["counts"]["linked"]) == (1, 1, 3)
    assert "Spannung" not in str(result)

    again = Chooser()
    for models, asked in [({}, []), ({"title": "Spannungen"}, [["Spannungen"]])]:
        if "title" in models:  # another text is asked
            await connection.execute(
                "UPDATE node SET original_title = %s WHERE original_title = 'Spannung'", (models["title"],)
            )
        assert await linked(connection, document, n1_context(pool, tmp_path, again, database_url)) == "done"
        assert again.texts == asked


@pytest.mark.parametrize(("fails", "code"), [(cut, "answer_cut"), (unformed, "model_unanswered")])
async def test_a_model_that_answers_nothing_ends_the_run_and_holds_nothing_back(
    setup: Any, tmp_path: Path, database_url: str, fails: Any, code: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Spannung")
    context = n1_context(pool, tmp_path, lambda messages, info: fails(info), database_url)

    assert await linked(connection, document, context) == code

    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["cut"], result["unformed"]) == ("failed", [], [])
    assert await jobs_made(connection, EMBED_KIND) == 0


async def test_an_entry_left_out_stays_to_be_asked(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Licht")
    model = Chooser(
        lambda entry: None if entry.text == "Licht" and len(model.asked) == 1 else new_label(entry)
    )
    context = n1_context(pool, tmp_path, model, database_url)

    assert await linked(connection, document, context) == "done"
    [(_, result)] = await n1_runs(connection, document)
    assert result["counts"]["unanswered"] == 1
    assert await linked(connection, document, context) == "done"

    assert model.texts == [["Strom", "Licht"], ["Licht"]]


async def test_a_lease_lost_while_the_model_answers_writes_none_of_it(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom")
    job = await link_job(connection, document)
    answer = meanwhile(Chooser(), lambda: release(connection, job))

    with pytest.raises(LeaseLost):
        await link_document(n1_context(pool, tmp_path, answer, database_url), job)

    assert (await links_of(connection, document), await concepts_of(connection, document.id)) == ([], [])


async def test_where_no_text_fits_the_window_the_run_fails_once_what_the_rules_say_is_written(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    add_concept(sync, None, "Strom")
    document = await a_plan_of(connection, "Strom", "lang " * 800, operator=MEASURE)
    model = Chooser()
    context = n1_context(pool, tmp_path, model, database_url)
    assert context.llm is not None
    narrow = context.llm.llm_max_output_tokens + RESERVE_TOKENS + 800
    context = replace(context, llm=llm_settings(llm_context_tokens=narrow))

    assert await linked(connection, document, context) == "prefix_too_long"

    assert (model.asked, len(await links_of(connection, document, "expresses"))) == ([], 1)

    # a model that answered before is not to blame: the text stays open, and there is nothing to run for
    await connection.execute(
        "UPDATE extraction_run SET result = jsonb_set(result, '{answered}', 'true') WHERE document_id = %s",
        (document.id,),
    )
    assert await linked(connection, document, context) == "done"
    assert len(await n1_runs(connection, document)) == 1
