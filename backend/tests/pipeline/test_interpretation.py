"""The interpretation's chain (plan M3b C1): locked until it is switched on, each step's job made by the
step before it - run, embed, link, and one last embed - in the transaction that holds that step's lease,
so a step tried again makes no second one, whether the next still waits or has ended."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.db.migrate import migrate
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, LeaseLost, claim, complete, enqueue, release, request_cancel
from app.jobs.worker import Worker
from app.pipeline.interpretation import (
    EMBED_KIND,
    LINK_KIND,
    RUN_KIND,
    OpenStep,
    enqueue_next,
    interpretation_key,
    interpretation_keys,
    next_made,
    open_interpretation,
    report_step,
    unlocked,
)
from app.usage.admission import MODEL_JOB_KINDS
from tests.support import make_settings, waiting_on_a_lock

KINDS = (RUN_KIND, EMBED_KIND, LINK_KIND)
PLAIN = make_settings(interpretation_enabled=True)
EMBEDDING = make_settings(interpretation_enabled=True, embedding_models="m2v")
DOCUMENT = UUID("01900000-0000-7000-8000-000000000001")
database = [pytest.mark.pg, pytest.mark.anyio]


@pytest.fixture
async def connect(database_url: str) -> AsyncIterator[Any]:
    migrate(database_url)
    async with AsyncExitStack() as opened:

        async def make() -> psycopg.AsyncConnection:
            return await opened.enter_async_context(
                await psycopg.AsyncConnection.connect(database_url, autocommit=True)
            )

        yield make


async def started(db: psycopg.AsyncConnection, document: UUID = DOCUMENT) -> Job:
    """The chain's first step of ``document``, running."""
    key = interpretation_key(document, RUN_KIND)
    await enqueue(db, RUN_KIND, "account-a", {"document_id": str(document)}, unique_key=key)
    return await running(db, RUN_KIND)


async def running(db: psycopg.AsyncConnection, kind: str) -> Job:
    job = await claim(db, "worker-1", (kind,), 60)
    assert job is not None
    return job


async def after(db: psycopg.AsyncConnection, job: Job, settings: Any = EMBEDDING) -> UUID | None:
    return await enqueue_next(db, settings, job, DOCUMENT, job.kind)


async def kinds_made(db: psycopg.AsyncConnection) -> list[str]:
    cursor = await db.execute("SELECT kind FROM job ORDER BY created_at, id")
    return [kind for (kind,) in await cursor.fetchall()]


def test_the_interpretation_is_off_unless_set() -> None:
    settings = make_settings()

    assert (settings.interpretation_enabled, settings.embedding_model_list) == (False, ())
    with pytest.raises(PermanentError) as refused:
        unlocked(settings)
    assert refused.value.code == "interpretation_locked"
    unlocked(PLAIN)


def test_a_step_s_key_is_its_own_and_none_of_the_extraction_s() -> None:
    # editing stays possible beside the interpretation: an editor asks for the extraction's key alone
    assert [interpretation_key(DOCUMENT, kind) for kind in KINDS] == [
        f"interpret.run:{DOCUMENT}",
        f"embed.run:{DOCUMENT}",
        f"interpret.link:{DOCUMENT}",
    ]


def test_the_steps_that_ask_the_model_are_model_jobs() -> None:
    assert {kind for kind in KINDS if kind in MODEL_JOB_KINDS} == {RUN_KIND, LINK_KIND}


@pytest.mark.pg
@pytest.mark.anyio
@pytest.mark.parametrize("kind", KINDS)
async def test_a_job_waiting_when_the_switch_goes_off_ends_locked(database_url: str, kind: str) -> None:
    # the look each step's handler begins with, run by a worker whose service is switched off
    migrate(database_url)

    async def step(job: Job) -> None:
        unlocked(make_settings())

    async with AsyncConnectionPool(database_url, min_size=1, max_size=4, open=False) as pool:
        async with pool.connection() as connection:
            job_id = await enqueue(
                connection, kind, "account-a", unique_key=interpretation_key(DOCUMENT, kind)
            )

        assert await Worker(pool, {kind: step}, owner="w1").run_once() is True

        async with pool.connection() as connection:
            cursor = await connection.execute(
                "SELECT status, attempts, error->>'code' FROM job WHERE id = %s", (job_id,)
            )
            assert await cursor.fetchone() == ("failed", 1, "interpretation_locked")
            assert await open_interpretation(connection, DOCUMENT) is None


