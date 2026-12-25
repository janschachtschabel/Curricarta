"""What the beat of the batches begins of a source once it is converted (plan M4v B3): its reckoning, and in a
batch released its extraction, as far as the cap reaches.

The foresight here is a convenience: a source is begun only where what is still expected of it and the room
its requests hold at once, beside those being read, fit what is left of the cap, so that its watch
(app/pipeline/watch.py) does not end it half paid; a smaller one goes before a larger one that does not fit,
and where none fits and nothing is under way any more, the batch is held. What holds the cap is each paid
request's reservation (app/usage/ledger.py, app/db/batch_budget.py), whatever was reckoned here.
"""

import logging
from collections.abc import Awaitable, Callable
from uuid import UUID

import psycopg

from app.api.document_access import reader
from app.batches.reckon_job import KIND as RECKON_KIND
from app.batches.reckon_job import payload_of
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.batch_budget import left_of_batch
from app.db.batch_by_model import count_anew, count_failed, put_back
from app.db.batch_state import Batch, held_batch, set_state, under_way
from app.db.batch_steps import ahead_of, all_read, ended_unseen, note_job, to_reckon
from app.db.batches import Item, item_at, move
from app.db.documents import get_editable_document
from app.db.rate_limits import RateLimited
from app.domain.batches import (
    ANSWER_CUT,
    BY_MODEL,
    BY_MODEL_IN_A_ROW,
    HAS_DOCUMENT,
    MODEL_NOT_CONFIGURED,
    OUT_OF_MONEY,
    Step,
)
from app.jobs.queue import account_lane, enqueue
from app.llm.client import price_of
from app.llm.settings import LLMSettings
from app.pipeline.extraction import BATCH_KIND
from app.pipeline.reckon_ahead import reckoned_for
from app.pipeline.start import ExtractionRefused, begin_document, begin_extraction
from app.usage.admission import NoBudget, TooManyJobs
from app.vocab.lookup import current_release

log = logging.getLogger(__name__)

type Act = Callable[[psycopg.AsyncConnection, Batch, Item], Awaitable[bool]]
# Runs an act on a source in a savepoint, its entry held; whether the source went on (app/batches/beat.py)
type Take = Callable[[Item, Act], Awaitable[bool]]
_TRIES = 20  # sources tried for one start


