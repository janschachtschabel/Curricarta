"""A batch of sources itself (migration batch; plan M4v B2): whose turn it is, its state, its cancel and its
retry; its sources are app/db/batches.py's.

The beat's functions run in its transaction, which holds the batch's row; ``cancel_batch`` and
``retry_batch`` take that row first themselves. After it come the rows of jobs, never the other way round.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

import psycopg

from app.domain.batches import BATCH_NEXT, ENDED, BatchState, HeldCode
from app.jobs.queue import request_cancel

# The beat of one instance at a time, whichever worker it runs in; the two-key form, apart from the one-key
# locks as the files' (app/db/deleting.py)
_BEAT_LOCK = (0x6261_7463, 1)
_OPEN = "('queued', 'running')"
# A batch cancelled is looked at until its last source is at its end
_NEXT = """
SELECT b.id, b.account_id, b.state, b.released_for FROM batch b
WHERE b.id <> ALL(%(passing)s) AND b.state <> 'done' AND (b.state <> 'cancelled' OR EXISTS (
    SELECT FROM batch_item i WHERE i.batch_id = b.id AND i.state <> ALL(%(ended)s)
))
ORDER BY b.beat_at NULLS FIRST, b.created_at, b.id LIMIT 1
FOR UPDATE OF b SKIP LOCKED
"""
# A source whose file is there waits for no host
_SETTLED = """
SELECT count(*) FILTER (WHERE i.state <> ALL(%(ended)s)), count(*) FILTER (WHERE i.state = 'prepared'),
    count(*) FILTER (WHERE i.state <> ALL(%(ended)s) AND i.state <> 'prepared'
        AND NOT (i.state = 'waiting' AND s.file_id IS NULL AND coalesce(i.wait_until > now(), false)))
FROM batch_item i LEFT JOIN source s ON s.id = i.source_id WHERE i.batch_id = %(batch)s
"""
_OPEN_JOBS_OF = f"""
SELECT j.id FROM batch_item i JOIN job j ON j.id = i.job_id
WHERE i.batch_id = %s AND i.state <> ALL(%s) AND j.status IN {_OPEN} ORDER BY i.position
"""  # noqa: S608 - fixed parts
# Back to the last step that was finished; without its entry and without a document there is none
_RETRY = """
UPDATE batch_item i SET rests = 0, code = NULL, wait_until = NULL, job_id = NULL, changed_at = now(),
    begun = i.document_id IS NOT NULL,
    state = CASE WHEN i.document_id IS NOT NULL THEN 'prepared' WHEN x.converted THEN 'converting'
        ELSE 'waiting' END,
    conversion_id = CASE WHEN i.document_id IS NOT NULL OR x.converted THEN i.conversion_id END,
    expected_tokens = CASE WHEN i.document_id IS NOT NULL THEN i.expected_tokens END,
    unfavourable_tokens = CASE WHEN i.document_id IS NOT NULL THEN i.unfavourable_tokens END,
    room_tokens = CASE WHEN i.document_id IS NOT NULL THEN i.room_tokens END,
    whole_tokens = CASE WHEN i.document_id IS NOT NULL THEN i.whole_tokens END,
    price = CASE WHEN i.document_id IS NOT NULL THEN i.price END,
    reckoned_for = CASE WHEN i.document_id IS NOT NULL THEN i.reckoned_for END,
    reckoned_at = CASE WHEN i.document_id IS NOT NULL THEN i.reckoned_at END
FROM (
    SELECT o.position, EXISTS (SELECT FROM conversion c JOIN source s ON s.file_id = c.source_file_id
        WHERE c.id = o.conversion_id AND s.id = o.source_id AND c.status = 'done') AS converted
    FROM batch_item o WHERE o.batch_id = %(batch)s
) x
WHERE i.batch_id = %(batch)s AND i.position = x.position AND i.state = 'failed'
    AND (i.source_id IS NOT NULL OR i.document_id IS NOT NULL)
