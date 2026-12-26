"""A batch through the jobs themselves (plan M4v B3): two workers with their beat reckon its sources and, once
released, read them; a model stands in (FunctionModel) and tells what its answers cost. The account has no
limit. The cap holds: a provider that bills what was reserved at the most is never paid past it, and one that
bills more, past it by what it bills beyond the reservations under way."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo
from pydantic_ai.usage import RequestUsage

from app.core.ids import new_id
from app.jobs.handlers import beat_for, make_handlers
from app.jobs.worker import Worker
from app.llm.client import build_model, price_of
from tests.db.document_of import an_owner, converted_source
from tests.llm.test_client import llm_settings
from tests.pipeline.test_run import Model, context_of, rows, setup
from tests.pipeline.test_x4_statements import FIELDS
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio, pytest.mark.usefixtures("in_process_shacl")]
__all__ = ["setup"]  # the database with the ontology's vocabularies and a pool, shared with test_run

UNITS_AT_ONCE = 2
KINDS = ("batch.reckon", "batch.extract")


class Slow:
    """``Model``, each answer after a moment, so that others are under way; it bills by ``usage``."""

    def __init__(self, connection_url: str, usage: Callable[[int], RequestUsage]) -> None:
        self.model, self.usage, self.url = Model(), usage, connection_url
        self.under_way = self.most = 0

    async def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.under_way += 1
        self.most = max(self.most, self.under_way)
        try:
            await asyncio.sleep(0.05)
            async with await psycopg.AsyncConnection.connect(self.url, autocommit=True) as connection:
                [(held,)] = await rows(connection, "SELECT max(input_tokens) FROM usage_reservation")
            return replace(self.model(messages, info), usage=self.usage(held))
        finally:
            self.under_way -= 1


async def a_batch(connection: psycopg.AsyncConnection, sources: int) -> tuple[UUID, UUID]:
    owner, batch = await an_owner(connection), new_id()
    await connection.execute("INSERT INTO role_grant (account_id, role) VALUES (%s, 'redaktion')", (owner,))
    await connection.execute("INSERT INTO quota (account_id, token_limit) VALUES (%s, NULL)", (owner,))
    await connection.execute(
        "INSERT INTO batch (id, account_id, title, request_key, request_digest)"
        " VALUES (%s, %s, 'Physik', gen_random_uuid(), sha256(''))",
        (batch, owner),
    )
    for position in range(1, sources + 1):
        source, conversion = await converted_source(connection, owner, FIELDS)
        await connection.execute(
            "INSERT INTO batch_item (batch_id, position, source_id, conversion_id, sector, regions, state)"
            " VALUES (%s, %s, %s, %s, 'school', '{DE-NW}', 'converting')",
            (batch, position, source, conversion),
        )
    return batch, owner


class Running:
    """Two workers with their beats, until the batch is in one of ``states``."""

    def __init__(
        self,
        pool: AsyncConnectionPool,
        tmp_path: Path,
        model: Slow | None,
        url: str,
        *,
        watch: bool = True,
        provider: httpx2.MockTransport | None = None,
        at_once: int = 2,
    ) -> None:
        settings = make_settings(
            database_url=url,
            batch_jobs_at_once=at_once,
            extract_concurrency=UNITS_AT_ONCE,
            max_jobs_in_flight=5,
            extract_budget_watch=watch,
        )
        context = replace(context_of(pool, tmp_path, model, url), settings=settings)
        if provider is not None:  # the service's own model, its requests answered here
            context = replace(context, model=lambda: build_model(llm_settings(), transport=provider))
        handlers = {kind: handler for kind, handler in make_handlers(context).items() if kind in KINDS}
        beat = beat_for(context, handlers)
        assert beat is not None
        self.stop = asyncio.Event()
        self.workers = [
            Worker(pool, handlers, owner=f"w{number}", poll_s=0.05, beat=beat, beat_s=0.05)
            for number in range(2)
        ]

    async def __aenter__(self) -> None:
        self.tasks = [asyncio.create_task(worker.run(self.stop)) for worker in self.workers]

    async def __aexit__(self, *_: object) -> None:
        self.stop.set()
        await asyncio.wait_for(asyncio.gather(*self.tasks), 20)


async def until(connection: psycopg.AsyncConnection, *states: str) -> str:
    async with asyncio.timeout(60):
        while True:
            [(state,)] = await rows(connection, "SELECT state FROM batch")
            [(running,)] = await rows(
                connection,
                "SELECT count(*) FROM job WHERE status IN ('queued', 'running') AND kind <> 'source.convert'",
            )
            if state in states and not running:
                return str(state)
            await asyncio.sleep(0.05)


async def release(connection: psycopg.AsyncConnection, batch: UUID, cap: int) -> None:
    await connection.execute(
        "UPDATE batch SET state = 'running', held_code = NULL, cap_tokens = %s,"
        " released_for = %s WHERE id = %s",
        (cap, price_of(llm_settings()), batch),
    )


async def note_reservations(connection: psycopg.AsyncConnection) -> None:
    """How many requests had tokens reserved as each reserved its own, in ``reserved_at_once``: they reserve
    one after the other. The model sees fewer at once where one of them reaches it late. A booking waits
    for the reservation being made: one between its sum of what is held and its row would go uncounted here,
    though the cap was asked with it."""
    await connection.execute(
        """
        CREATE TABLE reserved_at_once (requests bigint NOT NULL);
        CREATE FUNCTION note_reserved() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO reserved_at_once SELECT count(*) FROM usage_reservation;
            RETURN NULL;
        END $$;
        CREATE TRIGGER note_reserved AFTER INSERT ON usage_reservation
            FOR EACH ROW EXECUTE FUNCTION note_reserved();
        CREATE FUNCTION book_in_turn() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM FROM quota WHERE account_id = NEW.account_id FOR UPDATE;
            RETURN NEW;
        END $$;
        CREATE TRIGGER book_in_turn BEFORE INSERT ON llm_usage
            FOR EACH ROW EXECUTE FUNCTION book_in_turn();
        """
    )


async def charged(connection: psycopg.AsyncConnection) -> int:
    [(tokens,)] = await rows(connection, "SELECT coalesce(sum(charged_tokens), 0) FROM llm_usage")
    return int(tokens)


async def test_a_provider_that_hangs_is_paid_for_one_source_alone(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    batch, _ = await a_batch(connection, 4)

    def hangs(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("no answer", request=request)

    async with Running(pool, tmp_path, None, database_url, provider=httpx2.MockTransport(hangs), at_once=1):
        await until(connection, "ready")
        await release(connection, batch, 10_000_000)
        for _ in range(600):
            await connection.execute("UPDATE job SET run_after = now() WHERE status = 'queued'")  # no wait
            [(state, held)] = await rows(connection, "SELECT state, held_code FROM batch")
            if state != "running":
                break
            await asyncio.sleep(0.05)

    assert (state, held) == ("held", "model_failing")
    states = await rows(connection, "SELECT state, code FROM batch_item ORDER BY position")
    assert states == [("prepared", None)] * 4
    # each attempt asked once, and each request was booked as it was reserved
    assert await rows(connection, "SELECT sum(unanswered_requests), count(*) FROM llm_usage") == [(3, 3)]


def honest(held: int) -> RequestUsage:
    return RequestUsage(input_tokens=held, output_tokens=1_358)


def at_its_cap(held: int) -> RequestUsage:
    return RequestUsage(input_tokens=held, output_tokens=4_000)  # all that was reserved, nothing cached


def dearer(held: int) -> RequestUsage:
    return RequestUsage(input_tokens=2 * held, output_tokens=6_000)  # no provider should: over the cap


async def test_two_workers_read_a_batch_from_its_reckoning_to_its_end(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    batch, owner = await a_batch(connection, 3)
    model = Slow(database_url, honest)

    async with Running(pool, tmp_path, model, database_url):
        assert await until(connection, "ready") == "ready"
        assert model.model.asked == []  # nothing is paid before the release
        [(expected, unfavourable)] = await rows(
            connection, "SELECT sum(expected_tokens), sum(unfavourable_tokens) FROM batch_item"
        )
        await release(connection, batch, 1_000_000)
        assert await until(connection, "done", "held") == "done"

    assert await rows(connection, "SELECT state, code FROM batch_item") == [("done", None)] * 3
    documents = await rows(connection, "SELECT owner_id FROM document")
    assert documents == [(owner,)] * 3
    assert await rows(connection, "SELECT * FROM publication") == []
    assert await charged(connection) <= unfavourable
    assert model.most > 1  # they were read side by side
    assert expected > 0


@pytest.mark.parametrize("share", [0.3, 0.6, 0.9])
@pytest.mark.parametrize("watch", [True, False])
async def test_two_documents_at_once_do_not_pass_the_cap_together(
    setup: Any, tmp_path: Path, database_url: str, share: float, watch: bool
) -> None:
    # the figures say too little by far, so both begin; every answer costs all its reservation held
    pool, connection = setup
    batch, _ = await a_batch(connection, 2)
    model = Slow(database_url, at_its_cap)
    cap = int(share * 2 * 6 * 25_000)

    async with Running(pool, tmp_path, model, database_url, watch=watch):
        await until(connection, "ready")
        await connection.execute("UPDATE batch_item SET expected_tokens = 1, room_tokens = 0")
        await release(connection, batch, cap)
        await until(connection, "done", "held")

    spent = await charged(connection)
    assert 0 < spent <= cap
    assert await rows(connection, "SELECT * FROM usage_reservation") == []


@pytest.mark.parametrize("cap", [50_000, 230_000, 260_000, 290_000, 320_000])
async def test_a_provider_that_bills_past_the_reservations_is_paid_no_request_after_the_cap(
    setup: Any, tmp_path: Path, database_url: str, cap: int
) -> None:
    pool, connection = setup
    batch, _ = await a_batch(connection, 2)
    model = Slow(database_url, dearer)
    await note_reservations(connection)

    async with Running(pool, tmp_path, model, database_url, watch=False):
        await until(connection, "ready")
        await connection.execute("UPDATE batch_item SET expected_tokens = 1, room_tokens = 0")
        await release(connection, batch, cap)
        assert await until(connection, "done", "held") == "held"

    billed = [charge for (charge,) in await rows(connection, "SELECT charged_tokens FROM llm_usage")]
    # each had its answer's 4,000 tokens at five times the weight reserved, and what it sent
    beyond = max(billed) - 20_000
    past = sum(billed) - cap
    [(at_once,)] = await rows(connection, "SELECT max(requests) FROM reserved_at_once")
    print(f"cap {cap}: {len(billed)} requests, past it {past}, beyond {beyond}, at once {at_once}")
    # those under way when the cap was reached, each beyond its reservation, and no request more
    assert past <= at_once * beyond
    assert at_once <= 2 * UNITS_AT_ONCE
