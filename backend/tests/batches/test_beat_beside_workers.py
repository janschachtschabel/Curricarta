"""The beat beside the worker's other work (app/jobs/worker.py; plan M4v B2): real workers, whose handlers
are the test's. A batch leaves a worker to others, and a beat that waits holds up neither leases nor jobs."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from uuid import UUID

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.settings import Settings
from app.jobs.queue import Job, enqueue
from app.jobs.worker import Worker
from tests.batches.made import LLM, World
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


@pytest.fixture
def settings(database_url: str) -> Settings:
    """As shipped: room for one job of all batches."""
    return make_settings(database_url=database_url)


async def until(check: Callable[[], bool], at_most_s: float = 10.0) -> None:
    async with asyncio.timeout(at_most_s):
        while not check():
            await asyncio.sleep(0.02)


class Running:
    """Workers that take turns at the queue until the test is over; ``beat`` runs in each."""

    def __init__(
        self, pool: AsyncConnectionPool, count: int, on_job: Callable[[Job], Awaitable[None]]
    ) -> None:
        self.pool, self.count, self.on_job = pool, count, on_job
        self.stop = asyncio.Event()

    async def handle(self, job: Job) -> dict[str, int]:
        await self.on_job(job)
        return {}

    async def __aenter__(self) -> "Running":
        settings = make_settings()
        kinds = ("source.fetch_listed", "extract.run")
        self.tasks = [
            asyncio.create_task(
                Worker(
                    self.pool,
                    dict.fromkeys(kinds, self.handle),
                    owner=f"w{number}",
                    poll_s=0.05,
                    grace_s=0.1,
                    beat=lambda: beat(self.pool, settings, LLM),
                    beat_s=0.05,
                ).run(self.stop)
            )
            for number in range(self.count)
        ]
        return self

    async def __aexit__(self, *_: object) -> None:
        self.stop.set()
        await asyncio.wait_for(asyncio.gather(*self.tasks), 20)


async def by_hand(pool: AsyncConnectionPool, lane: str = "account-b") -> UUID:
    async with pool.connection() as connection:
        return await enqueue(connection, "extract.run", lane, {})


@pytest.mark.parametrize("batches", [1, 2])
async def test_a_batch_leaves_a_worker_to_others(
    pool: AsyncConnectionPool, world: World, batches: int
) -> None:
    made = [world.batch(*(world.entry() for _ in range(4))) for _ in range(batches)]
    go, ran = asyncio.Event(), []

    async def on_job(job: Job) -> None:
        ran.append(job.kind)
        if job.kind == "source.fetch_listed":
            await go.wait()  # the batch's job takes its worker for long

    async with Running(pool, 2, on_job):
        await until(lambda: "source.fetch_listed" in ran)
        await by_hand(pool)
        await until(lambda: "extract.run" in ran)
        await asyncio.sleep(0.3)  # some beats more: none starts another beside
        assert ran.count("source.fetch_listed") == 1
        go.set()
    assert all(world.state(batch) == "preparing" for batch in made)


async def test_with_one_worker_a_batch_and_another_account_take_turns(
    pool: AsyncConnectionPool, world: World
) -> None:
    world.batch(*(world.entry() for _ in range(6)))
    ran: list[str] = []

    async def on_job(job: Job) -> None:
        ran.append(job.kind)
        await asyncio.sleep(0.15)  # time for a beat to put the batch's next job in the queue

    for _ in range(4):
        await by_hand(pool)
    async with Running(pool, 1, on_job):
        await until(lambda: ran.count("extract.run") == 4 and ran.count("source.fetch_listed") >= 3)

    # neither had to wait for more than two of the other's
    others = "".join("b" if kind == "extract.run" else "s" for kind in ran)
    assert "sss" not in others[: others.rindex("b")] and "bbbb" not in others


async def test_a_beat_that_waits_does_not_delay_expired_leases(pool: AsyncConnectionPool) -> None:
    stuck = asyncio.Event()

    async def waits() -> None:
        stuck.set()
        await asyncio.sleep(60)

    async with pool.connection() as connection:
        job_id = await enqueue(connection, "test.other", "account-a", {})
        await connection.execute(
            "UPDATE job SET status = 'running', attempts = 1, lease_owner = 'dead',"
            " lease_token = gen_random_uuid(), lease_expires_at = now() + interval '0.4 seconds'"
            " WHERE id = %s",
            (job_id,),
        )
    ran = asyncio.Event()

    async def handle(_: Job) -> dict[str, int]:
        ran.set()
        return {}

    stop = asyncio.Event()
    worker = Worker(pool, {"test.work": handle}, owner="w", lease_s=0.6, poll_s=0.05, beat=waits)
    running = asyncio.create_task(worker.run(stop))
    await asyncio.wait_for(stuck.wait(), 5)
    async with pool.connection() as connection:
        await enqueue(connection, "test.work", "account-a", {})
    await asyncio.wait_for(ran.wait(), 5)  # its jobs go on as well

    async def handed_back() -> bool:
        async with pool.connection() as connection:
            cursor = await connection.execute("SELECT status FROM job WHERE id = %s", (job_id,))
            return await cursor.fetchone() == ("queued",)

    async with asyncio.timeout(5):
        while not await handed_back():
            await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(running, 5)  # a beat under way is no reason to stay
    assert not worker.broken


async def test_a_beat_the_database_ended_comes_again(
    pool: AsyncConnectionPool, caplog: pytest.LogCaptureFixture
) -> None:
    beats = 0

    async def fails_once() -> None:
        nonlocal beats
        beats += 1
        if beats == 1:
            raise psycopg.OperationalError("the connection is lost")

    stop = asyncio.Event()
    worker = Worker(pool, {}, owner="w", poll_s=0.05, beat=fails_once, beat_s=0.05)
    running = asyncio.create_task(worker.run(stop))
    await until(lambda: beats >= 3)
    stop.set()
    await running

    assert not worker.broken
    assert "the beat did not get through" in caplog.text


async def test_a_beat_that_breaks_stops_the_worker_with_an_error(
    pool: AsyncConnectionPool, caplog: pytest.LogCaptureFixture
) -> None:
    async def breaks() -> None:
        raise RuntimeError("unforeseen")

    worker = Worker(pool, {}, owner="w", poll_s=0.05, beat=breaks)
    with caplog.at_level(logging.ERROR), suppress(asyncio.CancelledError):
        await asyncio.wait_for(worker.run(asyncio.Event()), 5)

    assert worker.broken
    assert "the beat broke; the worker stops" in caplog.text
