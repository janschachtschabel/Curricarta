"""A source read under the cap its reckoning proposes (plan M4v B3): the unfavourable sum and the room its
requests hold at once. The real stages; a model that stands in answers as dear as that case was reckoned."""

from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.usage import RequestUsage

from app.conversion.base import Block
from app.db.batch_budget import proposed_cap
from app.jobs.outcome import PermanentError
from app.llm.budget import count_tokens
from app.llm.metering import MARGIN
from app.pipeline.reckon_ahead import Ahead, reckon_ahead
from app.pipeline.reckoned import EXPECTED_ANSWER_TOKENS
from app.pipeline.run import extract_document
from app.pipeline.x1_reckoned import counting_model
from tests.batches.test_cap_runs import Answers, a_batch_job, honest, in_batch, spent, telling
from tests.llm.test_client import llm_settings
from tests.pipeline.test_estimate import flattened
from tests.pipeline.test_run import BODY, Model, a_document, block, context_of, rows, setup
from tests.pipeline.test_watch import reckoned_now
from tests.pipeline.test_x4_statements import FIELDS, units_done
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio, pytest.mark.usefixtures("in_process_shacl")]
__all__ = ["setup"]  # the fixture, shared with test_run
ONTOLOGY = make_settings().ontology_dir
AT_ONCE = 4
ANSWER_CAP = 16_000


def document_of_units(units: int) -> list[Block]:
    """A long text before so many sections."""
    sections = [
        part
        for n in range(1, units + 1)
        for part in (
            block(f"p3-b{100 + 2 * n}", f"Inhaltsfeld {n}: Thema", size=13),
            block(f"p3-b{101 + 2 * n}", BODY),
        )
    ]
    return [FIELDS[0], block("p1-b2", BODY * 600), *sections]


def as_dear_as_reckoned(connection: Any, model: Answers) -> Callable[..., Any]:
    """``model``, billing the unfavourable case: X1 and X3 half as much again as expected, X4's answers twice
    as long and its prefix read whole by the first at once - by each, where no breakpoint is sent."""
    asked: Counter[str] = Counter()
    shared: dict[str, int] = {}

    def of_cache(messages: list[ModelMessage]) -> int:
        content = messages[0].parts[-1].content  # type: ignore[union-attr]
        if isinstance(content, str) or asked["x4.unit"] <= AT_ONCE:
            return 0
        text = str(content[0])  # type: ignore[index, literal-required]
        if text not in shared:
            shared[text] = int(count_tokens(text) * MARGIN)
        return shared[text]

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        [(purpose, held)] = await rows(
            connection, "SELECT purpose, input_tokens FROM usage_reservation ORDER BY id DESC LIMIT 1"
        )
        asked[purpose] += 1
        if purpose == "x4.unit":
            answer = 2 * EXPECTED_ANSWER_TOKENS
            usage = RequestUsage(
                input_tokens=held, cache_read_tokens=of_cache(messages), output_tokens=answer
            )
        else:
            more = held // 2 // 5  # half the input again, at an output token's weight
            usage = RequestUsage(input_tokens=held, output_tokens=int(1.5 * EXPECTED_ANSWER_TOKENS) + more)
        return replace(model(messages, info), usage=usage)

    return reply


@pytest.mark.parametrize("provider", ["openai", "openai-compatible"])
@pytest.mark.parametrize("units", [1, 5, 40, 150])
async def test_a_source_as_dear_as_its_unfavourable_case_is_read_to_its_end(
    setup: Any, tmp_path: Path, database_url: str, units: int, provider: str
) -> None:
    pool, connection = setup
    llm = llm_settings(llm_provider=provider)
    document = await a_document(connection, blocks=document_of_units(units))
    ahead: Ahead = await reckon_ahead(
        pool, ONTOLOGY, llm, document.conversion_id, "school", ["DE-NW"], at_once=AT_ONCE
    )
    assert ahead.units >= units
    batch = await in_batch(connection, document, ahead.unfavourable + ahead.room, llm)
    model = Model()
    caching = provider == "openai"
    standing_in = FunctionModel(
        as_dear_as_reckoned(connection, flattened(model)),
        profile=OpenAIModelProfile(openai_supports_prompt_cache_breakpoints=caching),
        settings={"max_tokens": ANSWER_CAP},
    )
    context = replace(context_of(pool, tmp_path, None, database_url), model=lambda: standing_in, llm=llm)

    await extract_document(context, await a_batch_job(connection, batch, document))

    assert len(model.units) >= units
    assert await spent(connection) <= ahead.unfavourable


