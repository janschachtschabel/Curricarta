"""Hosts that ask to wait, and the batch that waits for them (app/db/batch_hosts.py; plan M4v B2): one that
serves a few files at a time loses no source, however long it takes; one that serves nobody ends its
sources."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.settings import Settings
from app.db.batches import retry_batch
from tests.batches.made import HOST, World
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


def with_slots(world: World, slots: int) -> Settings:
    return make_settings(
        database_url=world.url,
        batch_jobs_at_once=slots,
        url_imports_per_minute=10_000,
        conversions_per_minute=10_000,
    )


async def window(pool: AsyncConnectionPool, settings: Settings, world: World, serves: int) -> int:
    """Ten minutes of a host that answers ``serves`` requests, then asks to wait; how many it was asked for.
    Conversions end as they are begun."""
    asked = 0
    while True:
        await beat(pool, settings)
        jobs = world.jobs()
        if not jobs:
            break
        for job in jobs:
            if job["kind"] == "source.convert":
                world.converted(UUID(job["payload"]["conversion_id"]))
                continue
            asked += 1
            if asked <= serves:
                world.file(UUID(job["payload"]["source_id"]))
                world.end(job["id"])
            else:
                world.end(job["id"], "failed", code="host_resting", host=HOST)
    pass_time(world)
    return asked


def pass_time(world: World) -> None:
    for column, table in [("finished_at", "job"), ("wait_until", "batch_item"), ("changed_at", "batch_item")]:
        world.rows(f"UPDATE {table} SET {column} = {column} - interval '11 minutes'")  # noqa: S608


@pytest.mark.parametrize("slots", [1, 50])
async def test_a_host_that_serves_two_a_window_loses_none_of_twenty(
    pool: AsyncConnectionPool, world: World, slots: int
) -> None:
    settings = with_slots(world, slots)
    batch = world.batch(*(world.entry() for _ in range(20)))

    for _ in range(11):
        await window(pool, settings, world, serves=2)
        assert "failed" not in {state for state, _ in world.states(batch)}

    assert world.states(batch) == [("converting", None)] * 20


@pytest.mark.parametrize("slots", [1, 50])
async def test_a_file_served_now_and_then_counts_the_rests_anew(
    pool: AsyncConnectionPool, world: World, slots: int
) -> None:
    settings = with_slots(world, slots)
    batch = world.batch(*(world.entry() for _ in range(4)))

    for _ in range(4):
        for serves in (0, 0, 0, 1):
            await window(pool, settings, world, serves=serves)

    assert world.states(batch) == [("converting", None)] * 4


async def test_an_address_refused_is_an_answer_too(pool: AsyncConnectionPool, world: World) -> None:
    # somebody else's fetches use up each window, of addresses that are gone: the host answers all the same
    settings = with_slots(world, 1)
    batch = world.batch(world.entry())
    for _ in range(7):
        world.fetched(world.entry(), code="download_refused")
        await window(pool, settings, world, serves=0)

    assert (world.states(batch), world.item(batch)["rests"]) == ([("waiting", "host_resting")], 0)


async def test_a_host_given_up_that_answers_again_is_asked_again(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry(), world.entry(), world.entry())
    world.set_item(batch, 1, state="failed", code="host_resting", rests=5)
    pass_time(world)
    world.set_item(batch, 3, wait_until="infinity")

    await beat(pool, settings)
    assert world.states(batch)[1] == ("failed", "host_resting")  # with the first: not asked

    world.fetched(world.entry())
    world.set_item(batch, 3, wait_until=None)
    await beat(pool, settings)
    assert world.states(batch)[2] == ("fetching", None)


async def test_the_source_refused_before_is_the_one_asked_again(
    pool: AsyncConnectionPool, world: World
) -> None:
    # were it another each time, a host that serves nobody would be given up only after all of them
    batch = world.batch(world.entry(), world.entry(), world.entry())
    world.set_item(batch, 2, rests=1)

    await beat(pool, with_slots(world, 1))

    assert [state for state, _ in world.states(batch)] == ["waiting", "fetching", "waiting"]


@pytest.mark.parametrize("slots", [1, 50])
async def test_a_host_that_serves_nobody_ends_its_sources_and_no_other_s(
    pool: AsyncConnectionPool, world: World, slots: int
) -> None:
    settings = with_slots(world, slots)
    elsewhere = world.entry(host="anderswo.example")
    batch = world.batch(*(world.entry() for _ in range(30)), elsewhere)
    world.set_item(batch, 31, wait_until="infinity")

    asked = [await window(pool, settings, world, serves=0) for _ in range(5)]
    await window(pool, settings, world, serves=0)

    # not five windows for each of thirty: the host was given up with the first that met it five times
    assert world.states(batch) == [("failed", "host_resting")] * 30 + [("waiting", None)]
    assert asked == [1 if slots == 1 else 30] * 5

    # a retry asks again
    world.set_item(batch, 31, state="done")
    world.rows("UPDATE batch SET state = 'done'")
    async with pool.connection() as connection:
        assert await retry_batch(connection, batch)
    assert await window(pool, settings, world, serves=30) == 30


async def test_a_file_put_there_meanwhile_does_not_wait_for_the_host(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    source = world.entry()
    batch = world.batch(source, world.entry(file=True))
    world.set_item(batch, 1, code="host_resting", wait_until=datetime.now(UTC) + timedelta(hours=20))
    await beat(pool, settings)
    world.converted(world.item(batch, 2)["conversion_id"])
    world.set_item(batch, 2, state="prepared", job_id=None, expected_tokens=1)
    one = make_settings(database_url=world.url)
    world.batch(world.entry(host="anderswo.example"), created_at=datetime(2026, 1, 1, tzinfo=UTC))
    world.file(source)

    await beat(pool, one)  # another batch has the only place
    # its conversion is still to come: the batch is not ready without it
    assert (world.state(batch), world.states(batch)[0][0]) == ("preparing", "waiting")

    await beat(pool, settings)
    assert world.states(batch)[0] == ("converting", None)
    assert world.item(batch)["wait_until"] is None
