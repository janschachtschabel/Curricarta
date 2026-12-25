"""The cap of a batch (plan M4v B3): asked before each paid request, where the money is reserved. The account
has no limit in any of these tests but one: the cap holds alone."""

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.db.batch_budget import left_of_cap
from app.db.batch_state import cancel_batch
from app.jobs.queue import account_lane, enqueue
from app.llm.client import price_of
from app.llm.metering import FULL, BudgetExhausted, CapReached, PriceChanged, Spent, Weights
from app.usage.ledger import Charge, book, book_abandoned, reserve
from tests.batches.made import LLM, World

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

PRICE = price_of(LLM)  # what the batches here are released for


@pytest.fixture
async def connection(pool: AsyncConnectionPool, world: World) -> AsyncIterator[psycopg.AsyncConnection]:
    world.quota(None)
    async with await psycopg.AsyncConnection.connect(world.url, autocommit=True) as opened:
        yield opened


async def a_job(world: World, batch: UUID | None, position: int = 1, kind: str = "batch.extract") -> UUID:
    async with await psycopg.AsyncConnection.connect(world.url, autocommit=True) as connection:
        job = await enqueue(connection, kind, account_lane(world.who))
    if batch is not None:
        world.rows(
            "INSERT INTO batch_job (job_id, batch_id, position) VALUES (%s, %s, %s)", job, batch, position
        )
    return job


def charge(world: World, job: UUID, weights: Weights = FULL, price: str | None = PRICE) -> Charge:
    return Charge(world.who, job, "x4.unit", "gpt-6-luna", weights=weights, price=price)


def released(world: World, cap: int, sources: int = 1) -> UUID:
    return world.batch(*(world.entry(file=True) for _ in range(sources)), state="running", cap_tokens=cap)


async def test_a_request_past_the_cap_is_not_reserved(
    connection: psycopg.AsyncConnection, world: World
) -> None:
    job = await a_job(world, released(world, 1_000))
    first = await reserve(connection, charge(world, job), 400, 300)

    with pytest.raises(CapReached):
        await reserve(connection, charge(world, job), 200, 101)
    await reserve(connection, charge(world, job), 200, 100)

    assert await left_of_cap(connection, job, world.who, PRICE) == 0
    assert world.rows("SELECT count(*) AS held FROM usage_reservation") == [{"held": 2}]
    await book(connection, first, Spent(input_tokens=100, output_tokens=50, requests=1))
    assert await left_of_cap(connection, job, world.who, PRICE) == 550


async def test_the_cap_counts_tokens_by_their_price(
    connection: psycopg.AsyncConnection, world: World
) -> None:
    job = await a_job(world, released(world, 1_000))
    luna = charge(world, job, Weights(Decimal("0.1"), Decimal(5)))

    with pytest.raises(CapReached):
        await reserve(connection, luna, 501, 100)
    held = await reserve(connection, luna, 500, 100)
    await book(
        connection, held, Spent(input_tokens=500, cached_input_tokens=400, output_tokens=10, requests=1)
    )

    assert await left_of_cap(connection, job, world.who, PRICE) == 1_000 - 100 - 40 - 50


async def test_the_cap_holds_with_units_side_by_side(pool: AsyncConnectionPool, world: World) -> None:
    # two jobs of the batch, as two workers have them, each request on a connection of its own
    world.quota(None)
    batch = released(world, 1_000, sources=2)
    jobs = [await a_job(world, batch, position) for position in (1, 2)]

    async def ask(job: UUID) -> bool:
        async with await psycopg.AsyncConnection.connect(world.url, autocommit=True) as own:
            try:
                await reserve(own, charge(world, job), 60, 40)
            except CapReached:
                return False
            return True

    for _ in range(3):
        held = await asyncio.gather(*(ask(jobs[number % 2]) for number in range(24)))
        assert sum(held) == 10
        world.rows("DELETE FROM usage_reservation")


