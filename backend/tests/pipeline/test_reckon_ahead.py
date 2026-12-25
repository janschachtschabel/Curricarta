"""What reading a source will cost, reckoned before there is a document (app/pipeline/reckon_ahead.py): no
model asked, nothing written. The figures the formula is held against are those reckoned and measured in the
acceptance of M1, numbers alone."""

from decimal import Decimal
from typing import Any

import pytest

from app.db.documents import DocumentError
from app.db.runs import done_stages
from app.llm.metering import Weights
from app.pipeline.estimate import reckon
from app.pipeline.prefix import prefix_budget
from app.pipeline.reckon_ahead import Ahead, figures, reckon_ahead, reckoned_for
from app.pipeline.reckoned import Request
from app.pipeline.x1_reckoned import counting_model
from tests.llm.test_client import llm_settings
from tests.pipeline.test_run import a_document, block, rows, setup
from tests.support import make_settings

__all__ = ["setup"]  # the database with the ontology's vocabularies and a pool, shared with test_run

LUNA = Weights(Decimal("0.1"), Decimal(5))
ONTOLOGY = make_settings().ontology_dir
LLM = llm_settings()
WRITTEN = ("document", "entity", "extraction_run", "node", "job", "llm_usage", "usage_reservation")
# prefix, units, X1's requests and their input together, expected tokens
ACCEPTANCE = [
    (40_000, 45, 3, 26_000, 580_000),
    (21_000, 23, 2, 18_000, 270_000),
    (106_000, 50, 3, 26_000, 1_040_000),
    (58_000, 163, 6, 50_000, 2_220_000),
    (141_000, 222, 14, 114_000, 5_090_000),
]


def reckoned(
    x1: list[Request], units: int, prefix: int, *, beside: int = 1_928, cap: int = 16_000, at_once: int = 0
) -> Ahead:
    """By the prefix alone; ``at_once`` 0 as the acceptance reckoned: each request reads it from the cache."""
    reading = Request("x4.unit", int(1.1 * prefix) + beside, prefix, cap)
    return figures(x1, units, reading, prefix, beside=beside, budget=900_000, weights=LUNA, at_once=at_once)