"""


@dataclass(frozen=True)
class Batch:
    id: UUID
    account_id: UUID
    state: BatchState
    released_for: str | None = None  # the price its cap was released for (app/llm/client.py price_of)


async def take_beat(connection: psycopg.AsyncConnection) -> bool:
    """Whether the caller's transaction now holds the instance's beat; False where another does."""
    cursor = await connection.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", _BEAT_LOCK)
    found = await cursor.fetchone()
    return bool(found and found[0])


async def next_batch(connection: psycopg.AsyncConnection, passing: Sequence[UUID]) -> Batch | None:
    """The batch with something left to do that waits longest for a job of its own, but those ``passing``
    names, its row held; one whose row another holds - it is just being cancelled - is passed by."""
    cursor = await connection.execute(_NEXT, {"passing": list(passing), "ended": list(ENDED)})
    found = await cursor.fetchone()
    return None if found is None else Batch(*found)


async def note_start(connection: psycopg.AsyncConnection, batch: Batch) -> None:
    """A job of the batch was started: another that waits has its turn before it."""
    await connection.execute("UPDATE batch SET beat_at = now() WHERE id = %s", (batch.id,))


async def settle(connection: psycopg.AsyncConnection, batch: Batch) -> BatchState:
    """Take the batch to the state its sources come to, and say which: "done" with the last at its end,
    "ready" once each is prepared, at its end or waits for a host at rest, and one at least is prepared."""
    if batch.state == "cancelled":
        return batch.state
    cursor = await connection.execute(_SETTLED, {"batch": batch.id, "ended": list(ENDED)})
    found = await cursor.fetchone()
    assert found is not None  # noqa: S101 - an aggregate always has its row
    going_on, prepared, under_way = found
    if not going_on:
        return await set_state(connection, batch, "done")
    if batch.state == "preparing" and prepared and not under_way:
        return await set_state(connection, batch, "ready")
    return batch.state


async def set_state(
    connection: psycopg.AsyncConnection, batch: Batch, state: BatchState, held: HeldCode | None = None
) -> BatchState:
    """The batch goes on to ``state``, which must follow its own; ``held``: what for."""
    if state not in BATCH_NEXT[batch.state]:
        raise ValueError(f"no batch goes from {batch.state!r} to {state!r}")
    await connection.execute(
        "UPDATE batch SET state = %s, held_code = %s WHERE id = %s AND state = %s",
        (state, held, batch.id, batch.state),
    )
    return state


async def under_way(connection: psycopg.AsyncConnection, batch: Batch) -> bool:
    """Whether anything is being done for a source of the batch, or may be begun now."""
    cursor = await connection.execute(_SETTLED, {"batch": batch.id, "ended": list(ENDED)})
    found = await cursor.fetchone()
    return bool(found and found[2])


async def held_batch(connection: psycopg.AsyncConnection, batch_id: UUID) -> Batch | None:
    """The batch as it is now, its row held."""
    cursor = await connection.execute(
        "SELECT id, account_id, state, released_for FROM batch WHERE id = %s FOR UPDATE", (batch_id,)
    )
    found = await cursor.fetchone()
    return None if found is None else Batch(*found)


async def cancel_batch(connection: psycopg.AsyncConnection, batch_id: UUID) -> bool:
    """Start nothing more of the batch, in the caller's transaction, which holds no lock of a tree: its
    waiting sources are skipped, its open jobs asked to stop; the beat takes the rest to its end as those do.
    Files, conversions and documents stay. False where there is no such batch or it is done; one cancelled
    already is cancelled."""
    batch = await held_batch(connection, batch_id)
    if batch is None or batch.state == "done":
        return False
    if batch.state != "cancelled":
        await set_state(connection, batch, "cancelled")
    cursor = await connection.execute(_OPEN_JOBS_OF, (batch.id, list(ENDED)))
    for (job_id,) in await cursor.fetchall():
        await request_cancel(connection, job_id, None)
    await connection.execute(
        "UPDATE batch_item SET state = 'skipped', code = 'cancelled', wait_until = NULL, changed_at = now()"
        " WHERE batch_id = %s AND state = 'waiting'",
        (batch.id,),
    )
    return True


async def retry_batch(connection: psycopg.AsyncConnection, batch_id: UUID) -> bool:
    """Take the batch's failed sources up again, each from the last step it finished, its rests counted anew;
    the cap goes with it: a new release follows. False where the batch is in no state for it."""
    batch = await held_batch(connection, batch_id)
    if batch is None or "preparing" not in BATCH_NEXT[batch.state]:
        return False
    await connection.execute(_RETRY, {"batch": batch.id})
    await set_state(connection, batch, "preparing")
    await connection.execute("UPDATE batch SET cap_tokens = NULL WHERE id = %s", (batch.id,))
    return True
