"""The beat of the batches (plan M4v B2): what takes each source of a batch from step to step.

Every few seconds a worker looks at the batches with something left to do. What became of a step it reads
from what is there - the file, the conversion, the document's last check (app/domain/batches.py judge) -,
so a worker that died, a job swept away, an entry deleted or a document finished by hand hold nothing up. It
starts the next step as a route would, by the same functions and in the name of the account that started the
batch, read anew each time.

One beat runs in the whole instance at a time. A transaction looks after one batch, takes at most _MOVES of
its sources on and starts one job at the most: so batches take turns, a cancel is not kept waiting, and no
transaction waits for the locks of two starts. It never waits for an entry someone is taking away or
changing: that source has its turn at the next beat. Each source has a savepoint, in which its job and its
new state are written together; what is refused there is its own.

The settings a start reads are the worker's here and the API's elsewhere: ``SHARED_SETTINGS`` must be the
same for both (docs/uebergabe/konfiguration.md, tests/deploy/test_shared_settings.py).
"""

import logging
import traceback
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePath
from uuid import UUID

import psycopg
from psycopg_pool import AsyncConnectionPool

from app.api.source_content import EDITORS
from app.batches.prepare import NoPlace, go_on, prepare_one, take_converted
from app.batches.spend import Act, Take, end_unpaid, hold_for_price, read_next, reckon_next
from app.core import metrics
from app.core.auth import Principal
from app.core.logging import current_request_id
from app.core.settings import Settings
from app.db.accounts import principal_of, record_audit
from app.db.batch_state import Batch, cancel_batch, held_batch, next_batch, note_start, settle, take_beat
from app.db.batches import Item, followed, item_at, jobs_open, move
from app.db.deleting import hold_entry_now
from app.db.rate_limits import RateLimited
from app.domain.batches import UNEXPECTED, judge
from app.jobs.queue import OpenJob
from app.llm.settings import LLMSettings
from app.pipeline.start import BeingExtracted
from app.usage.admission import NoBudget, TooManyJobs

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
_MOVES = 50  # sources taken on in a transaction: it holds the batch, each entry, and a savepoint for each
_LOCK_TIMEOUT = "SET LOCAL lock_timeout = '2s'"
# What passes by itself: the source keeps its state and has its turn at the next beat
_PASSES = (
    psycopg.OperationalError,
    RateLimited,
    TooManyJobs,
    NoBudget,  # its batch is held for it (app/batches/spend.py)
    OpenJob,
    BeingExtracted,
    NoPlace,
)


@dataclass
class _Tally:
    """What a beat did, for its one line in the log."""

    moved: int = 0
    started: int = 0
    refused: Counter[str] = field(default_factory=Counter)  # for now, by the kind of refusal

    def say(self) -> None:
        if self.moved or self.started or self.refused:
            refused = ", ".join(f"{kind}: {count}" for kind, count in sorted(self.refused.items()))
            log.info(
                "beat: %d source(s) went on, %d job(s) started; refused for now: %s",
                self.moved,
                self.started,
                refused or "none",
            )


async def beat(pool: AsyncConnectionPool, settings: Settings, llm: LLMSettings) -> int:
    """Take the batches on as far as they go now, their sources reckoned and read by the model of ``llm``; how
    many went to another state. Another beat running in the instance does it all: 0."""
    tally = _Tally()
    if await _go_round(pool, settings, llm, tally):
        metrics.BEAT_AT.set_to_current_time()
    tally.say()
    return tally.moved


async def _go_round(pool: AsyncConnectionPool, settings: Settings, llm: LLMSettings, tally: _Tally) -> bool:
    """Look after each batch until there is nothing to do for now; False where another beat runs."""
    passing: list[UUID] = []
    while True:
        async with pool.connection() as connection, connection.transaction():
            await connection.execute(_LOCK_TIMEOUT)
            if not await take_beat(connection):
                return False
            batch = await next_batch(connection, passing)
            if batch is None:
                return True
            moved, again = await _look_after(connection, settings, llm, batch, tally)
        tally.moved += moved
        if not again:
            passing.append(batch.id)


