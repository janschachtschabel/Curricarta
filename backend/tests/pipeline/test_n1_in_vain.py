"""Whose fault it is where interpret.run gets no answer (plan M3b E2): the statement's, which is held back, or
the model's, which ends the run with nothing held back. A model stands in (FunctionModel)."""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db.decompositions import count_due
from app.domain.wording import text_hash
from app.jobs.queue import complete
from app.pipeline.in_vain import InVain
from app.pipeline.interpretation import LINK_KIND
from tests.llm.test_client import llm_settings
from tests.pipeline.n1_support import (
    Decomposer,
    Failing,
    Fails,
    a_plan,
    asked_in,
    claimed,
    cut,
    decomposed,
    due,
    jobs_made,
    n1_context,
    n1_runs,
    started,
    unformed,
    wordings,
)
from tests.pipeline.test_run import rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture, shared with test_run

LONG = "Sie messen " + "a b c " * 2_500 + "genau."  # a batch of its own


@pytest.mark.parametrize(
    ("said", "hard", "fails", "at_once"),
    [
        ([LONG, *wordings(30)], 0, cut, 1),
        ([LONG, *wordings(150)], 0, cut, 4),
        (wordings(26), 25, unformed, 4),
    ],
    ids=["first of all", "beside slower batches", "the last, quicker than the others"],
)
async def test_a_batch_of_one_that_fails_before_any_answer_ends_nothing(
    setup: Any, tmp_path: Path, database_url: str, said: list[str], hard: int, fails: Fails, at_once: int
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *said)
    model = Failing(fails, [" ".join(said[hard].split())])

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        while at_once > 1 and len(asked_in(messages)) > 1 and 1 not in model.asked:
            await asyncio.sleep(0.01)
        if len(asked_in(messages)) > 1:
            await asyncio.sleep(0.2)  # the one alone is through with all its requests
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url, extract_concurrency=at_once)
    assert await started(connection, document, context) == "done"

    [(outcome, result)] = await n1_runs(connection, document)
    kind = "cut" if fails is cut else "unformed"
    assert (outcome, len(result[kind]), result["counts"][kind]) == ("done", 1, 1)
    assert len(await decomposed(connection, document)) == len(said) - 1
    assert await jobs_made(connection, LINK_KIND) == 1
    model.asked.clear()
    assert await started(connection, document, context) == "done"
    assert model.asked == []


@pytest.mark.parametrize(
    ("fails", "code", "times"),
    [(cut, "answer_cut", 1), (unformed, "model_unanswered", 3)],
    ids=["cut", "unformed"],
)
async def test_a_model_that_answers_nothing_ends_the_run_after_twenty_five_and_holds_nothing_back(
    setup: Any, tmp_path: Path, database_url: str, fails: Fails, code: str, times: int
) -> None:
    pool, connection = setup
    said = wordings(200)
    document = await a_plan(connection, *said)
    model = Failing(fails, None)
    context = n1_context(pool, tmp_path, model, database_url, extract_concurrency=4)

    for _ in range(2):  # nobody mended it between the starts
        model.asked.clear()
        assert await started(connection, document, context) == code
        # those asking beside the twenty-fifth come to their end; the halves above them, five to a batch
        # beside one for each statement, are asked before
        assert 25 <= model.asked.count(1) / times <= 28
        assert len(model.asked) / times <= 2 * 28 + 4 * 5
    assert await due(connection, document) == said
    assert await jobs_made(connection, LINK_KIND) == 0
    for outcome, result in await n1_runs(connection, document):
        assert (outcome, result["cut"], result["unformed"]) == ("failed", [], [])


