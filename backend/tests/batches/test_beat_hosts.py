"""Hosts that ask to wait, and the batch that waits for them (app/db/batch_hosts.py; plan M4v B2): one that
serves a few files at a time loses no source, however long it takes; one that serves nobody ends its
sources."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.settings import Settings
from app.db.batch_state import retry_batch
from tests.batches.made import HOST, LLM, World
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


def with_slots(world: World, slots: int) -> Settings:
    return make_settings(
        database_url=world.url,
        batch_jobs_at_once=slots,
        url_imports_per_minute=10_000,
        conversions_per_minute=10_000,
    )


async def window(
    pool: AsyncConnectionPool, settings: Settings, world: World, serves: int, minutes: int = 11
) -> int:
    """Some minutes of a host that answers ``serves`` requests, then asks to wait; how many it was asked for.
    Conversions and reckonings end as they are begun."""
    asked = 0
    while True:
        await beat(pool, settings, LLM)
        jobs = world.jobs()
        if not jobs:
            break
        for job in jobs:
            if job["kind"] == "source.convert":
                world.converted(UUID(job["payload"]["conversion_id"]))
                continue
            if job["kind"] == "batch.reckon":
                world.reckoned(UUID(job["payload"]["batch_id"]), job["payload"]["position"])
                world.end(job["id"])
                continue
            asked += 1
            if asked <= serves:
                world.file(UUID(job["payload"]["source_id"]))
                world.end(job["id"])
            else:
                world.end(job["id"], "failed", code="host_resting", host=HOST)
    pass_time(world, minutes)
    return asked


def pass_time(world: World, minutes: int = 11) -> None:
    for column, table in [("finished_at", "job"), ("wait_until", "batch_item"), ("changed_at", "batch_item")]:
        world.rows(f"UPDATE {table} SET {column} = {column} - %s", timedelta(minutes=minutes))  # noqa: S608


@pytest.mark.parametrize("slots", [1, 50])
async def test_a_host_that_serves_two_a_window_loses_none_of_twenty(
    pool: AsyncConnectionPool, world: World, slots: int
) -> None:
    settings = with_slots(world, slots)
    batch = world.batch(*(world.entry() for _ in range(20)))

    for _ in range(11):
        await window(pool, settings, world, serves=2)
        assert "failed" not in {state for state, _ in world.states(batch)}

    assert world.states(batch) == [("prepared", None)] * 20


@pytest.mark.parametrize("slots", [1, 50])
async def test_a_file_served_now_and_then_counts_the_rests_anew(
    pool: AsyncConnectionPool, world: World, slots: int
) -> None:
    settings = with_slots(world, slots)
    batch = world.batch(*(world.entry() for _ in range(4)))

    for _ in range(4):
        for serves, minutes in ((0, 11), (0, 21), (0, 41), (1, 11)):  # each rest twice the one before
            await window(pool, settings, world, serves=serves, minutes=minutes)

    assert world.states(batch) == [("prepared", None)] * 4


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
    first = world.entry()
    batch = world.batch(first, world.entry(), world.entry())
    world.fetched(first, code="host_resting", host=HOST)
    world.set_item(batch, 1, state="failed", code="host_resting", rests=5)
    pass_time(world)
    world.set_item(batch, 3, wait_until="infinity")

    await beat(pool, settings, LLM)
    assert world.states(batch)[1] == ("failed", "host_given_up")  # with the first: not asked

    world.fetched(world.entry())
    world.set_item(batch, 3, wait_until=None)
    await beat(pool, settings, LLM)
    assert world.states(batch)[2] == ("fetching", None)


async def test_the_source_refused_before_is_the_one_asked_again(
    pool: AsyncConnectionPool, world: World
) -> None:
    # were it another each time, a host that serves nobody would be given up only after all of them
    batch = world.batch(world.entry(), world.entry(), world.entry())
    world.set_item(batch, 2, rests=1)

    await beat(pool, with_slots(world, 1), LLM)

    assert [state for state, _ in world.states(batch)] == ["waiting", "fetching", "waiting"]


@pytest.mark.parametrize("slots", [1, 50])
async def test_a_host_that_serves_nobody_ends_its_sources_and_no_other_s(
    pool: AsyncConnectionPool, world: World, slots: int
) -> None:
    settings = with_slots(world, slots)
    elsewhere = world.entry(host="anderswo.example")
    batch = world.batch(*(world.entry() for _ in range(30)), elsewhere)
    world.set_item(batch, 31, wait_until="infinity")

    rests = [11, 21, 41, 81, 11]
    asked = [await window(pool, settings, world, serves=0, minutes=minutes) for minutes in rests]
    await window(pool, settings, world, serves=0)

    # not five windows for each of thirty: the host was given up with the first that met it five times
    met = 1 if slots == 1 else 30
    ends = [("failed", "host_resting")] * met + [("failed", "host_given_up")] * (30 - met)
    assert world.states(batch) == [*ends, ("waiting", None)]
    assert asked == [met] * 5

    # a retry asks again
    world.set_item(batch, 31, state="done")
    world.rows("UPDATE batch SET state = 'done'")
    async with pool.connection() as connection:
        assert await retry_batch(connection, batch)
    assert await window(pool, settings, world, serves=30) == 30


@pytest.mark.parametrize("slots", [1, 50])
async def test_a_host_away_for_an_hour_and_more_loses_no_source(
    pool: AsyncConnectionPool, world: World, slots: int
) -> None:
    # it names no time: each rest is twice as long as the one before, and nobody else asks in between
    settings = with_slots(world, slots)
    batch = world.batch(*(world.entry() for _ in range(20)))

    asked = [await window(pool, settings, world, serves=0, minutes=10) for _ in range(12)]
    met = 1 if slots == 1 else 20
    assert asked == [met, met, 0, met, 0, 0, 0, met, 0, 0, 0, 0]

    for _ in range(4):
        await window(pool, settings, world, serves=20)
    assert world.states(batch) == [("prepared", None)] * 20


async def test_a_host_is_not_given_up_for_the_one_its_address_led_to(
    pool: AsyncConnectionPool, world: World
) -> None:
    # the first address leads to a file server at rest; the host it stands on has refused nobody
    settings = with_slots(world, 1)
    led_on = world.entry()
    batch = world.batch(led_on, world.entry(), world.entry(host="cdn.example"))
    world.fetched(led_on, code="host_resting", host="cdn.example")
    world.set_item(batch, 1, state="failed", code="host_resting", rests=5)

    await beat(pool, settings, LLM)

    assert world.states(batch)[1:] == [("fetching", None), ("waiting", None)]
    world.end(world.jobs()[0]["id"], "failed", code="download_refused")
    await beat(pool, settings, LLM)
    assert world.states(batch)[2] == ("failed", "host_given_up")  # the one that did refuse


async def test_a_file_put_there_meanwhile_does_not_wait_for_the_host(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    source = world.entry()
    batch = world.batch(source, world.entry(file=True))
    world.set_item(batch, 1, code="host_resting", wait_until=datetime.now(UTC) + timedelta(hours=20))
    await beat(pool, settings, LLM)
    world.converted(world.item(batch, 2)["conversion_id"])
    world.set_item(batch, 2, state="prepared", job_id=None, expected_tokens=1)
    one = make_settings(database_url=world.url)
    world.batch(world.entry(host="anderswo.example"), created_at=datetime(2026, 1, 1, tzinfo=UTC))
    world.file(source)

    await beat(pool, one, LLM)  # another batch has the only place
    # its conversion is still to come: the batch is not ready without it
    assert (world.state(batch), world.states(batch)[0][0]) == ("preparing", "waiting")

    await beat(pool, settings, LLM)
    assert world.states(batch)[0] == ("converting", None)
    assert world.item(batch)["wait_until"] is None
