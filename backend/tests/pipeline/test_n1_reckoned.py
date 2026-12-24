"""What an interpretation will ask and cost, before it asks (app/pipeline/n1_estimate.py), and the watch
before the first request of each of its jobs (app/pipeline/n1_reckoned.py; plan M3b E4). A model stands in
(FunctionModel), never a provider."""

from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest

from app.db.documents import Document, document_for_job
from app.db.snapshot import snapshot
from app.jobs.context import JobContext
from app.llm.metering import Weights
from app.pipeline import n1_batches, n1_link_batches, n1_reckoned
from app.pipeline.interpretation import LINK_KIND
from app.pipeline.n1_estimate import interpretation_estimate
from app.pipeline.n1_reckoned import Reckoned
from app.pipeline.reckoned import Request
from app.usage.ledger import usage_of
from tests.db.concept_rows import add_concept
from tests.pipeline.n1_link_support import (
    MEASURE,
    Chooser,
    a_plan_of,
    choice,
    labels_linked,
    linked,
    links_of,
    sync,
)
from tests.pipeline.n1_support import (
    Decomposer,
    Failing,
    a_plan,
    cut,
    decomposed,
    jobs_made,
    n1_context,
    n1_runs,
    started,
    wordings,
)
from tests.pipeline.test_estimate import Reserved, reserved
from tests.pipeline.test_run import rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["reserved", "setup", "sync"]  # the fixtures


def never(*_: Any) -> Any:
    raise AssertionError("the estimate asks no model")


async def estimated(context: JobContext, document: Document, database_url: str) -> dict[str, Any]:
    async with snapshot(database_url) as connection:
        current = await document_for_job(connection, document.id)
        assert current is not None and context.llm is not None and context.model is not None
        return await interpretation_estimate(
            connection, context.settings, context.llm, current, context.model()
        )


async def left(connection: psycopg.AsyncConnection, document: Document, tokens: int | None) -> None:
    """Set the account's limit so that ``tokens`` are left of it."""
    usage = await usage_of(connection, document.owner_id)
    limit = None if tokens is None else usage.tokens_spent + usage.tokens_held + tokens
    await connection.execute(
        "UPDATE quota SET token_limit = %s WHERE account_id = %s", (limit, document.owner_id)
    )


def names_nothing(entry: Any) -> dict[str, Any]:
    return choice(entry)


@pytest.fixture
def small_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(n1_batches, "STATEMENTS_PER_REQUEST", 2)
    monkeypatch.setattr(n1_link_batches, "ENTRIES_PER_REQUEST", 2)


async def test_the_estimate_asks_nothing(setup: Any, tmp_path: Path, database_url: str) -> None:
    # nor could it write: its connection reads one snapshot and refuses a write
    pool, connection = setup
    document = await a_plan(connection, *wordings(30))

    printed = await estimated(n1_context(pool, tmp_path, never, database_url), document, database_url)

    assert (printed["decompose"]["requests"], printed["decompose"]["statements"]) == (2, 30)
    assert await n1_runs(connection, document) == []
    assert await rows(connection, "SELECT count(*) FROM llm_usage") == [(0,)]


async def test_the_reckoned_requests_are_the_ones_asked(
    setup: Any, tmp_path: Path, database_url: str, reserved: Reserved
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(51))
    context = n1_context(pool, tmp_path, Decomposer(), database_url)
    found = (await estimated(context, document, database_url))["decompose"]

    assert await started(connection, document, context) == "done"

    assert found["basis"] == "reckoned"
    assert found["requests"] == len(reserved) == 3
    assert found["input_tokens"] == sum(asked for _, asked, _ in reserved)
    assert found["output_tokens"] == sum(cap for _, _, cap in reserved)
    # an answer at 170 a statement and 800 a request, at most its cap: of 25, 25 and one
    assert found["charged_expected"] == found["input_tokens"] + 5 * (4_000 + 4_000 + 170 + 800)


