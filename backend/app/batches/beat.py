"""The beat of the batches (plan M4v B2): what takes each source of a batch from step to step.

Every few seconds a worker looks at the batches with something left to do. What became of a step it reads
from what is there - the file, the conversion, the document's last check (app/domain/batches.py judge) -,
so a worker that died, a job swept away, an entry deleted or a document finished by hand hold nothing up. It
starts the next step as a route would, by the same functions and in the name of the account that started the
batch, read anew each time.

One beat runs in the whole instance at a time. A transaction looks after one batch and starts one job at the
most: so batches take turns, and no transaction waits for the locks of two starts. It never waits for an
entry someone is taking away or changing: that source has its turn at the next beat. Each source has a
savepoint, in which its job and its new state are written together; what is refused there is its own.

The settings a start reads are the worker's here and the API's elsewhere: ``SHARED_SETTINGS`` must be the
same for both (docs/uebergabe/konfiguration.md, tests/deploy/test_shared_settings.py).
"""

import logging
from collections.abc import Awaitable, Callable
from uuid import UUID

import psycopg
from psycopg_pool import AsyncConnectionPool

from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.core.logging import current_request_id
from app.core.settings import Settings
from app.db.accounts import principal_of, record_audit
from app.db.batches import (
    Batch,
    Item,
    cancel_batch,
    followed,
    item_at,
    jobs_open,
    move,
    next_batch,
    note_start,
    rests_until,
    settle,
    startable,
    take_beat,
)
from app.db.deleting import hold_entry_now
from app.db.rate_limits import RateLimited
from app.domain.batches import HOST_RESTING, MAX_RESTS, UNEXPECTED, judge
from app.jobs.queue import OpenJob
from app.sources.convert_start import begin_conversion
from app.sources.fetch_start import begin_fetch
from app.usage.admission import TooManyJobs

log = logging.getLogger(__name__)

SHARED_SETTINGS = (
    "conversion_engines",
    "conversions_per_minute",
    "url_imports_per_minute",
    "max_jobs_in_flight",
    "model_starts_per_minute",
    "third_party_markdown",
    "third_party_verbatim",
)
_PAGE = 100  # sources read at once
_TRIES = 20  # sources tried for one start: refused for now, they are not all asked again in one beat
_LOCK_TIMEOUT = "SET LOCAL lock_timeout = '2s'"
# What passes by itself: the source keeps its state and has its turn at the next beat
_PASSES = (psycopg.OperationalError, RateLimited, TooManyJobs, OpenJob)


async def beat(pool: AsyncConnectionPool, settings: Settings) -> int:
    """Take the batches on as far as they go now; how many sources went to another state. Another beat
    running in the instance does it all: 0."""
    moved = 0
    passing: list[UUID] = []
    while True:
        async with pool.connection() as connection, connection.transaction():
            await connection.execute(_LOCK_TIMEOUT)
            if not await take_beat(connection):
                return moved
            batch = await next_batch(connection, passing)
            if batch is None:
                return moved
            steps, started = await _look_after(connection, settings, batch)
        moved += steps
        if not started:  # nothing more to start of it for now; with a job started its turn comes again
            passing.append(batch.id)


async def _look_after(
    connection: psycopg.AsyncConnection, settings: Settings, batch: Batch
) -> tuple[int, bool]:
    """How many of the batch's sources went on, and whether a job was started."""
    who = await principal_of(connection, batch.account_id)
    if batch.state != "cancelled" and (who is None or not who.roles & EDITORS):
        batch = await _give_up(connection, batch)
    moved = await _follow(connection, batch)
    started = False
    if batch.state != "cancelled":
        assert who is not None  # noqa: S101 - given up otherwise
        steps, started = await _start_one(connection, settings, batch, who)
        moved += steps
        await settle(connection, batch)
    return moved, started


async def _give_up(connection: psycopg.AsyncConnection, batch: Batch) -> Batch:
    """Who started the batch may start nothing any more: disabled, or no editor's."""
    await cancel_batch(connection, batch.id)
    details = {"code": "account_not_allowed"}
    await record_audit(
        connection, None, "", "batch.cancel", f"batch:{batch.id}", details, current_request_id()
    )
    return Batch(batch.id, batch.account_id, "cancelled")