async def test_a_model_gone_bad_after_a_good_answer_holds_nothing_back(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = wordings(75)
    document = await a_plan(connection, *said)
    good = Decomposer()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return unformed(info) if good.asked else good(messages, info)

    assert await started(connection, document, n1_context(pool, tmp_path, answer, database_url)) == (
        "model_unanswered"
    )
    [(_, result)] = await n1_runs(connection, document)
    assert (result["unformed"], await due(connection, document)) == ([], said[25:])

    mended = n1_context(pool, tmp_path, Decomposer(), database_url)
    assert await started(connection, document, mended) == "done"
    assert await decomposed(connection, document) == said


async def test_the_last_failures_of_a_run_that_was_answered_are_its_statements(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = wordings(28)
    document = await a_plan(connection, *said)
    model = Failing(cut, said[25:])

    assert await started(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    [(_, result)] = await n1_runs(connection, document)
    assert result["counts"]["cut"] == len(result["cut"]) == 3


@pytest.mark.parametrize("count", [3, 25])
async def test_a_few_failures_in_a_document_answered_before_are_the_statements(
    setup: Any, tmp_path: Path, database_url: str, count: int
) -> None:
    # as after an edit: nothing in this run says whether the model answers, the run before does
    pool, connection = setup
    said = wordings(count + 1)
    document = await a_plan(connection, *said)
    before = n1_context(pool, tmp_path, Decomposer(left_out=said[1:]), database_url)
    assert await started(connection, document, before) == "done"
    model = Failing(unformed, None)
    context = n1_context(pool, tmp_path, model, database_url)

    if count == 25:  # too many to be theirs
        assert await started(connection, document, context) == "model_unanswered"
        assert (await n1_runs(connection, document))[1][1]["unformed"] == []
        return
    assert await started(connection, document, context) == "done"
    assert (await n1_runs(connection, document))[1][1]["counts"]["unformed"] == count
    model.asked.clear()
    assert await started(connection, document, context) == "done"
    assert model.asked == []


async def test_a_few_failures_in_a_document_never_answered_are_the_model_s(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(3))
    context = n1_context(pool, tmp_path, Failing(cut, None), database_url)

    assert await started(connection, document, context) == "answer_cut"

    [(_, result)] = await n1_runs(connection, document)
    assert result["cut"] == []


async def test_a_statement_too_long_for_the_window_is_counted_and_asked_once_the_window_is_mended(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    long = "Sie messen " + "Strom " * 3_000 + "genau."
    said = ["Sie messen Strom.", long, "Sie messen Licht."]
    document = await a_plan(connection, *said)
    model = Decomposer()
    context = n1_context(pool, tmp_path, model, database_url)
    small = replace(context, llm=llm_settings(llm_context_tokens=20_000, llm_max_output_tokens=1_000))

    assert await started(connection, document, small) == "done"
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["counts"]["too_long"], result["cut"]) == ("done", 1, [])
    assert [each["text_hash"] for each in result["too_long"]] == [text_hash(long)]
    assert await count_due(connection, document.id) == {"due": 0, "cut": 0, "unformed": 0, "too_long": 1}
    assert model.asked == [[said[0], said[2]]]

    # none is left but that one: nothing is asked, and the document's next step does not wait for it
    steps = await jobs_made(connection, LINK_KIND)
    await complete(connection, await claimed(connection, LINK_KIND), None)
    assert await started(connection, document, small) == "done"
    _, (outcome, result) = await n1_runs(connection, document)
    assert (outcome, result["counts"]["too_long"], result["asked"]) == ("done", 1, 1)
    assert (len(model.asked), await jobs_made(connection, LINK_KIND)) == (1, steps + 1)

    assert await started(connection, document, context) == "done"
    assert len(await decomposed(connection, document)) == 3


async def test_a_window_set_too_small_for_any_statement_fails_the_run(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = wordings(5)
    document = await a_plan(connection, *said)
    model = Decomposer()
    context = n1_context(pool, tmp_path, model, database_url)
    small = replace(context, llm=llm_settings(llm_context_tokens=16_000, llm_max_output_tokens=16_000))

    assert await started(connection, document, small) == "prefix_too_long"

    assert (model.asked, await jobs_made(connection, LINK_KIND)) == ([], 0)
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["failure"], result["cut"]) == ("failed", "prefix_too_long", [])
    # none can be asked as things stand, and whoever reads the document is told so of each
    assert [each["text_hash"] for each in result["too_long"]] == [text_hash(text) for text in said]
    assert await count_due(connection, document.id) == {"due": 0, "cut": 0, "unformed": 0, "too_long": 5}
    assert await rows(connection, "SELECT count(*) FROM decomposition") == [(0,)]
    assert await started(connection, document, context) == "done"
    assert await decomposed(connection, document) == said


async def test_a_provider_s_error_after_failures_holds_none_of_them_back(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    # a provider going down answers out of form first: with each attempt some more would be held back
    pool, connection = setup
    said = wordings(75)
    document = await a_plan(connection, *said)
    before = n1_context(pool, tmp_path, Decomposer(left_out=said[25:]), database_url)
    assert await started(connection, document, before) == "done"

    for _ in range(3):
        failed: list[str] = []

        def answer(messages: list[ModelMessage], info: AgentInfo, alone: list[str] = failed) -> ModelResponse:
            asked = asked_in(messages)
            if len(set(alone)) == 20 and asked != alone[-1:]:
                raise ModelAPIError("gpt-6-luna", "gone")
            if len(asked) == 1:
                alone += asked
            return unformed(info)

        with pytest.raises(ModelAPIError):
            await started(connection, document, n1_context(pool, tmp_path, answer, database_url))
        assert len(set(failed)) == 20

    assert [result["unformed"] for _, result in await n1_runs(connection, document)] == [[]] * 4
    mended = n1_context(pool, tmp_path, Decomposer(), database_url)
    assert await started(connection, document, mended) == "done"
    assert await decomposed(connection, document) == said


@pytest.mark.parametrize("answered", [True, False])
async def test_an_end_with_nothing_waiting_is_none_s_fault(answered: bool) -> None:
    in_vain: InVain[str] = InVain()
    assert (in_vain.end(answered=answered), in_vain.failed) == ([], None)


async def test_a_budget_spent_after_an_answer_leaves_what_failed_noted(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = [*wordings(25), LONG, "Sie messen " + "d e f " * 2_500 + "genau."]
    document = await a_plan(connection, *said)
    model = Failing(cut, [" ".join(LONG.split())])

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(asked_in(messages)) == 1:  # after this one nothing is left
            await connection.execute("UPDATE quota SET token_limit = 1")
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    assert await started(connection, document, context) == "budget_exhausted"

    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, len(result["cut"])) == ("budget_exhausted", 1)
