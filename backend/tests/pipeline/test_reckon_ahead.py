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
from app.pipeline.reckon_ahead import figures, reckon_ahead, reckoned_for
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


def x1_of(requests: int, tokens: int) -> list[Request]:
    return [Request("x1.outline", tokens // requests, 0, 16_000)] * requests


@pytest.mark.parametrize(("prefix", "units", "requests", "x1", "expected"), ACCEPTANCE)
def test_the_figures_of_the_acceptance_documents_come_out_near(
    prefix: int, units: int, requests: int, x1: int, expected: int
) -> None:
    ahead = figures(x1_of(requests, x1), units, prefix, prefix, beside=1_928, cap=16_000, weights=LUNA)

    assert expected <= ahead.expected <= 1.25 * expected  # near, and never below


@pytest.mark.parametrize(
    ("prefix", "units", "requests", "x1", "unfavourable"),
    [(40_000, 54, 3, 26_000, 1_010_000), (21_000, 26, 2, 18_000, 460_000)],
)
def test_the_unfavourable_figures_come_out_near(
    prefix: int, units: int, requests: int, x1: int, unfavourable: int
) -> None:
    ahead = figures(x1_of(requests, x1), units, prefix, prefix, beside=1_928, cap=16_000, weights=LUNA)

    assert unfavourable <= ahead.unfavourable <= 1.25 * unfavourable


def test_an_answer_is_reckoned_at_its_cap_at_the_most() -> None:
    ahead = figures([], 10, 1_000, 1_000, beside=100, cap=500, weights=LUNA)

    assert ahead.expected == (1_000 + 100 + 2_500) + 10 * (100 + 100 + 100 + 2_500)
    assert ahead.unfavourable == 1.5 * 3_600 + 10 * 2_800


def test_nothing_to_ask_of_no_unit() -> None:
    assert figures([], 0, 1_000, 1_000, beside=100, cap=500, weights=LUNA).units == 0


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
    ahead = await reckon_ahead(pool, ONTOLOGY, LLM, document.conversion_id, "school", ["DE-NW"])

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

    ahead = await reckon_ahead(pool, ONTOLOGY, narrow, document.conversion_id, "school", [])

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
        await reckon_ahead(pool, ONTOLOGY, LLM, document.conversion_id, sector, regions)

    assert refused.value.code == code


def test_what_a_reckoning_holds_for_names_all_it_was_reckoned_by() -> None:
    held = {
        reckoned_for(LLM, 3),
        reckoned_for(LLM, 4),
        reckoned_for(llm_settings(openai_model="gpt-6-sol"), 3),
        reckoned_for(llm_settings(llm_max_output_tokens=8_000), 3),
        reckoned_for(llm_settings(llm_output_weight=6), 3),
        reckoned_for(llm_settings(llm_cached_input_weight=0.2), 3),
    }

    assert len(held) == 6
    assert reckoned_for(LLM, 3) in held
