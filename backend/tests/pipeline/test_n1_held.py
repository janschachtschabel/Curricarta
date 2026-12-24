"""What interpret.run holds back (plan M3b E2): one statement whose answer is always cut, or never takes the
form, is noted and passed over - it keeps neither the document's next step from being made nor is it paid for
at every start -, while a model that answers nothing at all ends the run after one batch. A model stands in
(FunctionModel); the numbers of requests are those of two starts."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db import decompose_notes
from app.jobs.outcome import PermanentError
from app.jobs.queue import complete
from app.pipeline.interpretation import LINK_KIND
from app.pipeline.n1_decompose import interpret_document
from tests.llm.test_client import llm_settings
from tests.pipeline.n1_support import (
    Decomposer,
    a_plan,
    answered,
    asked_in,
    cut,
    decomposed,
    due,
    jobs_made,
    n1_context,
    n1_job,
    n1_runs,
    statement_named,
    wordings,
)
from tests.pipeline.test_run import setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture, shared with test_run

Fails = Callable[[AgentInfo], ModelResponse]


def unformed(info: AgentInfo) -> ModelResponse:
    return answered({}, info)


class Failing:
    """``fails`` where a request asks for one of ``hard``, any where None; else decomposes. ``asked`` counts
    the statements of each request, those asked again for their form with them."""

    def __init__(self, fails: Fails, hard: list[str] | None) -> None:
        self.fails, self.hard, self.model = fails, hard, Decomposer()
        self.asked: list[int] = []

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked = asked_in(messages)
        self.asked.append(len(asked))
        if self.hard is None or any(wording in asked for wording in self.hard):
            return self.fails(info)
        return self.model(messages, info)


async def started(connection: Any, document: Any, context: Any) -> str:
    """How a start of the job ended; the job done with, for the next."""
    job = await n1_job(connection, document)
    try:
        await interpret_document(context, job)
    except PermanentError as ended:
        return ended.code
    finally:
        await complete(connection, job, None)
    return "done"


# six requests have the hard one in them (25, 12, 6, 3, 2, 1), five the others; one out of form is asked
# three times
@pytest.mark.parametrize(
    ("fails", "kind", "requests"), [(cut, "cut", 11), (unformed, "unformed", 23)], ids=["cut", "unformed"]
)
async def test_one_statement_no_answer_comes_for_is_passed_over_and_not_asked_again(
    setup: Any, tmp_path: Path, database_url: str, fails: Fails, kind: str, requests: int
) -> None:
    pool, connection = setup
    said = wordings(25)
    document = await a_plan(connection, *said)
    model = Failing(fails, [said[7]])
    context = n1_context(pool, tmp_path, model, database_url)

    assert await started(connection, document, context) == "done"

    assert len(model.asked) == requests
    assert await decomposed(connection, document) == said[:7] + said[8:]
    assert await jobs_made(connection, LINK_KIND) == 1
    statement, _, text_hash = await statement_named(connection, document, said[7])
    noted: dict[str, Any] = {"statement": str(statement), "text_hash": text_hash}
    if kind == "cut":
        noted["cap"] = llm_settings().llm_max_output_tokens
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result[kind], result["counts"]) == (
        "done", [noted],
        {"decomposed": 24, "empty": 0, "cut": 0, "unformed": 0, "unanswered": 0} | {kind: 1},
    )  # fmt: skip

    model.asked.clear()
    assert await started(connection, document, context) == "done"
    assert model.asked == []


@pytest.mark.parametrize("place", [0, 24], ids=["first", "last"])
async def test_the_hard_statement_may_stand_before_any_that_is_answered(
    setup: Any, tmp_path: Path, database_url: str, place: int
) -> None:
    pool, connection = setup
    said = wordings(25)
    document = await a_plan(connection, *said)
    model = Failing(cut, [said[place]])

    assert await started(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    [(_, result)] = await n1_runs(connection, document)
    assert (len(result["cut"]), result["counts"]["cut"], result["counts"]["decomposed"]) == (1, 1, 24)


@pytest.mark.parametrize(
    ("fails", "code", "times"),
    [(cut, "answer_cut", 1), (unformed, "model_unanswered", 3)],
    ids=["cut", "unformed"],
)
async def test_a_model_that_answers_nothing_costs_one_batch_at_most_and_holds_nothing_back(
    setup: Any, tmp_path: Path, database_url: str, fails: Fails, code: str, times: int
) -> None:
    pool, connection = setup
    said = wordings(100)
    document = await a_plan(connection, *said)
    model = Failing(fails, None)
    context = n1_context(pool, tmp_path, model, database_url, extract_concurrency=4)

    for _ in range(2):  # nobody mended it between the starts
        model.asked.clear()
        assert await started(connection, document, context) == code
        # one batch halved to its statements, 2 x 25 - 1; the three beside it asked once
        assert len(model.asked) == (49 + 3) * times
    assert await due(connection, document) == said
    assert await jobs_made(connection, LINK_KIND) == 0
    for outcome, result in await n1_runs(connection, document):
        assert (outcome, result["cut"], result["unformed"]) == ("failed", [], [])


async def test_a_statement_cut_alone_is_held_back_where_an_earlier_run_was_answered(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    # as after an edit: nothing beside it says that the model answers under this cap, the earlier run does
    pool, connection = setup
    said = wordings(2)
    document = await a_plan(connection, *said)
    first = Decomposer(left_out=[said[1]])
    assert await started(connection, document, n1_context(pool, tmp_path, first, database_url)) == "done"
    model = Failing(cut, None)
    context = n1_context(pool, tmp_path, model, database_url)

    assert await started(connection, document, context) == "done"
    assert await started(connection, document, context) == "done"
    assert model.asked == [1]

    # under a lower cap the run before proves nothing
    await connection.execute("DELETE FROM decomposition")
    lower = replace(context, llm=llm_settings(llm_max_output_tokens=2_000))
    assert await started(connection, document, lower) == "answer_cut"


async def test_an_earlier_answer_does_not_speak_for_a_model_that_answers_none_of_several(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    # a provider gone bad since: were each statement blamed, the document would be held back whole
    pool, connection = setup
    said = wordings(4)
    document = await a_plan(connection, *said)
    first = Decomposer(left_out=said[1:])
    assert await started(connection, document, n1_context(pool, tmp_path, first, database_url)) == "done"
    model = Failing(unformed, None)

    context = n1_context(pool, tmp_path, model, database_url)
    assert await started(connection, document, context) == "model_unanswered"

    [_, (_, result)] = await n1_runs(connection, document)
    assert (result["unformed"], await due(connection, document)) == ([], said[1:])


async def test_what_is_held_back_is_asked_once_the_cap_the_model_or_the_question_is_another(
    setup: Any, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    said = wordings(3)
    document = await a_plan(connection, *said)

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked = asked_in(messages)
        if said[0] in asked:
            return cut(info)
        return unformed(info) if said[1] in asked else Decomposer()(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    assert await started(connection, document, context) == "done"
    assert context.llm is not None

    async def asked_under(**changes: Any) -> list[str]:
        model = Decomposer(left_out=said)
        llm = llm_settings(**changes)
        assert await started(
            connection, document, replace(n1_context(pool, tmp_path, model, database_url), llm=llm)
        ) == "done"  # fmt: skip
        return [wording for request in model.asked for wording in request]

    cap = context.llm.llm_max_output_tokens
    assert await asked_under() == []
    assert await asked_under(llm_max_output_tokens=cap - 1) == []
    assert await asked_under(llm_max_output_tokens=cap + 1) == [said[0]]
    assert await asked_under(openai_model="gpt-6-sol") == [said[1]]
    monkeypatch.setattr("app.pipeline.prompts.n1.PROMPT_VERSION", "n1-decompose/next")
    assert await asked_under() == [said[1]]


async def test_a_note_paid_for_outlives_the_cancel_that_comes_with_it(
    setup: Any, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    said = wordings(2)
    document = await a_plan(connection, *said)
    real, noting, go = decompose_notes.note, asyncio.Event(), asyncio.Event()

    async def slow(*given: Any, **kept: Any) -> None:
        if kept.get("cut"):
            noting.set()
            await go.wait()
        await real(*given, **kept)

    monkeypatch.setattr("app.pipeline.n1_decompose.note", slow)
    model = Failing(cut, [said[1]])
    job = await n1_job(connection, document)
    running = asyncio.create_task(interpret_document(n1_context(pool, tmp_path, model, database_url), job))
    await asyncio.wait_for(noting.wait(), 10)
    running.cancel()
    go.set()
    with pytest.raises(asyncio.CancelledError):
        await running

    async with asyncio.timeout(10):
        while not (await n1_runs(connection, document))[0][1]["cut"]:
            await asyncio.sleep(0.02)


async def test_what_every_answer_leaves_out_is_asked_once_a_run(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = wordings(3)
    document = await a_plan(connection, *said)
    model = Decomposer(left_out=said)

    assert await started(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert model.asked == [said]
    [(_, result)] = await n1_runs(connection, document)
    assert result["counts"] == {"decomposed": 0, "empty": 0, "cut": 0, "unformed": 0, "unanswered": 3}


async def test_a_statement_too_long_for_the_model_is_held_back_unasked(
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
    assert await started(connection, document, small) == "done"

    assert model.asked == [[said[0], said[2]]]
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["counts"]["cut"], result["cut"][0]["cap"]) == ("done", 1, 1_000)


async def test_long_statements_are_asked_in_batches_of_their_own(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    long = ["Sie messen " + f"Strom{number} " * 900 + "genau." for number in range(3)]
    said = ["Sie messen Strom.", *long, "Sie messen Licht."]
    document = await a_plan(connection, *said)
    model = Decomposer()

    assert await started(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert len(model.asked) > 1
    assert [wording for request in model.asked for wording in request] == [" ".join(s.split()) for s in said]