async def _follow(connection: psycopg.AsyncConnection, batch: Batch) -> int:
    moved = after = 0
    while items := await followed(connection, batch, after=after, limit=_PAGE):
        for item in items:
            if judge(item.seen) is not None:
                moved += await _in_savepoint(connection, batch, item, _go_on)
        after = items[-1].position
    return moved


async def _start_one(
    connection: psycopg.AsyncConnection, settings: Settings, batch: Batch, who: Principal
) -> tuple[int, bool]:
    """Begin the first waiting source that can be begun, where the batches together have room for a job; one
    whose conversion is there already needs none, and the next is tried."""
    if await jobs_open(connection) >= settings.batch_jobs_at_once:
        return 0, False
    moved, started = 0, False

    async def begin(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
        nonlocal started
        started = await _begin(connection, settings, batch, who, item)
        return True

    for item in await startable(connection, batch, limit=_TRIES):
        moved += await _in_savepoint(connection, batch, item, begin)
        if started:
            await note_start(connection, batch)
            break
    return moved, started


async def _in_savepoint(
    connection: psycopg.AsyncConnection,
    batch: Batch,
    item: Item,
    act: Callable[[psycopg.AsyncConnection, Batch, Item], Awaitable[bool]],
) -> bool:
    """Whether ``act`` took the source on, or its refusal ended it. The entry is held first and the source
    read again under it: taken away or changed since the page was read, it is judged as it is now."""
    try:
        async with connection.transaction():
            if item.source_id is not None and not await hold_entry_now(connection, item.source_id):
                return False
            fresh = await item_at(connection, batch, item.position)
            return fresh is not None and await act(connection, batch, fresh)
    except _PASSES as error:
        if connection.closed:
            raise
        log.info("batch %s: source %d waits: %s", batch.id, item.position, type(error).__name__)
        return False
    except Exception as error:
        if connection.closed:
            raise
        code = getattr(error, "code", None)
        if not isinstance(code, str):
            code = UNEXPECTED
            log.warning("batch %s: source %d failed: %s", batch.id, item.position, type(error).__name__)
        await move(connection, batch, item.position, item.seen.state, "failed", code=code[:60])
        return True


async def _go_on(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
    step = judge(item.seen)
    if step is None:
        return False
    if step.code == HOST_RESTING and step.state == "waiting":
        await _rest(connection, batch, item)
    else:
        await move(connection, batch, item.position, item.seen.state, step.state, code=step.code)
    return True


async def _rest(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> None:
    """The source's host rests: it waits, or ends where it met that too often."""
    was = item.seen.state
    if item.rests + 1 >= MAX_RESTS:
        await move(connection, batch, item.position, was, "failed", code=HOST_RESTING, rested=True)
        return
    until = None
    if item.source_id is not None and item.url is not None:
        until = await rests_until(connection, item.source_id, item.url)
    await move(
        connection,
        batch,
        item.position,
        was,
        "waiting",
        code=HOST_RESTING,
        rested_until=until,
        rested=True,
    )


async def _begin(
    connection: psycopg.AsyncConnection, settings: Settings, batch: Batch, who: Principal, item: Item
) -> bool:
    """Take a waiting source to its fetch or its conversion; whether a job was started for it. A conversion
    someone else asked for is followed without a job of the batch's, so that a cancel leaves it alone."""
    assert item.source_id is not None  # noqa: S101 - only those with an entry are startable
    if item.seen.has_file:
        begun = await begin_conversion(connection, settings, who, item.source_id, batch=batch.id)
        await move(
            connection,
            batch,
            item.position,
            "waiting",
            "converting",
            conversion_id=begun.conversion_id,
            job_id=begun.job_id,
        )
        if begun.job_id is not None:
            return True
        there = await item_at(connection, batch, item.position)  # done already, or read by someone before
        if there is not None:
            await _go_on(connection, batch, there)
        return False
    if item.url is not None and await rests_until(connection, item.source_id, item.url) is not None:
        await _rest(connection, batch, item)
        return False
    job_id = await begin_fetch(connection, settings, who, item.source_id, batch=batch.id)
    await move(connection, batch, item.position, "waiting", "fetching", job_id=job_id)
    return True
