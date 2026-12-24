"""The interpretation of a document (plan M3b, N1) as its starter and its steps share it: the switch, the
job kinds, their keys, and the chain - ``interpret.run`` decomposes the statements, ``embed.run`` embeds what
is due, ``interpret.link`` links to concepts, and one last ``embed.run`` embeds the concepts it proposed.
Without embedding models the chain leaves both embeds out.

The keys are none of the extraction's (app/pipeline/extraction.py): an editor changes the document beside its
interpretation, which drops what it read of a statement changed meanwhile; only the document's taking away
waits (app/api/deleting.py). A step makes the next one's job before its own ends, so the chain is never seen
without an open job between two steps.

What each step's handler owes (D1, E2 and E5 of the plan), in this order:
1. ``unlocked``: the switch may have gone off while its job waited.
2. ``next_made``: where an attempt before this one made the next step, end without new work - that step may
   have ended, and none would follow what is written now.
3. Its work, then ``enqueue_next`` while its job still runs; the link too where it proposed nothing, as an
   attempt before may have.

Apart from the steps, so the API starts them without importing them."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.core.settings import Settings
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, JobStatus, OpenJob, enqueue, hold_lease
from app.pipeline.extraction import document_in
from app.pipeline.progress import report

RUN_KIND, EMBED_KIND, LINK_KIND = "interpret.run", "embed.run", "interpret.link"

# The next step this very job made, whatever became of it: its key is free again once it has ended
_MADE = "SELECT id FROM job WHERE unique_key = ANY(%s) AND payload->>'made_by' = %s LIMIT 1"
_CANCELLED = "SELECT cancel_requested FROM job WHERE id = %s"
# One statement, so one look at all steps: between two of them a step could end and the next be made.
# A step tried again beside the one it made: the later one is how far the chain has come
_OPEN = """
SELECT kind, id FROM job WHERE unique_key = ANY(%s) AND status IN ('queued', 'running')
ORDER BY created_at DESC, id DESC LIMIT 1
"""
# The same, or the one that ended last where none is open
_LAST = """
SELECT id, kind, status, CASE WHEN status = 'failed' THEN error->>'code' END AS error_code, created_at
FROM job WHERE unique_key = ANY(%s)
ORDER BY status IN ('queued', 'running') DESC, created_at DESC, id DESC LIMIT 1
"""


@dataclass(frozen=True)
class LastStep:
    id: UUID
    kind: str
    status: JobStatus
    error_code: str | None  # why it failed, where it did
    created_at: datetime


@dataclass(frozen=True)
class OpenStep:
    kind: str
    job_id: UUID


def interpretation_key(document_id: UUID, kind: str) -> str:
    """The key of the document's step of ``kind``; the last embed's is ``_last_embed_key``."""
    return f"{kind}:{document_id}"


def _last_embed_key(document_id: UUID) -> str:
    """The last embed's own key: the first embed may still be open - its lease lost after it made the link -
    and past reading what is due; sharing its key, concepts proposed meanwhile would stay without vectors."""
    return f"{interpretation_key(document_id, EMBED_KIND)}:last"


def interpretation_keys(document_id: UUID) -> list[str]:
    """The keys of every job of the document's chain."""
    steps = [interpretation_key(document_id, kind) for kind in (RUN_KIND, EMBED_KIND, LINK_KIND)]
    return [*steps, _last_embed_key(document_id)]


async def open_interpretation(connection: psycopg.AsyncConnection, document_id: UUID) -> OpenStep | None:
    """The chain's step waiting or running, the furthest on where a step before it is open too. One that
    starts a chain or takes the document away holds the tree's lock (app/db/nodes.py lock_tree)."""
    cursor = await connection.execute(_OPEN, (interpretation_keys(document_id),))
    found = await cursor.fetchone()
    return None if found is None else OpenStep(*found)


async def last_step(connection: psycopg.AsyncConnection, document_id: UUID) -> LastStep | None:
    """The chain's step waiting or running as ``open_interpretation`` names it, else its latest job, whatever
    became of it; None before the first."""
    async with connection.cursor(row_factory=class_row(LastStep)) as rows:
        await rows.execute(_LAST, (interpretation_keys(document_id),))
        return await rows.fetchone()


def unlocked(settings: Settings) -> None:
    """Refuse a step's work while the interpretation is off: its job may have waited since it was on."""
    if not settings.interpretation_enabled:
        raise PermanentError("interpretation_locked", "the interpretation is switched off")


async def next_made(connection: psycopg.AsyncConnection, job: Job) -> UUID | None:
    """The step an attempt of ``job`` made, waiting, running or ended; None where none did."""
    if (document_id := document_in(job.payload)) is None:
        return None
    cursor = await connection.execute(_MADE, (interpretation_keys(document_id), str(job.id)))
    found = await cursor.fetchone()
    return None if found is None else UUID(str(found[0]))


async def enqueue_next(
    connection: psycopg.AsyncConnection, settings: Settings, job: Job, document_id: UUID, after: str
) -> UUID | None:
    """The job of the step behind ``after``, which ``job`` - running still - has done; None where the chain
    ends: behind the last embed, behind the link without embedding models, and where the job's cancel was
    asked for. The link has its last embed made whatever it proposed: with nothing due, that ends at once.
    An attempt after one that made the next finds that job, ended or not, and makes no second; LeaseLost
    where the job is another attempt's by now."""
    payload: dict[str, Any] = {"document_id": str(document_id), "made_by": str(job.id)}
    if after == RUN_KIND and settings.embedding_model_list:
        kind, key = EMBED_KIND, interpretation_key(document_id, EMBED_KIND)
        payload["then_link"] = True
    elif after == RUN_KIND or (after == EMBED_KIND and job.payload.get("then_link") is True):
        kind, key = LINK_KIND, interpretation_key(document_id, LINK_KIND)
    elif after == LINK_KIND and settings.embedding_model_list:
        kind, key = EMBED_KIND, _last_embed_key(document_id)
        payload["then_link"] = False
    else:
        return None
    async with connection.transaction():
        await hold_lease(connection, job)  # two attempts of one job take turns here
        if (made := await next_made(connection, job)) is not None:
            return made
        cursor = await connection.execute(_CANCELLED, (job.id,))  # locked: no cancel comes between
        if await cursor.fetchone() == (True,):
            return None
        try:
            return await enqueue(connection, kind, job.lane, payload, unique_key=key)
        except OpenJob as open_one:
            return open_one.job_id


async def report_step(connection: psycopg.AsyncConnection, job: Job, *, done: int, total: int) -> None:
    """Note how far the step ``job`` is has come, in its kind's code; LeaseLost as ``report``."""
    if job.kind == RUN_KIND:
        await report(connection, job, "interpret_decompose", done=done, total=total)
    elif job.kind == EMBED_KIND:
        await report(connection, job, "interpret_embed", done=done, total=total)
    elif job.kind == LINK_KIND:
        await report(connection, job, "interpret_link", done=done, total=total)
    else:
        raise ValueError(f"{job.kind} is no step of the interpretation")
