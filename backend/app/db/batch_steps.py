"""The steps of a batch's sources after their conversion (plan M4v B3): which are to be reckoned, which may be
read, and what each still takes of the cap. The beat asks in its transaction (app/batches/spend.py), the
reckoning's job writes under its lease (app/batches/reckon_job.py)."""

from dataclasses import dataclass
from uuid import UUID

import psycopg

from app.db.batch_budget import OPEN_SHARE, READ_INTO, ROOM, rest_of
from app.db.batch_state import Batch
from app.db.batches import ITEMS, Item, items_of

# Converted and not yet reckoned, or reckoned for another model, other weights, another cap of an answer or
# another release of the vocabularies; none that is to be skipped
_TO_RECKON = f"""{ITEMS} AND {READ_INTO} IS NULL AND (
        (i.state = 'converting' AND c.status = 'done' AND coalesce(c.source_file_id = s.file_id, false))
        OR (i.state = 'prepared' AND i.reckoned_for IS DISTINCT FROM %(current)s
            AND (i.document_id IS NOT NULL OR coalesce(c.source_file_id = s.file_id, false))))
ORDER BY i.position LIMIT %(limit)s"""
# The sources to be skipped, where no other of the batch is open: it needs no consent then, and ends
_ALL_READ = f"""{ITEMS} AND NOT EXISTS (
    SELECT FROM batch_item i
    WHERE i.batch_id = %(batch)s AND i.state <> ALL(%(ended)s) AND {READ_INTO} IS NULL
) ORDER BY i.position LIMIT %(limit)s"""
# Each source prepared or being read, with what the cap must still hold for it: what its open units are
# expected to cost, and its room - of one being read, less what its requests hold already. ``free``: it may
# be begun now - no job works on its document, and none of a batch reads its conversion for another entry.
# One to be skipped takes nothing and waits for nobody. Those the model failed before come last: what holds
# them may be their own, and must not stop the others at each release
_AHEAD = f"""
SELECT i.position, i.state, NOT e.skipped AND i.reckoned_for IS DISTINCT FROM %(current)s,
    CASE WHEN e.skipped THEN 0 ELSE {rest_of("i.expected_tokens")}
        + CASE WHEN i.state = 'extracting' THEN greatest({ROOM} - u.held, 0) ELSE {ROOM} END END,
    e.skipped OR NOT EXISTS (SELECT FROM job o WHERE o.unique_key = 'extract.run:' || i.document_id
            AND o.status IN ('queued', 'running'))
        AND NOT EXISTS (SELECT FROM batch_item t WHERE t.conversion_id = i.conversion_id
            AND t.state = 'extracting' AND (t.batch_id, t.position) <> (i.batch_id, i.position))
FROM batch_item i CROSS JOIN LATERAL (
    SELECT coalesce(sum(r.charged_tokens), 0) AS held
    FROM batch_job b JOIN usage_reservation r ON r.job_id = b.job_id
    WHERE b.batch_id = i.batch_id AND b.position = i.position
) u CROSS JOIN LATERAL ({OPEN_SHARE}) o
CROSS JOIN LATERAL (SELECT {READ_INTO} IS NOT NULL AS skipped OFFSET 0) e
WHERE i.batch_id = %(batch)s AND i.state IN ('prepared', 'extracting')
ORDER BY coalesce(i.by_model = 'put_back', false), i.position
"""  # noqa: S608 - fixed parts
# A source whose reading is over and that the beat has not looked at yet: by hand it may still be read
_ENDED_UNSEEN = """
SELECT EXISTS (
    SELECT FROM batch_item i LEFT JOIN job j ON j.id = i.job_id
    WHERE i.batch_id = %s AND i.state = 'extracting' AND coalesce(j.status NOT IN ('queued', 'running'), true)
        AND NOT EXISTS (SELECT FROM job o WHERE o.unique_key = 'extract.run:' || i.document_id
            AND o.status IN ('queued', 'running'))
)
"""
_BATCH_JOB = "INSERT INTO batch_job (job_id, batch_id, position) VALUES (%s, %s, %s)"
_OF_JOB = """
SELECT i.conversion_id, i.sector, i.regions FROM batch_item i JOIN conversion c ON c.id = i.conversion_id
WHERE i.batch_id = %s AND i.position = %s AND i.state = 'reckoning' AND i.job_id = %s AND c.status = 'done'
"""
_WRITE = """
UPDATE batch_item SET expected_tokens = %s, unfavourable_tokens = %s, room_tokens = %s,
    whole_tokens = %s, price = %s, reckoned_for = %s, reckoned_at = now(), code = %s, changed_at = now()
WHERE batch_id = %s AND position = %s AND state = 'reckoning' AND job_id = %s AND conversion_id = %s
"""