async def _look_after(
    connection: psycopg.AsyncConnection, settings: Settings, llm: LLMSettings, batch: Batch, tally: _Tally
) -> tuple[int, bool]:
    """How many of the batch's sources went on, and whether there may be more to do for it at once: a job was
    started, or the transaction took on as many as it may."""
    who = await principal_of(connection, batch.account_id)
    if batch.state != "cancelled" and (who is None or not who.roles & EDITORS):
        batch = await _give_up(connection, batch)
    moved = await _follow(connection, batch, tally)
    if batch.state == "cancelled":
        return moved, moved >= _MOVES
    assert who is not None  # noqa: S101 - given up otherwise
    batch = await held_batch(connection, batch.id) or batch  # held, where a source ended for want of money
    batch = await hold_for_price(connection, llm, batch)
    started = False

    async def take(item: Item, act: Act) -> bool:
        return await _in_savepoint(connection, batch, item, act, tally)

    if moved < _MOVES:
        moved += await take_converted(connection, settings, batch, who, take, _MOVES - moved)
    if moved < _MOVES:
        moved += await end_unpaid(connection, batch, take, _MOVES - moved)
    if moved < _MOVES:
        steps, started = await _start_one(connection, settings, llm, batch, who, take, moved)
        tally.started += started
        moved += steps
    await settle(connection, await held_batch(connection, batch.id) or batch)
    put_off = batch.state == "running" and moved > 0  # reading a source: see _start_one
    return moved, started or put_off or moved >= _MOVES


async def _give_up(connection: psycopg.AsyncConnection, batch: Batch) -> Batch:
    """Who started the batch may start nothing any more: disabled, or no editor's."""
    await cancel_batch(connection, batch.id)
    details = {"code": "account_not_allowed"}
    await record_audit(
        connection, None, "", "batch.cancel", f"batch:{batch.id}", details, current_request_id()
    )
    return Batch(batch.id, batch.account_id, "cancelled")


async def _follow(connection: psycopg.AsyncConnection, batch: Batch, tally: _Tally) -> int:
    """Take on the sources something became of, _MOVES at the most: counted are those that went on, so that
    entries held by others take nobody's place."""
    moved = after = 0
    while items := await followed(connection, batch, after=after, limit=_PAGE):
        for item in items:
            if judge(item.seen) is not None:
                moved += await _in_savepoint(connection, batch, item, go_on, tally)
                if moved >= _MOVES:
                    return moved
        after = items[-1].position
    return moved


async def _start_one(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    llm: LLMSettings,
    batch: Batch,
    who: Principal,
    take: Take,
    before: int,
) -> tuple[int, bool]:
    """Begin the next step of one source, where the batches together have room for a job: a reckoning first,
    then a fetch or a conversion, and at last, in a batch released, an extraction - that in a transaction
    which moved no source, ``before`` or now: it locks the document's tree, and who deletes a document holds
    that and then wants the source's row."""
    if await jobs_open(connection) >= settings.batch_jobs_at_once:
        return 0, False
    moved, started = await reckon_next(connection, settings, llm, batch, take)
    if not started:
        steps, started = await prepare_one(connection, settings, batch, who, take)
        moved += steps
    if not started and not before + moved and batch.state == "running":
        steps, started = await read_next(connection, settings, llm, batch, who, take)
        moved += steps
    if started:
        await note_start(connection, batch)
    return moved, started


async def _in_savepoint(
    connection: psycopg.AsyncConnection,
    batch: Batch,
    item: Item,
    act: Act,
    tally: _Tally,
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
        tally.refused[type(error).__name__] += 1
        return False
    except Exception as error:
        if connection.closed:
            raise
        code = getattr(error, "code", None)
        if not isinstance(code, str):
            code = UNEXPECTED
            log.warning(
                "batch %s: source %d failed on its way from %s: %s at %s",
                batch.id,
                item.position,
                item.seen.state,
                type(error).__name__,
                _place(error),
            )
        await move(connection, batch, item.position, item.seen.state, "failed", code=code[:60])
        return True


def _place(error: Exception) -> str:
    """The file and line the error came from, the innermost outside the libraries; never its words."""
    frames = traceback.extract_tb(error.__traceback__)
    own = [frame for frame in frames if "site-packages" not in frame.filename] or list(frames)
    return f"{PurePath(own[-1].filename).name}:{own[-1].lineno}" if own else "?"
