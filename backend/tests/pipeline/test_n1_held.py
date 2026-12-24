"""What interpret.run holds back (plan M3b E2): one statement whose answer is always cut, or never takes the
form, is noted and passed over: it keeps neither the document's next step from being made nor is it paid for
at every start. Where it is the model that fails: test_n1_in_vain.py. A model stands in (FunctionModel)."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.pipeline.interpretation import LINK_KIND
from tests.llm.test_client import llm_settings
from tests.pipeline.n1_support import (
    Decomposer,
    Failing,
    Fails,
    a_plan,
    asked_in,
    cut,
    decomposed,
    jobs_made,
    n1_context,
    n1_runs,
    started,
    statement_named,
    unformed,
    wordings,
)
from tests.pipeline.test_run import setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture, shared with test_run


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
        {"decomposed": 24, "empty": 0, "cut": 0, "unformed": 0, "unanswered": 0, "too_long": 0}
        | {kind: 1},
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
    assert result["counts"] == {
        "decomposed": 0,
        "empty": 0,
        "cut": 0,
        "unformed": 0,
        "unanswered": 3,
        "too_long": 0,
    }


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
