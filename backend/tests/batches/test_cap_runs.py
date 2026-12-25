"""The cap of a batch while its sources are read (plan M4v B3): the real stages, a model that stands in
(FunctionModel) and tells what its answers cost. The account has no limit: the cap holds alone."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.usage import RequestUsage

from app.core.ids import new_id
from app.db.documents import Document
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job
from app.llm.client import price_of
from app.llm.settings import LLMSettings
from app.pipeline.run import extract_document
from tests.llm.test_client import llm_settings
from tests.pipeline.test_estimate import flattened
from tests.pipeline.test_run import BODY, Model, a_document, a_job, block, context_of, rows, setup
from tests.pipeline.test_watch import reckoned_now
from tests.pipeline.test_x4_statements import FIELDS, units_done, with_concurrency
from tests.support import unwatched

pytestmark = [pytest.mark.pg, pytest.mark.anyio, pytest.mark.usefixtures("in_process_shacl")]
__all__ = ["setup"]  # the fixture, shared with test_run

type Answers = Callable[[list[ModelMessage], AgentInfo], ModelResponse]


async def in_batch(
    connection: psycopg.AsyncConnection, document: Document, cap: int, llm: LLMSettings | None = None
) -> UUID:
    """A batch with the document as its one source, released for the model of ``llm``."""
    batch = new_id()
    await connection.execute(
        "INSERT INTO batch (id, account_id, title, request_key, request_digest, state, cap_tokens,"
        " released_for) VALUES (%s, %s, 'Physik', gen_random_uuid(), sha256(''), 'running', %s, %s)",
        (batch, document.owner_id, cap, price_of(llm or llm_settings())),
    )
    await connection.execute(
        "INSERT INTO batch_item (batch_id, position, source_id, document_id, sector, state)"
        " VALUES (%s, 1, %s, %s, 'school', 'extracting')",
        (batch, document.source_id, document.id),
    )
    return batch


async def a_batch_job(connection: psycopg.AsyncConnection, batch: UUID, document: Document) -> Job:
    job = await a_job(connection, document.id, document.owner_id)
    await connection.execute(
        "INSERT INTO batch_job (job_id, batch_id, position) VALUES (%s, %s, 1)", (job.id, batch)
    )
    return job


async def spent(connection: psycopg.AsyncConnection) -> int:
    [(tokens,)] = await rows(connection, "SELECT coalesce(sum(charged_tokens), 0) FROM llm_usage")
    return int(tokens)


def telling(
    connection: psycopg.AsyncConnection, model: Answers, usage: Callable[[int], RequestUsage]
) -> Callable[[list[ModelMessage], AgentInfo], Any]:
    """``model``, its answers costing what ``usage`` says of the input the last reservation holds."""

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        [(held,)] = await rows(
            connection, "SELECT input_tokens FROM usage_reservation ORDER BY id DESC LIMIT 1"
        )
        return replace(model(messages, info), usage=usage(held))

    return answer


def honest(held: int) -> RequestUsage:
    return RequestUsage(input_tokens=held, output_tokens=1_358)


async def test_the_first_paid_request_asks_the_cap(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document, model = await a_document(connection), Model()
    job = await a_batch_job(connection, await in_batch(connection, document, 100), document)

    with pytest.raises(PermanentError) as ended:
        await extract_document(context_of(pool, tmp_path, model, database_url), job)

    assert (ended.value.code, model.asked, await spent(connection)) == ("batch_cap", [], 0)
    assert await rows(connection, "SELECT outcome FROM extraction_run") == [("budget_exhausted",)]


async def test_the_cap_holds_when_the_cache_drops(setup: Any, tmp_path: Path, database_url: str) -> None:
    # a model that takes a cache breakpoint: each unit but the first is expected to read the prefix, some
    # 8,000 tokens, at a tenth
    pool, connection = setup
    long = [FIELDS[0], block("p1-b2", BODY * 350), *FIELDS[1:]]
    document, model = await a_document(connection, blocks=long), Model()
    batch = await in_batch(connection, document, 50_000)

    def uncached(held: int) -> RequestUsage:
        return RequestUsage(input_tokens=held, cache_read_tokens=0, output_tokens=1_358)

    caching = FunctionModel(
        telling(connection, flattened(model), uncached),
        profile=OpenAIModelProfile(openai_supports_prompt_cache_breakpoints=True),
        settings={"max_tokens": 4_000},
    )
    context = replace(context_of(pool, tmp_path, None, database_url), model=lambda: caching)
    context = with_concurrency(context, database_url, 1)

    # X1 fits, the rest does not: the watch looks at the cap where the account has no limit
    with pytest.raises(PermanentError) as ended:
        await extract_document(context, await a_batch_job(connection, batch, document))
    assert (ended.value.code, model.asked) == ("batch_cap", ["profile", "outline"])

    units, expected, room = await reckoned_now(connection, context, document, at_once=1)
    cap = await spent(connection) + expected + room
    await connection.execute("UPDATE batch SET cap_tokens = %s", (cap,))
    with pytest.raises(PermanentError) as ended:
        await extract_document(context, await a_batch_job(connection, batch, document))

    assert ended.value.code == "batch_cap"
    done = [key for key, _, _ in await units_done(connection, document)]
    assert 0 < len(done) < units  # what is done stays
    assert cap - 40_000 < await spent(connection) <= cap

    # raised, the same document goes on: X1 and X3 are asked no second time, nor a unit that is done
    await connection.execute("UPDATE batch SET cap_tokens = %s", (cap + 100_000,))
    await extract_document(context, await a_batch_job(connection, batch, document))
    assert model.asked == ["profile", "outline", "frame"]
    assert sorted(model.units) == sorted(set(model.units))
    assert len(await units_done(connection, document)) == units


async def test_the_cap_holds_with_the_watch_switched_off(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document, model = await a_document(connection, blocks=FIELDS), Model()
    batch = await in_batch(connection, document, 60_000)

    def whole(held: int) -> RequestUsage:
        return RequestUsage(input_tokens=held, output_tokens=4_000)  # every answer at its cap

    context = context_of(pool, tmp_path, telling(connection, model, whole), database_url)
    with pytest.raises(PermanentError) as ended:
        await extract_document(
            unwatched(context, database_url), await a_batch_job(connection, batch, document)
        )

    assert ended.value.code == "batch_cap"
    assert model.asked  # it began, and was stopped by a reservation
    assert await spent(connection) <= 60_000
    assert await rows(connection, "SELECT * FROM usage_reservation") == []


async def test_the_smaller_of_the_account_s_budget_and_the_cap_ends_the_run(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection, blocks=FIELDS, token_limit=30_000)
    batch = await in_batch(connection, document, 40_000)
    context = context_of(pool, tmp_path, Model(), database_url)

    with pytest.raises(PermanentError) as ended:
        await extract_document(context, await a_batch_job(connection, batch, document))
    assert ended.value.code == "run_over_budget"

    await connection.execute("UPDATE quota SET token_limit = 45000")
    with pytest.raises(PermanentError) as ended:
        await extract_document(context, await a_batch_job(connection, batch, document))
    assert ended.value.code == "batch_cap"


@pytest.mark.parametrize(
    "changed",
    [{"openai_model": "gpt-6-sol"}, {"llm_output_weight": 9}, {"llm_provider": "openai-compatible"}],
)
@pytest.mark.parametrize("watch", [True, False])
async def test_a_source_under_way_is_not_read_on_by_another_model(
    setup: Any, tmp_path: Path, database_url: str, changed: dict[str, Any], watch: bool
) -> None:
    # its worker is gone in the midst of the second unit; the next one was started with another model
    pool, connection = setup
    document, model = await a_document(connection, blocks=FIELDS), Model()
    batch = await in_batch(connection, document, 1_000_000)
    job = await a_batch_job(connection, batch, document)

    def dies(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(model.units) == 1:
            raise ConnectionResetError
        return model(messages, info)

    old = context_of(pool, tmp_path, telling(connection, dies, honest), database_url)
    with pytest.raises(ConnectionResetError):
        await extract_document(with_concurrency(old, database_url, 1), job)
    done = await units_done(connection, document)
    paid = await spent(connection)
    assert (len(done), model.asked) == (1, ["profile", "outline", "frame"])

    new = replace(context_of(pool, tmp_path, model, database_url), llm=llm_settings(**changed))
    if not watch:
        new = unwatched(new, database_url)
    with pytest.raises(PermanentError) as ended:
        await extract_document(new, job)

    assert ended.value.code == "price_changed"
    assert (await units_done(connection, document), await spent(connection)) == (done, paid)
    assert (len(model.units), model.asked) == (1, ["profile", "outline", "frame"])

    # released for that price, it goes on where it was
    await connection.execute("UPDATE batch SET released_for = %s", (price_of(llm_settings(**changed)),))
    await extract_document(new, await a_batch_job(connection, batch, document))
    assert (len(set(model.units)), model.asked) == (len(model.units), ["profile", "outline", "frame"])