@dataclass(frozen=True)
class Waiting:
    """A prepared source, and what the cap must still hold for it."""

    position: int
    stale: bool  # reckoned for something else than what would read it
    tokens: int
    free: bool


@dataclass(frozen=True)
class Figures:
    """What a reckoning made of a source's conversion."""

    conversion_id: UUID
    expected: int
    unfavourable: int
    room: int
    whole: int  # app/pipeline/reckon_ahead.py Ahead
    price: str
    reckoned_for: str
    code: str | None  # what makes it less sure


async def to_reckon(
    connection: psycopg.AsyncConnection, batch: Batch, current: str, *, limit: int
) -> list[Item]:
    """The first sources without figures for ``current`` (app/pipeline/reckon_ahead.py reckoned_for)."""
    return await items_of(connection, _TO_RECKON, batch, current=current, limit=limit)


async def all_read(connection: psycopg.AsyncConnection, batch: Batch, *, limit: int) -> list[Item]:
    """The open sources of a batch each of which somebody else has read since; none where one is
    left to read."""
    return await items_of(connection, _ALL_READ, batch, limit=limit)


async def ended_unseen(connection: psycopg.AsyncConnection, batch: Batch) -> bool:
    """Whether a source of the batch was read, or ended, since the beat took its sources on."""
    cursor = await connection.execute(_ENDED_UNSEEN, (batch.id,))
    found = await cursor.fetchone()
    return bool(found and found[0])


async def ahead_of(
    connection: psycopg.AsyncConnection, batch: Batch, current: str
) -> tuple[list[Waiting], int]:
    """The prepared sources by position, and what the cap must still hold for those being read."""
    cursor = await connection.execute(_AHEAD, {"batch": batch.id, "current": current})
    waiting, under_way = [], 0
    for position, state, stale, tokens, free in await cursor.fetchall():
        if state == "extracting":
            under_way += int(tokens or 0)
        else:
            waiting.append(Waiting(position, stale or tokens is None, int(tokens or 0), free))
    return waiting, under_way


async def note_job(connection: psycopg.AsyncConnection, batch: Batch, position: int, job_id: UUID) -> None:
    """The job spends for the batch: in the transaction that enqueues it, so that no request of it is
    reserved before (app/db/batch_budget.py)."""
    await connection.execute(_BATCH_JOB, (job_id, batch.id, position))


async def reckoned_by(
    connection: psycopg.AsyncConnection, batch_id: UUID, position: int, job_id: UUID
) -> tuple[UUID, str, list[str]] | None:
    """The conversion, sector and regions the job is to reckon; None where the source went on without it."""
    cursor = await connection.execute(_OF_JOB, (batch_id, position, job_id))
    found = await cursor.fetchone()
    return None if found is None else (found[0], found[1], list(found[2]))


async def write_reckoning(
    connection: psycopg.AsyncConnection, batch_id: UUID, position: int, job_id: UUID, figures: Figures
) -> bool:
    """The figures at the source, while it still waits for them of this job; whether it did."""
    tokens = (figures.expected, figures.unfavourable, figures.room, figures.whole)
    of = (*tokens, figures.price, figures.reckoned_for, figures.code)
    cursor = await connection.execute(_WRITE, (*of, batch_id, position, job_id, figures.conversion_id))
    return cursor.rowcount == 1