class TestChain:
    pytestmark = database

    async def test_the_chain_embeds_before_the_choice_and_once_after_it(self, connect: Any) -> None:
        db = await connect()
        job = await started(db)
        for kind in (EMBED_KIND, LINK_KIND, EMBED_KIND):
            following = await after(db, job)
            await complete(db, job, None)
            job = await running(db, kind)
            assert (job.id, job.lane) == (following, "account-a")
            assert job.payload["document_id"] == str(DOCUMENT)

        assert await after(db, job) is None  # the last embed: nothing follows
        assert await kinds_made(db) == [RUN_KIND, EMBED_KIND, LINK_KIND, EMBED_KIND]
        cursor = await db.execute(
            "SELECT payload->'then_link' FROM job WHERE kind = %s ORDER BY created_at, id", (EMBED_KIND,)
        )
        assert await cursor.fetchall() == [(True,), (False,)]

    async def test_the_chain_leaves_out_embedding_without_models(self, connect: Any) -> None:
        db = await connect()
        job = await started(db)

        await after(db, job, PLAIN)
        await complete(db, job, None)
        link = await running(db, LINK_KIND)

        assert await after(db, link, PLAIN) is None
        assert await kinds_made(db) == [RUN_KIND, LINK_KIND]

    async def test_a_step_retried_after_it_enqueued_the_next_makes_no_second(self, connect: Any) -> None:
        db = await connect()
        first = await started(db)
        made = await after(db, first)
        await release(db, first)
        again = await running(db, RUN_KIND)

        assert again.id == first.id
        assert await after(db, again) == made
        assert await kinds_made(db) == [RUN_KIND, EMBED_KIND]

    async def test_a_step_retried_once_the_next_has_ended_makes_no_second(self, connect: Any) -> None:
        # the next one's key is free by then: what it made is known by its own job
        db = await connect()
        first = await started(db)
        made = await after(db, first)
        await complete(db, await running(db, EMBED_KIND), None)
        await release(db, first)

        assert await after(db, await running(db, RUN_KIND)) == made
        assert await kinds_made(db) == [RUN_KIND, EMBED_KIND]

    async def test_a_later_run_makes_its_own_next_step(self, connect: Any) -> None:
        db = await connect()
        for _ in range(2):
            job = await started(db)
            await after(db, job)
            await complete(db, job, None)
            await complete(db, await running(db, EMBED_KIND), None)

        assert await kinds_made(db) == [RUN_KIND, EMBED_KIND] * 2

    async def test_a_step_asked_for_whose_key_is_taken_is_the_open_one(self, connect: Any) -> None:
        db = await connect()
        job = await started(db)
        key = interpretation_key(DOCUMENT, EMBED_KIND)
        waiting = await enqueue(db, EMBED_KIND, "account-a", unique_key=key)

        assert await after(db, job) == waiting

    async def test_two_workers_at_once_make_one_next_step(self, connect: Any) -> None:
        # the second waits for the job's row before it looks: the key alone would let it make another,
        # as the first one's next step has ended by the time it is seen
        db, first, second = [await connect() for _ in range(3)]
        job = await started(db)
        async with first.transaction():
            made = await after(first, job)
            other = asyncio.create_task(after(second, job))
            await waiting_on_a_lock(db, second.info.backend_pid)
            await first.execute("UPDATE job SET status = 'done', finished_at = now() WHERE id = %s", (made,))

        assert await asyncio.wait_for(other, 10) == made
        assert await kinds_made(db) == [RUN_KIND, EMBED_KIND]

    @pytest.mark.parametrize("step", KINDS)
    async def test_a_step_cancelled_while_it_ran_makes_no_next(self, connect: Any, step: str) -> None:
        # its handler came to its end before the beat that would have told it
        db = await connect()
        job = await started(db)
        while job.kind != step:
            await after(db, job)
            await complete(db, job, None)
            job = await running(db, EMBED_KIND if job.kind == RUN_KIND else LINK_KIND)
        before = await kinds_made(db)
        assert await request_cancel(db, job.id, "account-a")

        assert await after(db, job) is None
        assert await kinds_made(db) == before

    async def test_a_step_tried_again_sees_what_it_made_ended_or_not(self, connect: Any) -> None:
        # a handler asks before it works: what it wrote now, no step would follow
        db = await connect()
        job = await started(db)
        for kind in (EMBED_KIND, LINK_KIND, EMBED_KIND):
            assert await next_made(db, job) is None
            made = await after(db, job)
            assert await next_made(db, job) == made
            following = await running(db, kind)
            await complete(db, following, None)
            await release(db, job)
            again = await running(db, job.kind)
            assert await next_made(db, again) == made
            await complete(db, again, None)
            await db.execute("UPDATE job SET status = 'queued', finished_at = NULL WHERE id = %s", (made,))
            job = await running(db, kind)
        assert await next_made(db, job) is None  # the last embed makes none

    async def test_an_attempt_that_lost_its_lease_makes_no_next_step(self, connect: Any) -> None:
        db = await connect()
        lost = await started(db)
        await release(db, lost)
        await running(db, RUN_KIND)

        with pytest.raises(LeaseLost):
            await after(db, lost)
        assert await kinds_made(db) == [RUN_KIND]

    async def test_the_last_embed_is_made_beside_the_first_not_ended_yet(self, connect: Any) -> None:
        # the first embed made the link and has not ended - its lease lost, it waits for another attempt:
        # it may have read what is due before the link proposed its concepts
        db = await connect()
        run = await started(db)
        await after(db, run)
        embed = await running(db, EMBED_KIND)
        await after(db, embed)

        last = await after(db, await running(db, LINK_KIND))

        assert last is not None and last != embed.id
        assert await kinds_made(db) == [RUN_KIND, EMBED_KIND, LINK_KIND, EMBED_KIND]

    async def test_the_chain_s_open_step_is_the_one_furthest_on(self, connect: Any) -> None:
        db = await connect()
        assert await open_interpretation(db, DOCUMENT) is None
        job = await started(db)
        assert await open_interpretation(db, DOCUMENT) == OpenStep(RUN_KIND, job.id)

        for kind in (EMBED_KIND, LINK_KIND, EMBED_KIND):
            following = await after(db, job)
            assert following is not None
            # beside the step that made it, and once that has ended: the chain is never seen without one
            assert await open_interpretation(db, DOCUMENT) == OpenStep(kind, following)
            await complete(db, job, None)
            assert await open_interpretation(db, DOCUMENT) == OpenStep(kind, following)
            job = await running(db, kind)

        assert await open_interpretation(db, uuid4()) is None  # another document's is none of this one's
        await complete(db, job, None)
        assert await open_interpretation(db, DOCUMENT) is None

    async def test_every_step_s_key_is_among_the_chain_s(self, connect: Any) -> None:
        db = await connect()
        job = await started(db)
        for kind in (EMBED_KIND, LINK_KIND, EMBED_KIND):
            await after(db, job)
            await complete(db, job, None)
            job = await running(db, kind)

        cursor = await db.execute("SELECT unique_key FROM job")
        assert {key for (key,) in await cursor.fetchall()} == set(interpretation_keys(DOCUMENT))

    @pytest.mark.parametrize(
        ("kind", "code"),
        [
            (RUN_KIND, "interpret_decompose"),
            (EMBED_KIND, "interpret_embed"),
            (LINK_KIND, "interpret_link"),
        ],
    )
    async def test_a_step_reports_how_far_it_has_come(self, connect: Any, kind: str, code: str) -> None:
        db = await connect()
        await enqueue(db, kind, "account-a")
        job = await running(db, kind)

        await report_step(db, job, done=2, total=5)

        cursor = await db.execute("SELECT progress FROM job WHERE id = %s", (job.id,))
        assert await cursor.fetchone() == ({"code": code, "params": {"done": 2, "total": 5}},)