async def test_the_cap_holds_over_retries_and_new_jobs(
    connection: psycopg.AsyncConnection, world: World
) -> None:
    # the first attempt's worker died with a request on its way: nobody knows what it cost, so it is spent
    batch = released(world, 1_000)
    first = await a_job(world, batch)
    lost = await reserve(connection, charge(world, first), 300, 100)
    assert await book_abandoned(connection, first) == 1
    assert await book(connection, lost, Spent(input_tokens=1, requests=1)) is False  # its late answer
    await reserve(connection, charge(world, first), 300, 100)

    again = await a_job(world, batch)  # another job of the same source
    assert await left_of_cap(connection, again, world.who, PRICE) == 200
    with pytest.raises(CapReached):
        await reserve(connection, charge(world, again), 200, 1)


@pytest.mark.parametrize(
    "changed",
    [
        "UPDATE batch SET state = 'preparing', cap_tokens = NULL",
        "UPDATE batch SET state = 'ready'",
        "UPDATE batch SET account_id = (SELECT id FROM account WHERE name = 'andere')",
        "DELETE FROM batch",
    ],
)
async def test_without_a_release_of_its_own_nothing_is_reserved(
    connection: psycopg.AsyncConnection, world: World, changed: str
) -> None:
    job = await a_job(world, released(world, 1_000))
    world.rows("INSERT INTO account (id, name) VALUES (gen_random_uuid(), 'andere')")
    world.rows(changed)

    with pytest.raises(CapReached):
        await reserve(connection, charge(world, job), 1, 1)
    assert world.rows("SELECT * FROM usage_reservation") == []


async def test_a_cancelled_batch_reserves_nothing_more(
    connection: psycopg.AsyncConnection, world: World
) -> None:
    batch = released(world, 1_000)
    job = await a_job(world, batch)
    await reserve(connection, charge(world, job), 10, 10)

    assert await cancel_batch(connection, batch)

    with pytest.raises(CapReached):
        await reserve(connection, charge(world, job), 1, 1)


async def test_a_job_of_no_batch_is_reserved_as_before(
    connection: psycopg.AsyncConnection, world: World
) -> None:
    released(world, 1)
    job = await a_job(world, None, kind="extract.run")

    await reserve(connection, charge(world, job), 10**6, 10**6)

    assert await left_of_cap(connection, job, world.who, PRICE) is None


async def test_the_account_s_budget_holds_beside_a_higher_cap(
    connection: psycopg.AsyncConnection, world: World
) -> None:
    world.quota(100)
    job = await a_job(world, released(world, 1_000))

    with pytest.raises(BudgetExhausted) as refused:
        await reserve(connection, charge(world, job), 100, 1)
    assert not isinstance(refused.value, CapReached)


async def test_a_request_dearer_than_reckoned_is_the_last(
    connection: psycopg.AsyncConnection, world: World
) -> None:
    # booked is what the provider told; what it was told beyond the reservation is all a batch goes past its
    # cap by, once for each request under way
    batch = released(world, 1_000, sources=2)
    jobs = [await a_job(world, batch, position) for position in (1, 2)]
    held = [await reserve(connection, charge(world, job), 400, 100) for job in jobs]
    for one in held:
        await book(connection, one, Spent(input_tokens=700, output_tokens=100, requests=1))

    [spent] = world.rows("SELECT sum(charged_tokens) AS tokens FROM llm_usage")
    assert spent["tokens"] - 1_000 == 2 * (800 - 500)
    for job in jobs:
        with pytest.raises(CapReached):
            await reserve(connection, charge(world, job), 1, 1)


@pytest.mark.parametrize("price", ["openai|another|0.1|5", None])
async def test_a_request_at_a_price_nobody_released_is_not_reserved(
    connection: psycopg.AsyncConnection, world: World, price: str | None
) -> None:
    batch = released(world, 1_000)
    job = await a_job(world, batch)
    await reserve(connection, charge(world, job), 300, 100)

    with pytest.raises(PriceChanged):
        await reserve(connection, charge(world, job, price=price), 1, 1)
    world.rows("UPDATE batch SET state = 'held', held_code = 'price_changed'")
    with pytest.raises(PriceChanged):
        await reserve(connection, charge(world, job, price=price), 1, 1)

    # what the worker before had on its way is spent, whatever became of it
    assert await book_abandoned(connection, job) == 1
    assert await left_of_cap(connection, job, world.who, PRICE) == 600
    world.rows("UPDATE batch SET released_for = NULL")
    with pytest.raises(PriceChanged):
        await reserve(connection, charge(world, job, price=price), 1, 1)