def x1_of(requests: int, tokens: int) -> list[Request]:
    return [Request("x1.outline", tokens // requests, 0, 16_000)] * requests


@pytest.mark.parametrize(("prefix", "units", "requests", "x1", "expected"), ACCEPTANCE)
def test_the_figures_of_the_acceptance_documents_come_out_near(
    prefix: int, units: int, requests: int, x1: int, expected: int
) -> None:
    ahead = reckoned(x1_of(requests, x1), units, prefix)

    assert expected <= ahead.expected <= 1.25 * expected  # near, and never below


@pytest.mark.parametrize(
    ("prefix", "units", "requests", "x1", "unfavourable"),
    [(40_000, 54, 3, 26_000, 1_010_000), (21_000, 26, 2, 18_000, 460_000)],
)
def test_the_unfavourable_figures_come_out_near(
    prefix: int, units: int, requests: int, x1: int, unfavourable: int
) -> None:
    ahead = reckoned(x1_of(requests, x1), units, prefix)

    assert unfavourable <= ahead.unfavourable <= 1.25 * unfavourable


def test_an_answer_is_reckoned_at_its_cap_at_the_most() -> None:
    ahead = reckoned([], 10, 1_000, beside=100, cap=500)

    # X3, then ten units: 1,100 of the prefix from the cache at a tenth, 100 beside, a tenth of the text with
    # its margin, rounded up
    assert ahead.expected == (110 + 100 + 2_500) + 10 * (110 + 100 + 111 + 2_500)
    assert ahead.unfavourable == 1.5 * 2_710 + 10 * 2_821


def test_the_first_asked_at_once_read_the_prefix_whole() -> None:
    cached, first = (reckoned([], 10, 10_000, at_once=at_once) for at_once in (0, 4))

    assert first.expected - cached.expected == (1 + 4) * 9_900  # X3's, and four units'
    assert (cached.whole, first.whole) == (0, 4 * 9_900)  # of the units: what a job begun anew reads again
    # four answers held at their cap, booked at the mean, and a cached prefix held whole
    assert first.room == 4 * ((16_000 - 1_358) * 5 + 9_900)


def test_x1_and_x3_have_their_room_where_no_unit_asks_for_more() -> None:
    ahead = reckoned(x1_of(2, 40_000), 0, 10_000, at_once=4)

    assert ahead.room == (16_000 - 1_358) * 5


def test_without_a_breakpoint_every_unit_reads_the_prefix_whole() -> None:
    plain = Request("x4.unit", 11_100, 0, 16_000)
    ahead = figures([], 10, plain, 10_000, beside=100, budget=900_000, weights=LUNA, at_once=4)

    assert ahead.expected == (11_100 + 6_790) + 10 * (11_100 + 1_100 + 6_790)


def test_each_window_is_read_whole_by_the_first_at_once() -> None:
    # 30,000 tokens in windows of 10,000, each section read in three: nine of them, for a hundred units
    reading = Request("x4.unit", 33_100, 30_000, 16_000)
    ahead = figures([], 100, reading, 30_000, beside=100, budget=10_000, weights=LUNA, at_once=4)

    assert (ahead.prefix_tokens, ahead.reads_in_windows) == (10_000, True)
    assert ahead.expected == (11_100 + 6_790) + 100 * (1_100 + 100 + 330 + 6_790) + 9 * 4 * 9_900
    assert ahead.whole == 9 * 4 * 9_900


def test_nothing_to_ask_of_no_unit() -> None:
    assert reckoned([], 0, 1_000).units == 0


@pytest.mark.pg
@pytest.mark.anyio
async def test_reckoning_asks_no_model_and_writes_no_document(
    setup: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    document = await a_document(connection)

    async def never(*_: Any, **__: Any) -> Any:
        raise AssertionError("the reckoning asks no model")

    async def counts() -> list[int]:
        return [(await rows(connection, f"SELECT count(*) FROM {table}"))[0][0] for table in WRITTEN]  # noqa: S608

    before = await counts()
    async with counting_model(LLM) as model:
        monkeypatch.setattr(type(model), "request", never)
        asked = await reckon(connection, LLM, document, model, ONTOLOGY)
    ahead = await reckon_ahead(pool, ONTOLOGY, LLM, document.conversion_id, "school", ["DE-NW"], at_once=4)

    assert await counts() == before
    assert await done_stages(connection, document.id) == set()
    # as the command reckons the document once it is there
    assert ahead.units == asked.guessed_units
    assert ahead.prefix_tokens >= (asked.prefix_tokens or 0) > 0  # the subkinds X4 lists beside
    assert sum(1 for request in asked.requests if request.purpose.startswith("x1.")) == 2
    assert 0 < ahead.expected < ahead.unfavourable
    assert not ahead.reads_in_windows


@pytest.mark.pg
@pytest.mark.anyio
async def test_a_text_no_window_holds_is_reckoned_at_the_largest_prefix_and_says_so(setup: Any) -> None:
    pool, connection = setup
    text = "Die Lernenden beschreiben Vorgänge. " * 40
    long = [block(f"p{1 + n // 134}-b{n}", text) for n in range(1, 400)]
    document = await a_document(connection, blocks=long)
    narrow = llm_settings(llm_context_tokens=60_000, llm_max_output_tokens=4_000)

    ahead = await reckon_ahead(pool, ONTOLOGY, narrow, document.conversion_id, "school", [], at_once=4)

    assert ahead.reads_in_windows
    assert ahead.prefix_tokens == prefix_budget(60_000, 4_000)


@pytest.mark.pg
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("sector", "regions", "code"),
    [("nirgends", [], "unknown_sector"), ("school", ["DE-XX"], "unknown_region")],
)
async def test_no_document_can_be_made_of_it_is_said_before_it_is_paid(
    setup: Any, sector: str, regions: list[str], code: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)

    with pytest.raises(DocumentError) as refused:
        await reckon_ahead(pool, ONTOLOGY, LLM, document.conversion_id, sector, regions, at_once=4)

    assert refused.value.code == code


def test_what_a_reckoning_holds_for_names_all_it_was_reckoned_by() -> None:
    other: list[dict[str, Any]] = [
        {"openai_model": "gpt-6-sol"},
        {"llm_max_output_tokens": 8_000},
        {"llm_output_weight": 6},
        {"llm_cached_input_weight": 0.2},
        {"llm_context_tokens": 60_000},
        {"llm_provider": "openai-compatible"},
    ]
    held = {reckoned_for(LLM, 4, 3), reckoned_for(LLM, 4, 4), reckoned_for(LLM, 5, 3)}
    held |= {reckoned_for(llm_settings(**values), 4, 3) for values in other}

    assert len(held) == 3 + len(other)
    assert reckoned_for(LLM, 4, 3) in held