async def test_the_reckoned_questions_for_concepts_are_the_ones_asked(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, reserved: Reserved
) -> None:
    # what a rule settles is not among them: "Strom" is the label of a concept
    pool, connection = setup
    for label in ("Strom", "Netz", "Spannung im Netz"):
        add_concept(sync, None, label)
    texts = [f"Spannung {number} im Netz" for number in range(1, 24)]
    document = await a_plan_of(connection, *texts, "Strom", content=("Licht im Netz",))
    model = Chooser(names_nothing)
    context = n1_context(pool, tmp_path, model, database_url)
    found = (await estimated(context, document, database_url))["link"]

    assert await linked(connection, document, context) == "done"

    assert (found["basis"], found["texts"], found["known"]) == ("reckoned", 24, 1)
    assert found["requests"] == len(reserved) == 3
    assert found["input_tokens"] == sum(asked for _, asked, _ in reserved)
    assert found["charged_expected"] == found["input_tokens"] + 5 * 3 * 1_200
    # the questions after the first may show what the answers before proposed: up to 40 for each text
    shown = sum(len(entry.candidates) for request in model.asked[1:] for entry in request)
    assert found["more_with_full_lists"] == (14 * 40 - shown) * 13


async def test_statements_already_decomposed_cost_nothing(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    # nor does the one held back: its answer is cut however little is asked
    pool, connection = setup
    said = wordings(5)
    document = await a_plan(connection, *said)
    context = n1_context(pool, tmp_path, Failing(cut, [said[1]]), database_url)
    assert await started(connection, document, context) == "done"

    found = (await estimated(context, document, database_url))["decompose"]

    assert (found["statements"], found["held_back"], found["requests"]) == (0, 1, 0)
    assert (found["charged_expected"], found["charged_at_most"], found["room"]) == (0, 0, 0)


async def test_texts_already_answered_cost_nothing(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Aufgabe")
    model = Chooser(names_nothing)
    context = n1_context(pool, tmp_path, model, database_url)
    assert await linked(connection, document, context) == "done"

    found = (await estimated(context, document, database_url))["link"]

    assert (found["texts"], found["held_back"], found["requests"]) == (0, 2, 0)


async def test_before_the_decomposition_the_concepts_are_projected_from_the_statements(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(41))
    context = n1_context(pool, tmp_path, Decomposer(), database_url)

    before = await estimated(context, document, database_url)
    assert await started(connection, document, context) == "done"
    after = await estimated(context, document, database_url)

    assert before["link"]["basis"] == "projected_from_statements"
    assert (before["link"]["texts"], before["link"]["requests"]) == (41, 5)  # one a statement, ten a request
    assert before["link"]["input_tokens"] == 5 * 6_900
    assert before["assumptions"] == {
        "decompose_answer_tokens_per_statement": 170,
        "decompose_reasoning_tokens_per_request": 800,
        "link_answer_tokens_per_request": 1_200,
        "link_input_tokens_per_request_projected": 6_900,
        "link_texts_per_statement_projected": 1.0,
        "tokens_per_candidate_shown": 13,
    }
    assert after["link"]["basis"] == "reckoned"
    parts = (before["decompose"], before["link"])
    assert before["total"]["charged_expected"] == sum(part["charged_expected"] for part in parts)
    assert before["total"]["left_needed"] == before["total"]["charged_expected"] + max(
        part["room"] for part in parts
    )


async def test_titles_are_projected_beside_the_statements(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Licht", titles=("Optik",))
    await connection.execute("DELETE FROM decomposition WHERE document_id = %s", (document.id,))

    found = await estimated(n1_context(pool, tmp_path, never, database_url), document, database_url)

    assert (found["decompose"]["statements"], found["link"]["texts"]) == (2, 3)


def test_the_room_is_what_the_requests_side_by_side_hold_beyond_their_expectation() -> None:
    requests = [Request("n1.decompose", 1_000, 0, 16_000)] * 3
    weights = Weights(Decimal("0.1"), Decimal(5))

    two, four = (Reckoned(requests, [970, 5_050, 5_050], at_once) for at_once in (2, 4))

    assert two.expected(weights) == four.expected(weights) == 3_000 + 5 * (970 + 2 * 5_050)
    assert two.room(weights) == 2 * 5 * (16_000 - 970)  # the most any of them holds, for each
    assert four.room(weights) == 3 * 5 * (16_000 - 970)  # there are three
    assert (Reckoned().expected(weights), Reckoned().room(weights)) == (0, 0)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("UPDATE document SET edited_at = now() WHERE id = %s", "document_not_checked"),
        ("UPDATE document SET mem_iri = 'https://example.org/mem/1' WHERE id = %s", "not_interpretable"),
    ],
)
async def test_a_document_no_job_would_interpret_is_told_so(
    setup: Any, tmp_path: Path, database_url: str, change: str, code: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, *wordings(2))
    context = n1_context(pool, tmp_path, Decomposer(), database_url)
    await connection.execute(change, (document.id,))

    assert (await estimated(context, document, database_url))["job_ends_as"] == code
    assert await started(connection, document, context) == code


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