@pytest.mark.parametrize("provider", ["openai", "openai-compatible"])
async def test_the_reckoning_ahead_and_the_watch_after_x2_say_the_same(
    setup: Any, tmp_path: Path, database_url: str, provider: str
) -> None:
    # with no breakpoint each unit reads the document whole, at ten times the price
    pool, connection = setup
    llm = llm_settings(llm_provider=provider)
    document = await a_document(connection, blocks=document_of_units(40))
    ahead = await reckon_ahead(
        pool, ONTOLOGY, llm, document.conversion_id, "school", ["DE-NW"], at_once=AT_ONCE
    )
    batch = await in_batch(connection, document, 1_000_000, llm)
    context = replace(context_of(pool, tmp_path, Model(), database_url), llm=llm)
    async with counting_model(llm) as real:
        stopping = replace(context, settings=make_settings(database_url=database_url))
        await connection.execute("UPDATE batch SET cap_tokens = 150000 WHERE id = %s", (batch,))
        with pytest.raises(Exception, match="the rest of the run"):
            await extract_document(stopping, await a_batch_job(connection, batch, document))
        units, expected, room = await reckoned_now(connection, replace(context, model=lambda: real), document)

    assert units <= ahead.units
    paid_before = await spent(connection)
    assert expected <= ahead.expected <= 1.35 * (expected + paid_before)
    assert room <= ahead.room <= 1.1 * room


@pytest.mark.parametrize("units", [5, 60])
async def test_a_source_dearer_than_reckoned_ends_within_the_cap_proposed_next(
    setup: Any, tmp_path: Path, database_url: str, units: int
) -> None:
    # the reckoning takes the prefix for cached; this provider keeps no cache, each unit pays it whole
    pool, connection = setup
    llm = llm_settings()
    document, model = await a_document(connection, blocks=document_of_units(units)), Model()
    ahead = await reckon_ahead(
        pool, ONTOLOGY, llm, document.conversion_id, "school", ["DE-NW"], at_once=AT_ONCE
    )
    batch = await in_batch(connection, document, 1, llm)
    await connection.execute(
        "UPDATE batch_item SET expected_tokens = %s, unfavourable_tokens = %s, room_tokens = %s,"
        " whole_tokens = %s, price = 'p', reckoned_for = 'r'",
        (ahead.expected, ahead.unfavourable, ahead.room, ahead.whole),
    )
    standing_in = FunctionModel(
        telling(connection, flattened(model), honest),
        profile=OpenAIModelProfile(openai_supports_prompt_cache_breakpoints=True),
        settings={"max_tokens": ANSWER_CAP},
    )
    context = replace(context_of(pool, tmp_path, None, database_url), model=lambda: standing_in, llm=llm)

    ended = []
    for _ in range(2):
        proposed = await proposed_cap(connection, batch)
        assert proposed is not None
        await connection.execute("UPDATE batch SET cap_tokens = %s", (proposed.tokens,))
        try:
            await extract_document(context, await a_batch_job(connection, batch, document))
            ended.append("done")
            break
        except PermanentError as stopped:
            ended.append(stopped.code)
        # what was read is not reckoned a second time
        assert 0 < len(await units_done(connection, document)) < len(model.units) + 1
        assert await spent(connection) <= proposed.tokens

    assert ended == (["batch_cap", "done"] if units == 60 else ["done"])
    assert len(model.units) == len(set(model.units)) >= units