async def reckon_next(
    connection: psycopg.AsyncConnection, settings: Settings, llm: LLMSettings, batch: Batch, take: Take
) -> tuple[int, bool]:
    """Begin the reckoning of the first source that has none for these settings: how many sources went on,
    and whether a job was started."""
    current = reckoned_for(llm, settings.extract_concurrency, await current_release(connection))
    moved, started = 0, False

    async def reckon(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
        nonlocal started
        if not item.seen.has_document and not item.seen.conversion_fits:
            return False  # its entry holds another file by now
        job_id = await enqueue(
            connection,
            RECKON_KIND,
            account_lane(batch.account_id),
            payload_of(batch.id, item.position),
            unique_key=f"{RECKON_KIND}:{batch.id}:{item.position}",
        )
        await move(connection, batch, item.position, item.seen.state, "reckoning", job_id=job_id)
        if batch.state == "ready":  # it is so again once the new figures are there
            await set_state(connection, batch, "preparing")
        started = True
        return True

    for item in await to_reckon(connection, batch, current, limit=_TRIES):
        moved += await take(item, reckon)
        if started:
            break
    return moved, started


async def end_unpaid(connection: psycopg.AsyncConnection, batch: Batch, take: Take, limit: int) -> int:
    """Skip the sources of a batch in which none is left to pay for, released or not: how many. While one is,
    the others stay as they are until it is released - who made them out may still go."""
    moved = 0
    for item in await all_read(connection, batch, limit=limit):
        moved += await take(item, _skip)
    return moved


async def _skip(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
    """Whether the source is at its end for the document somebody else read its conversion into."""
    if item.read_into is None or not item.seen.conversion_fits:
        return False
    into = item.read_into
    await move(
        connection, batch, item.position, item.seen.state, "skipped", code=HAS_DOCUMENT, document_id=into
    )
    return True


async def read_next(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    llm: LLMSettings,
    batch: Batch,
    who: Principal,
    take: Take,
) -> tuple[int, bool]:
    """Begin the extraction of the first prepared source the cap reaches for, or hold the batch where there
    is none, and none to come: how many sources went on, and whether a job was started. Nothing is begun
    beside a source that ended this moment: how it did may hold the batch, and the next beat says so."""
    if await ended_unseen(connection, batch):
        return 0, False
    current = reckoned_for(llm, settings.extract_concurrency, await current_release(connection))
    waiting, promised = await ahead_of(connection, batch, current)
    if not waiting:
        return 0, False
    room = max(0, await left_of_batch(connection, batch.id) - promised)
    fitting = [one for one in waiting if not one.stale and one.tokens <= room]
    moved, started = 0, False
    refused: Exception | None = None

    async def read(connection: psycopg.AsyncConnection, batch: Batch, item: Item) -> bool:
        nonlocal started, refused
        if await _skip(connection, batch, item):
            return True
        try:
            started = await _read(connection, settings, batch, who, item)
        except (NoBudget, TooManyJobs, RateLimited) as error:
            refused = error  # the account's: it would refuse the others as well
            raise
        return started

    for one in [one for one in fitting if one.free][:_TRIES]:
        item = await item_at(connection, batch, one.position)
        if item is not None:
            moved += await take(item, read)
        if moved or refused is not None:  # one moved without a start: the next has a transaction of its own
            break
    if isinstance(refused, NoBudget):
        await set_state(connection, batch, "held", "no_budget")
    elif (
        not fitting
        and all(one.free and not one.stale for one in waiting)
        and not await under_way(connection, batch)
    ):
        await set_state(connection, batch, "held", "cap_reached")
    return moved, started


async def _read(
    connection: psycopg.AsyncConnection, settings: Settings, batch: Batch, who: Principal, item: Item
) -> bool:
    """Whether the source's extraction was begun: of a document made now, or on with the one it has."""
    document_id: UUID
    if item.document_id is not None:
        document = await get_editable_document(connection, reader(who, settings), item.document_id)
        if document is None:
            raise ExtractionRefused("not_owner", "The document is another's.")
        document_id = document.id
        job_id = await begin_extraction(connection, settings, who, document, kind=BATCH_KIND, batch=batch.id)
    else:
        if not item.seen.conversion_fits or item.source_id is None or item.conversion_id is None:
            return False  # its entry holds another file by now: it is converted anew
        if item.seen.document_gone:
            return False  # deleted this moment: the next beat ends it
        made, job_id = await begin_document(
            connection,
            settings,
            who,
            source_id=item.source_id,
            conversion_id=item.conversion_id,
            sector=item.sector,
            regions=item.regions,
            kind=BATCH_KIND,
            batch=batch.id,
        )
        document_id = made.id
    await note_job(connection, batch, item.position, job_id)
    await move(
        connection, batch, item.position, "prepared", "extracting", job_id=job_id, document_id=document_id
    )
    return True


async def hold_for_price(connection: psycopg.AsyncConnection, llm: LLMSettings, batch: Batch) -> Batch:
    """The batch, held where a token costs something else than when its cap was released: another model, or
    other weights. Its sources are reckoned anew, and read once somebody released it for the new price."""
    if batch.state != "running" or batch.released_for == price_of(llm):
        return batch
    await set_state(connection, batch, "held", "price_changed")
    return await held_batch(connection, batch.id) or batch


async def note_end(
    connection: psycopg.AsyncConnection, batch: Batch, item: Item, step: Step, *, hangs: bool
) -> None:
    """A source went on by ``step``. Where it was read and ended for want of money, or by the model as so many
    in a row did, its batch begins no other until it is released anew; ``hangs``: no attempt to read it was
    answered, which is told at once - each is paid for as if it were."""
    held = OUT_OF_MONEY.get(step.code or "")
    if item.seen.state == "extracting":
        if step.state == "failed" and step.code in BY_MODEL:
            in_a_row, held_for = await count_failed(connection, batch, item.position)
            at_once = hangs or step.code == MODEL_NOT_CONFIGURED or held_for == "model_failing"
            if at_once or in_a_row >= BY_MODEL_IN_A_ROW:
                await put_back(connection, batch)
                held = "model_failing"
                log.warning(
                    "batch %s: held, %d source(s) in a row ended by the model, the last with %s",
                    batch.id,
                    in_a_row,
                    step.code,
                )
        elif step.state == "done" or step.code == ANSWER_CUT:
            await count_anew(connection, batch.id)
    now = await held_batch(connection, batch.id)
    if held is not None and now is not None and now.state == "running":
        await set_state(connection, now, "held", held)
