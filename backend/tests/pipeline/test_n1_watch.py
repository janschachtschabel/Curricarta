"""The watch before the first request of interpret.run and interpret.link (app/pipeline/n1_reckoned.py;
plan M3b E4), at the edge the estimate tells, and how the jobs end that it speaks of. A model stands in
(FunctionModel), never a provider."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import psycopg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo
from pydantic_ai.usage import RequestUsage

from app.db.decompositions import count_due
from app.embedding.base import EMBEDDERS
from app.pipeline import n1_reckoned
from app.pipeline.interpretation import LINK_KIND
from tests.db.concept_rows import add_concept
from tests.db.test_candidates import embed
from tests.llm.test_client import llm_settings
from tests.pipeline.n1_link_support import (
    MEASURE,
    Chooser,
    a_plan_of,
    holder_of,
    labels_linked,
    linked,
    links_of,
    sync,
)
from tests.pipeline.n1_support import (
    Decomposer,
    a_plan,
    decomposed,
    jobs_made,
    n1_context,
    n1_runs,
    started,
    wordings,
)
from tests.pipeline.test_estimate import Reserved, reserved
from tests.pipeline.test_n1_reckoned import estimated, left, names_nothing, never, small_batches
from tests.pipeline.test_run import rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["reserved", "setup", "small_batches", "sync"]  # the fixtures


async def test_a_run_past_the_budget_ends_before_its_first_request(
    setup: Any, tmp_path: Path, database_url: str, small_batches: None
) -> None:
    # a token below what the estimate says must be left; with it, the next start goes through
    pool, connection = setup
    said = wordings(6)
    document = await a_plan(connection, *said)
    model = Decomposer()
    context = n1_context(pool, tmp_path, model, database_url)
    found = (await estimated(context, document, database_url))["decompose"]
    needed = found["charged_expected"] + found["room"]
    await left(connection, document, needed - 1)

    assert await started(connection, document, context) == "run_over_budget"

    assert (model.asked, await n1_runs(connection, document)) == ([], [])
    assert await rows(connection, "SELECT count(*) FROM llm_usage") == [(0,)]
    assert await jobs_made(connection, LINK_KIND) == 0

    await left(connection, document, needed)
    assert await started(connection, document, context) == "done"
    assert await decomposed(connection, document) == said
    assert await jobs_made(connection, LINK_KIND) == 1


async def test_a_run_past_the_budget_leaves_standing_what_the_last_one_noted(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.", "Sie messen " + "Strom " * 3_000 + "genau.")
    context = n1_context(pool, tmp_path, Decomposer(), database_url)
    small = replace(context, llm=llm_settings(llm_context_tokens=20_000, llm_max_output_tokens=1_000))
    assert await started(connection, document, small) == "done"
    await left(connection, document, 10)

    # its window holds the long one by now, the account's budget does not
    assert await started(connection, document, context) == "run_over_budget"

    assert (await count_due(connection, document.id))["too_long"] == 1


async def test_a_start_after_a_break_is_watched_for_the_rest_alone(
    setup: Any, tmp_path: Path, database_url: str, small_batches: None
) -> None:
    pool, connection = setup
    said = wordings(6)
    document = await a_plan(connection, *said)
    model = Decomposer()

    def broken(messages: Any, info: Any) -> Any:
        if model.asked:
            raise RuntimeError("the worker breaks")
        return model(messages, info)

    context = n1_context(pool, tmp_path, model, database_url)
    whole = (await estimated(context, document, database_url))["decompose"]
    with pytest.raises(RuntimeError):
        await started(connection, document, n1_context(pool, tmp_path, broken, database_url))
    rest = (await estimated(context, document, database_url))["decompose"]
    assert (whole["requests"], rest["requests"]) == (3, 2)
    await left(connection, document, rest["charged_expected"] + rest["room"])

    assert await started(connection, document, context) == "done"

    assert await decomposed(connection, document) == said


async def test_the_choice_of_concepts_past_the_budget_leaves_what_the_rules_link(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, small_batches: None
) -> None:
    pool, connection = setup
    add_concept(sync, None, "Strom")
    document = await a_plan_of(connection, "Strom", "Licht", "Schall", "Druck", operator=MEASURE)
    model = Chooser()
    context = n1_context(pool, tmp_path, model, database_url)
    found = (await estimated(context, document, database_url))["link"]
    needed = found["charged_expected"] + found["room"]
    await left(connection, document, needed - 1)

    assert await linked(connection, document, context) == "run_over_budget"

    assert model.asked == []
    assert await labels_linked(connection, document) == {"Strom": ["Strom"]}
    assert len(await links_of(connection, document, "expresses")) == 1
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["failure"]) == ("failed", "run_over_budget")

    await left(connection, document, needed)
    assert await linked(connection, document, context) == "done"
    assert model.texts == [["Licht", "Schall"], ["Druck"]]
    assert len(await links_of(connection, document, "expresses")) == 4


async def test_the_watch_switched_off_lets_the_run_spend_until_the_budget_ends(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(2))
    context = n1_context(pool, tmp_path, Decomposer(), database_url, extract_budget_watch=False)
    await left(connection, document, 10)

    assert await started(connection, document, context) == "budget_exhausted"
    assert [outcome for outcome, _ in await n1_runs(connection, document)] == ["budget_exhausted"]


async def test_an_account_without_a_limit_is_not_reckoned(
    setup: Any, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(2))
    monkeypatch.setattr(n1_reckoned, "request_of", never)

    context = n1_context(pool, tmp_path, Decomposer(), database_url)
    assert await started(connection, document, context) == "done"


async def test_the_requests_side_by_side_count_in_the_estimate_and_in_the_watch(
    setup: Any, tmp_path: Path, database_url: str, small_batches: None
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(6))
    model = Decomposer()
    context = n1_context(pool, tmp_path, model, database_url, extract_concurrency=4)
    found = (await estimated(context, document, database_url))["decompose"]
    assert found["room"] == 3 * 5 * (4_000 - 1_140)  # three of two statements each
    await left(connection, document, found["charged_expected"] + found["room"] - 1)

    assert await started(connection, document, context) == "run_over_budget"

    assert model.asked == []


async def test_candidates_found_by_vectors_count_in_the_estimate_and_in_the_watch(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, reserved: Reserved
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Stromstärke im Haushalt")
    concept = add_concept(sync, None, "Ampere")  # no word of the text
    subject = (await holder_of(connection, document, "Stromstärke im Haushalt")).id
    version = EMBEDDERS["m2v"].version
    embed(sync, subject, document.id, "Stromstärke im Haushalt", (1.0, 0.0), version=version)
    embed(sync, concept, None, "Ampere", (1.0, 0.0), version=version)
    model = Chooser(names_nothing)
    context = n1_context(pool, tmp_path, model, database_url, embedding_models="m2v")
    found = (await estimated(context, document, database_url))["link"]
    needed = found["charged_expected"] + found["room"]
    await left(connection, document, needed - 1)

    assert await linked(connection, document, context) == "run_over_budget"
    await left(connection, document, needed)
    assert await linked(connection, document, context) == "done"

    assert model.asked[0][0].candidates == ("Ampere",)
    assert found["input_tokens"] == sum(asked for _, asked, _ in reserved)


async def test_the_limit_told_for_a_first_document_carries_the_run_to_its_end(
    setup: Any, tmp_path: Path, database_url: str, reserved: Reserved, small_batches: None
) -> None:
    # each answer proposes concepts the questions after it show; the provider charges what was reserved, and
    # answers as long as assumed. The leaner number ends the same run partway
    pool, connection = setup
    texts = [f"Spannung {number} im Netz" for number in range(1, 121)]
    model = Chooser()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        made = model(messages, info)
        made.usage = RequestUsage(input_tokens=reserved[-1][1], output_tokens=1_200)
        return made

    context = n1_context(pool, tmp_path, answer, database_url, extract_budget_watch=False)
    ends = {}
    for name in ("left_if_lists_stay_short", "left_needed"):
        document = await a_plan_of(connection, *texts)
        total = (await estimated(context, document, database_url))["total"]
        await left(connection, document, total[name])
        ends[name] = await linked(connection, document, context)

    assert ends == {"left_if_lists_stay_short": "budget_exhausted", "left_needed": "done"}


async def test_with_the_switch_off_the_job_is_told_to_end_locked(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(2))
    context = n1_context(pool, tmp_path, Decomposer(), database_url, interpretation_enabled=False)

    found = await estimated(context, document, database_url)

    assert (found["job_ends_as"], found["decompose"]["requests"]) == ("interpretation_locked", 1)
    assert await started(connection, document, context) == "interpretation_locked"
