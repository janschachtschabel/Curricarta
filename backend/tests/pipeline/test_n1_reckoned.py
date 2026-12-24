"""What an interpretation will ask and cost, before it asks (app/pipeline/n1_estimate.py; plan M3b E4).
The watch: test_n1_watch.py. A model stands in (FunctionModel), never a provider."""

from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from pydantic_ai.messages import ModelRequest, UserPromptPart

from app.db.candidates import Candidate
from app.db.concept_links import Holder
from app.db.documents import Document, document_for_job
from app.db.snapshot import snapshot
from app.jobs.context import JobContext
from app.llm.metering import Weights, estimate_input
from app.pipeline import n1_batches, n1_link_batches
from app.pipeline.n1_estimate import interpretation_estimate
from app.pipeline.n1_reckoned import EXPECTED_CANDIDATE_TOKENS, Reckoned, decompose_answer
from app.pipeline.prompts.n1_link import LinkItem, link_task
from app.pipeline.reckoned import Request
from app.usage.ledger import usage_of
from tests.db.concept_rows import add_concept
from tests.pipeline.n1_link_support import (
    Chooser,
    a_plan_of,
    choice,
    linked,
    sync,
)
from tests.pipeline.n1_support import (
    Decomposer,
    Failing,
    a_plan,
    cut,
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
    assert found["more_with_full_lists"] == (14 * 40 - shown) * 22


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
    assert (found["charged_expected"], found["charged_once_at_cap"], found["room"]) == (0, 0, 0)
    assert found["one_always_cut_adds"] == {"requests": 0, "tokens": 0, "charged": 0}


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
        "tokens_per_candidate_shown": 22,
        "tokens_per_text_projected": 40,
    }
    assert after["link"]["basis"] == "reckoned"
    parts = (before["decompose"], before["link"])
    assert before["total"]["charged_expected"] == sum(part["charged_expected"] for part in parts)
    total = before["total"]
    assert (next(iter(before)), next(iter(total))) == ("total", "left_needed")
    assert total["left_if_lists_stay_short"] == total["charged_expected"] + max(
        part["room"] for part in parts
    )
    # ten texts of 40 candidates each, beside the question itself
    more = before["link"]["more_with_full_lists"]
    assert total["left_needed"] == total["left_if_lists_stay_short"] + more
    assert before["link"]["input_tokens"] + more > 41 * 40 * 22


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

    two, four = (Reckoned(requests, (1, 25, 25), decompose_answer, at_once) for at_once in (2, 4))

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


def test_a_candidate_is_assumed_as_long_as_one_with_a_broader_concept() -> None:
    labels = ("Reihenschaltung", "Ohmsches Gesetz", "Magnetisches Feld", "Brechung des Lichts")
    above = ("Elektrizitätslehre", "Elektrischer Stromkreis", "Magnetismus", "Geometrische Optik")
    offered = tuple(
        Candidate(uuid4(), label, broader, {}, 1.0) for label, broader in zip(labels, above, strict=True)
    )

    def counted(candidates: tuple[Candidate, ...]) -> int:
        item = LinkItem("e1", "Strom", (Holder("node", uuid4()),), candidates)
        request = ModelRequest(parts=[UserPromptPart(link_task([item]))])
        return estimate_input([], request, instructions=None, schema=None)

    tokens = (counted(offered * 10) - counted(())) / 40
    assert 0.9 * EXPECTED_CANDIDATE_TOKENS < tokens <= EXPECTED_CANDIDATE_TOKENS


async def test_what_one_statement_always_cut_adds_is_told(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    said = wordings(25)
    document = await a_plan(connection, *said)
    model = Failing(cut, [said[24]])
    context = n1_context(pool, tmp_path, model, database_url)
    found = (await estimated(context, document, database_url))["decompose"]

    assert await started(connection, document, context) == "done"

    adds = found["one_always_cut_adds"]
    assert model.asked == [25, 12, 13, 6, 7, 3, 4, 2, 2, 1, 1]
    assert adds["requests"] == len(model.asked) - 1
    # six answers cut at the cap of 4,000; five others, one of which is the batch's own less the one cut
    good = sum(min(4_000, count * 170 + 800) for count in (12, 6, 3, 2, 1))
    output = 6 * 4_000 + good - 4_000
    assert adds["tokens"] == 10 * found["input_tokens"] + output
    assert adds["charged"] == 10 * found["input_tokens"] + 5 * output
    usage = await usage_of(connection, document.owner_id)
    assert found["charged_once_at_cap"] < usage.tokens_spent <= found["charged_expected"] + adds["charged"]


async def test_what_one_text_always_cut_adds_is_told(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, *(f"Klang {number}" for number in range(1, 11)))
    context = n1_context(pool, tmp_path, never, database_url)

    adds = (await estimated(context, document, database_url))["link"]["one_always_cut_adds"]

    assert adds["requests"] == 8  # ten, five, three, two and one are cut; five, two, one and one answered
    assert adds["charged"] >= 5 * 5 * 4_000
