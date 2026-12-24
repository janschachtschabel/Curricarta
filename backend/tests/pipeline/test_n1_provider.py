"""interpret.run where the model, the account or the job fails it (plan M3b E2): an answer cut is asked in
halves; a budget spent, a refusal, a lease lost or a cancel ends the run and keeps what is written - the
statements found empty too, which only the run's result tells. A model stands in (FunctionModel)."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo
from pydantic_ai.usage import RequestUsage

from app.db.decompositions import due_statements
from app.jobs.outcome import PermanentError
from app.jobs.queue import LeaseLost, complete, release
from app.pipeline import n1_decompose
from app.pipeline.interpretation import LINK_KIND
from app.pipeline.n1_decompose import interpret_document
from app.usage.ledger import usage_of
from tests.pipeline.n1_support import (
    Decomposer,
    a_plan,
    answered,
    asked_in,
    decomposed,
    jobs_made,
    n1_context,
    n1_job,
    n1_runs,
    statement_named,
    wordings,
)
from tests.pipeline.provider_support import provider_failed, refusal, usage_rows, waited
from tests.pipeline.test_run import rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["provider_failed", "setup", "waited"]  # the fixtures, shared with test_run and provider_support


def cut(info: AgentInfo) -> ModelResponse:
    """An answer cut at the output cap, mid-way."""
    part = ToolCallPart(info.output_tools[0].name, '{"decompositions": [')
    usage = RequestUsage(input_tokens=1_000, output_tokens=4_000)
    return ModelResponse(parts=[part], usage=usage, finish_reason="length")


@pytest.fixture
def in_twos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(n1_decompose, "STATEMENTS_PER_REQUEST", 2)


async def due(connection: Any, document: Any) -> list[str]:
    return [found.verbatim for found in await due_statements(connection, document.id)]


async def test_a_batch_cut_off_is_asked_in_halves(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    said = wordings(5)
    document = await a_plan(connection, *said)
    job = await n1_job(connection, document)
    model, seen = Decomposer(), []

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(asked_in(messages))
        return cut(info) if len(seen[-1]) > 2 else model(messages, info)

    await interpret_document(n1_context(pool, tmp_path, answer, database_url), job)

    assert seen == [said, said[:2], said[2:], said[2:3], said[3:]]
    assert await decomposed(connection, document) == said
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["asked"], result["made"]) == ("done", 5, 5)
    assert len(await usage_rows(connection, job, "n1.decompose")) == 6  # every request booked, none held


async def test_one_statement_whose_answer_is_cut_ends_the_run_once_the_others_are_written(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = wordings(3)
    document = await a_plan(connection, *said)
    model = Decomposer()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return cut(info) if said[0] in asked_in(messages) else model(messages, info)

    with pytest.raises(PermanentError) as ended:
        await interpret_document(
            n1_context(pool, tmp_path, answer, database_url), await n1_job(connection, document)
        )

    assert ended.value.code == "answer_cut"
    assert await decomposed(connection, document) == said[1:]
    assert await n1_runs(connection, document) == [
        ("failed", {"part": "decompose", "empty": [], "failure": "answer_cut"})
    ]
    assert await jobs_made(connection, LINK_KIND) == 0


async def test_a_batch_whose_answers_never_take_the_form_ends_the_run_once_the_others_are_written(
    setup: Any, tmp_path: Path, database_url: str, in_twos: None
) -> None:
    pool, connection = setup
    said = wordings(4)
    document = await a_plan(connection, *said)
    model = Decomposer()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return answered({}, info) if said[0] in asked_in(messages) else model(messages, info)

    with pytest.raises(PermanentError) as ended:
        await interpret_document(
            n1_context(pool, tmp_path, answer, database_url), await n1_job(connection, document)
        )

    assert ended.value.code == "model_unanswered"
    assert await decomposed(connection, document) == said[2:]


async def test_the_budget_ends_the_run_and_keeps_what_is_written(
    setup: Any, tmp_path: Path, database_url: str, in_twos: None
) -> None:
    pool, connection = setup
    said = wordings(6)
    document = await a_plan(connection, *said)
    model = Decomposer(empty=[said[0]])

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not model.asked:  # the budget holds this request; answered, it leaves too little
            usage = await usage_of(connection, document.owner_id)
            await connection.execute(
                "UPDATE quota SET token_limit = %s WHERE account_id = %s",
                (usage.tokens_spent + usage.tokens_held, document.owner_id),
            )
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    job = await n1_job(connection, document)
    with pytest.raises(PermanentError) as ended:
        await interpret_document(context, job)

    assert ended.value.code == "budget_exhausted"
    assert model.asked == [said[:2]]
    assert await decomposed(connection, document) == [said[1]]
    [(outcome, result)] = await n1_runs(connection, document)
    statement, _, text_hash = await statement_named(connection, document, said[0])
    assert (outcome, result) == (
        "budget_exhausted",
        {"part": "decompose", "empty": [{"statement": str(statement), "text_hash": text_hash}]},
    )

    await connection.execute("UPDATE quota SET token_limit = NULL")
    await complete(connection, job, None)
    await interpret_document(context, await n1_job(connection, document))

    assert model.asked == [said[:2], said[2:4], said[4:]]  # neither the one written nor the empty one
    assert [outcome for outcome, _ in await n1_runs(connection, document)] == ["budget_exhausted", "done"]


async def test_a_provider_refusal_ends_as_model_refused(
    setup: Any, tmp_path: Path, database_url: str, waited: list[float], in_twos: None
) -> None:
    pool, connection = setup
    said = wordings(6)
    document = await a_plan(connection, *said)
    job = await n1_job(connection, document)
    model = Decomposer(empty=[said[0]])

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if said[2] in asked_in(messages):
            raise refusal(401)
        return model(messages, info)

    with pytest.raises(PermanentError) as ended:
        await interpret_document(n1_context(pool, tmp_path, answer, database_url), job)

    assert ended.value.code == "model_refused"
    assert (waited, model.asked) == ([], [said[:2]])  # no batch begun after the refusal
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["failure"], len(result["empty"])) == ("failed", "model_refused", 1)
    assert await due(connection, document) == said[2:]
    assert await usage_rows(connection, job, "n1.decompose") == [
        (1, 0, False),
        (1, 1_100, False),
        ("held", 0),
    ]


async def test_a_busy_provider_lets_the_batch_asking_beside_it_finish(
    setup: Any,
    tmp_path: Path,
    database_url: str,
    waited: list[float],
    provider_failed: asyncio.Event,
    in_twos: None,
) -> None:
    pool, connection = setup
    said = wordings(6)
    document = await a_plan(connection, *said)
    model = Decomposer()

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if said[0] in asked_in(messages):
            raise refusal(503)
        if said[2] in asked_in(messages):
            await asyncio.wait_for(provider_failed.wait(), 10)
        return model(messages, info)

    with pytest.raises(ModelHTTPError):  # for the job's next attempt
        await interpret_document(
            n1_context(pool, tmp_path, answer, database_url, extract_concurrency=2),
            await n1_job(connection, document),
        )

    assert model.asked == [said[2:4]]
    assert await decomposed(connection, document) == said[2:4]


async def test_batches_written_side_by_side_each_leave_their_empty_answers(
    setup: Any, tmp_path: Path, database_url: str, in_twos: None
) -> None:
    pool, connection = setup
    said = wordings(8)
    document = await a_plan(connection, *said)
    model, together = Decomposer(empty=said), asyncio.Barrier(4)

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        await asyncio.wait_for(together.wait(), 10)
        return model(messages, info)

    await interpret_document(
        n1_context(pool, tmp_path, answer, database_url, extract_concurrency=4),
        await n1_job(connection, document),
    )

    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, len(result["empty"])) == ("done", 8)
    assert await due(connection, document) == []


async def test_a_run_cancelled_keeps_the_empty_answers_it_had(
    setup: Any, tmp_path: Path, database_url: str, in_twos: None
) -> None:
    pool, connection = setup
    said = wordings(4)
    document = await a_plan(connection, *said)
    model, asking = Decomposer(empty=said), asyncio.Event()

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if said[2] in asked_in(messages):
            asking.set()
            await asyncio.sleep(3600)
        return model(messages, info)

    job = await n1_job(connection, document)
    running = asyncio.create_task(interpret_document(n1_context(pool, tmp_path, answer, database_url), job))
    await asyncio.wait_for(asking.wait(), 10)
    # nothing is held while the model is asked: neither a transaction nor a lock on the document
    assert await rows(
        connection,
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
        " AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%%'",
    ) == [(0,)]
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running

    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, len(result["empty"])) == (None, 2)
    assert await due(connection, document) == said[2:]


async def test_a_lease_lost_while_the_model_answers_writes_none_of_it(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.", "Sie haben Freude.")
    job = await n1_job(connection, document)
    model = Decomposer(empty=["Sie haben Freude."])

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        await release(connection, job)
        return model(messages, info)

    with pytest.raises(LeaseLost):
        await interpret_document(n1_context(pool, tmp_path, answer, database_url), job)

    assert await n1_runs(connection, document) == [
        ("failed", {"part": "decompose", "empty": [], "failure": "LeaseLost"})
    ]
    assert len(await due(connection, document)) == 2
