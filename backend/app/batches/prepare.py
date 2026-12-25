"""What the beat of the batches does with a source until it is converted (plan M4v B2): its fetch and its
conversion begun, the rests of its host kept, and what became of a step written down (``go_on``)."""

import heapq
from datetime import datetime

import psycopg

from app.batches.spend import Take, note_end
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.batch_by_model import never_answered
from app.db.batch_hosts import given_up, rests_until, served_meanwhile
from app.db.batch_state import Batch
from app.db.batches import Item, converted, item_at, move, startable
from app.db.rate_limits import RateLimited
from app.db.source_fetches import host_of
from app.domain.batches import HAS_DOCUMENT, HOST_GIVEN_UP, HOST_RESTING, MAX_RESTS, judge, rest_after
from app.sources.convert_start import begin_conversion
from app.sources.fetch_start import begin_fetch

_TRIES = 20  # sources tried for one start: refused for now, they are not all asked again in one beat


class NoPlace(Exception):
    """The step needs a job after all, and the batches have no place for one."""


async def take_converted(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    batch: Batch,
    who: Principal,
    take: Take,
    limit: int,
) -> int:
    """Take on the waiting sources whose conversion is there or under way: that needs no job, and no place."""

    async def follow(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
        if await _begin(connection, settings, batch, who, item):
            raise NoPlace  # rolled back: it has its turn at a start
        return True

    moved = 0
    for item in await converted(connection, batch, settings.conversion_engine_list, limit=limit):
        moved += await take(item, follow)
    return moved


async def prepare_one(
    connection: psycopg.AsyncConnection, settings: Settings, batch: Batch, who: Principal, take: Take
) -> tuple[int, bool]:
    """Begin the first waiting source that can be begun. The limit of a minute met with a fetch holds up no
    conversion, nor the other way round."""
    moved, started = 0, False
    limited: set[bool] = set()  # whether of those with their file, or of those without

    async def begin(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
        nonlocal started
        try:
            started = await _begin(connection, settings, batch, who, item)
        except RateLimited:
            limited.add(item.seen.has_file)
            raise
        return True

    with_file, without = [
        await startable(connection, batch, file=file, limit=_TRIES) for file in (True, False)
    ]
    for item in heapq.merge(with_file, without, key=lambda item: (-item.rests, item.position)):
        if item.seen.has_file in limited:
            continue
        moved += await take(item, begin)
        if started:
            break
    return moved, started


async def go_on(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
    """What was seen of the source takes it to its next state; whether anything did."""
    step = judge(item.seen)
    if step is None:
        return False
    if step.code == HOST_RESTING and step.state == "waiting":
        await _refused(connection, batch, item)
    else:
        hangs = await never_answered(connection, batch, item.position) if step.state == "failed" else False
        into = item.read_into if step.code == HAS_DOCUMENT else None
        await move(
            connection, batch, item.position, item.seen.state, step.state, code=step.code, document_id=into
        )
        await note_end(connection, batch, item, step, hangs=hangs)
    return True


async def _refused(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> None:
    """The source's fetch met its host at rest: it waits, and ends where it met that too often while the host
    served nobody."""
    assert item.source_id is not None  # noqa: S101 - judged lost otherwise
    own = host_of(item.url or "")
    served = await served_meanwhile(connection, item.source_id, {own, item.refused_by or own})
    rests = 0 if served else item.rests + 1
    if rests >= MAX_RESTS:
        await move(connection, batch, item.position, "fetching", "failed", code=HOST_RESTING, rests=rests)
        return
    until = await rests_until(connection, batch.id, item.source_id, item.url or "")
    await _wait(connection, batch, item, until, rests)


async def _wait(
    connection: psycopg.AsyncConnection,
    batch: Batch,
    item: Item,
    until: datetime | None,
    rests: int | None = None,
) -> None:
    await move(
        connection,
        batch,
        item.position,
        item.seen.state,
        "waiting",
        code=HOST_RESTING,
        rest=rest_after(rests or 0),
        until=until,
        rests=rests,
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
            await go_on(connection, batch, there)
        return False
    if item.url is not None:
        if await given_up(connection, batch.id, item.url):
            await move(connection, batch, item.position, "waiting", "failed", code=HOST_GIVEN_UP)
            return False
        until = await rests_until(connection, batch.id, item.source_id, item.url)
        if until is not None:  # not asked, it waits with the host: no refusal of its own
            await _wait(connection, batch, item, until)
            return False
    job_id = await begin_fetch(connection, settings, who, item.source_id, batch=batch.id)
    await move(connection, batch, item.position, "waiting", "fetching", job_id=job_id)
    return True
