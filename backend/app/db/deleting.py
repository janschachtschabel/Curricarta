"""Taking a document or a register entry away, or the file off an entry of no account (app/api/deleting.py),
and a file no entry holds any more.

What the store holds for them is noted in ``storage_garbage`` in the transaction that lets go of what
named it, and emptied after the commit - by the request, or by the next sweep (python -m app.retention)
where the store was away: a document's runs (``runs/<run>/``) and exports (``exports/<document>/``), a
file's object (``sources/<sha256>``, one key). A file's object is content-addressed: the same bytes uploaded
or fetched again name it once more. So a file's row is written, and taken away, under the file's own lock
(``lock_file``), and the row written takes the note on its object away; the sweep empties such a note under
the same lock and only while nothing holds the object (``held_files``; app/emptying.py).

A file taken off its entry leaves the record of how it came (``acquisition``), which names the file's row:
that row stays, as the record of the bytes that came, while its conversions and its object go as ever."""

from collections.abc import Sequence
from typing import Any, Literal
from uuid import UUID

import psycopg

from app.db.concepts import lock_concepts
from app.sources.register import RegisterStatus

# The two-key form of an advisory lock: its keys are apart from the one-key locks (the sweep's, the
# migration's). The second key is the hash of the file's storage key - two files sharing it only wait
FILE_LOCK = 0x736F_7572

_RUNS = "SELECT 'runs/' || id || '/' FROM extraction_run WHERE document_id = %s ORDER BY started_at, id"
_NOTE = "INSERT INTO storage_garbage (prefix) SELECT unnest(%s::text[]) ON CONFLICT (prefix) DO NOTHING"
# A job of the entry waiting or running: a conversion of its file asked and not done, or its fetch
_OPEN_JOB = """
SELECT job_id FROM conversion WHERE source_file_id = %(file)s AND status = 'pending'
UNION ALL
SELECT id FROM job
WHERE kind IN ('source.fetch', 'source.fetch_listed') AND status IN ('queued', 'running')
    AND payload->>'source_id' = %(source)s::text
LIMIT 1
"""
# A record of how a file came to an entry that holds it no more keeps the file's row
_RECORDED = "EXISTS (SELECT FROM acquisition a WHERE a.file_id = f.id)"
# The file, locked, where no entry holds it and no conversion of it waits
_ORPHAN = """
SELECT storage_key FROM source_file f WHERE f.id = %s
    AND NOT EXISTS (SELECT FROM source s WHERE s.file_id = f.id)
    AND NOT EXISTS (SELECT FROM conversion c WHERE c.source_file_id = f.id AND c.status = 'pending')
FOR UPDATE OF f
"""
# One whose row a record keeps is looked for as long as a conversion of it is there: that goes with its object
_ORPHANS = f"""
SELECT f.id FROM source_file f
WHERE NOT EXISTS (SELECT FROM source s WHERE s.file_id = f.id)
    AND NOT EXISTS (SELECT FROM conversion c WHERE c.source_file_id = f.id AND c.status = 'pending')
    AND (NOT {_RECORDED} OR EXISTS (SELECT FROM conversion c WHERE c.source_file_id = f.id))
    AND f.id <> ALL(%s)
ORDER BY f.created_at, f.id LIMIT %s
"""  # noqa: S608 - fixed parts
_DROP_ROW = f"DELETE FROM source_file f WHERE f.id = %s AND NOT {_RECORDED}"  # noqa: S608 - fixed parts
# The object of a file only a record names, once its last entry goes: no orphan the sweep would look for
_NOTE_RECORDED = f"""
INSERT INTO storage_garbage (prefix) SELECT f.storage_key FROM source_file f
WHERE f.id = %s AND {_RECORDED} AND NOT EXISTS (SELECT FROM source s WHERE s.file_id = f.id)
ON CONFLICT (prefix) DO NOTHING
"""  # noqa: S608 - fixed parts
_HELD = f"""
SELECT f.storage_key FROM source_file f WHERE f.storage_key = ANY(%s) AND (
    NOT {_RECORDED}
    OR EXISTS (SELECT FROM source s WHERE s.file_id = f.id)
    OR EXISTS (SELECT FROM conversion c WHERE c.source_file_id = f.id AND c.status = 'pending')
)
"""  # noqa: S608 - fixed parts
# The rights were judged by the file, and the next one may be another work: only what closes the entry stays
_TAKE_OFF = """
UPDATE source SET file_id = NULL, file_name = NULL, mime = NULL, register_status = %s, updated_at = now(),
    rights_status = CASE WHEN rights_status = 'geschuetzt' THEN rights_status ELSE 'unklar' END,
    rights_evidence = CASE WHEN rights_status = 'geschuetzt' THEN rights_evidence END,
    license = CASE WHEN rights_status = 'geschuetzt' THEN license END
WHERE id = %s
"""


EntryCode = Literal["seed_entry", "has_documents", "job_open"]


class EntryHeld(Exception):
    """The entry is not taken away, or keeps its file: ``seed_entry`` (of no account),
    ``has_documents`` (``count`` of them), ``job_open`` (``job_id``: a conversion of its file or its
    fetch waits or runs)."""

    def __init__(
        self,
        code: Literal["seed_entry", "has_documents", "job_open"],
        *,
        count: int = 0,
        job_id: UUID | None = None,
    ) -> None:
        super().__init__(f"the entry stays: {code}")
        self.code, self.count, self.job_id = code, count, job_id


async def lock_file(connection: psycopg.AsyncConnection, storage_key: str) -> None:
    """Wait for, then hold until the transaction ends, the lock of the file stored under ``storage_key``:
    its row written (app/db/sources.py file_row), taken away (``drop_orphan_file``) and its object emptied
    (the sweep, under the same keys as a session's lock) one at a time."""
    await connection.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (FILE_LOCK, storage_key))


async def hold_entry(connection: psycopg.AsyncConnection, source_id: UUID) -> bool:
    """Hold the entry against its taking away until the caller's transaction ends - a conversion asked for
    of its file: taken away first, it is not there (False); asked first, the taking away waits for the
    conversion to stand and is refused (``job_open``). Without it a deletion beside the asking saw no pending
    conversion, and the file went with the conversion just asked."""
    cursor = await connection.execute("SELECT FROM source WHERE id = %s FOR KEY SHARE", (source_id,))
    return await cursor.fetchone() is not None


async def hold_entry_now(connection: psycopg.AsyncConnection, source_id: UUID) -> bool:
    """``hold_entry`` for one that does not wait (app/batches/beat.py): False too where another transaction
    is taking the entry or its file away just now."""
    cursor = await connection.execute(
        "SELECT FROM source WHERE id = %s FOR KEY SHARE SKIP LOCKED", (source_id,)
    )
    return await cursor.fetchone() is not None


async def drop_document(connection: psycopg.AsyncConnection, document_id: UUID) -> list[str] | None:
    """Take the document away with all it holds - its tree, runs, findings, units, gold samples cascade -
    and note the places of its runs' raw answers and of its exports; the places, None where there is no
    such document. Within the caller's transaction, which holds the tree's lock (app/db/editing.py
    guard_document) and saw no step of its interpretation open (app/pipeline/interpretation.py): no job of
    the document waits or runs, none is started meanwhile. Its entry, its conversion, its jobs and the
    ledger's bookings stay."""
    cursor = await connection.execute(_RUNS, (document_id,))
    places = [row[0] for row in await cursor.fetchall()] + [f"exports/{document_id}/"]
    await lock_concepts(connection)  # its proposals go too: a review of them goes first, or after
    cursor = await connection.execute("DELETE FROM document WHERE id = %s", (document_id,))
    if cursor.rowcount == 0:
        return None
    await connection.execute(_NOTE, (places,))
    return places


async def drop_source(connection: psycopg.AsyncConnection, source_id: UUID, entry: dict[str, Any]) -> None:
    """Take the entry away with how its file came, within the caller's transaction, which read ``entry``
    locked (app/db/source_queries.py get_source, ``for_update``); EntryHeld where it stays. Its file stays
    for ``drop_orphan_file``, in a transaction after: another entry may hold it."""
    if entry["owner_id"] is None:
        raise EntryHeld("seed_entry")
    await _not_in_use(connection, source_id, entry["file_id"])
    await connection.execute("DELETE FROM acquisition WHERE source_id = %s", (source_id,))
    await connection.execute("DELETE FROM source WHERE id = %s", (source_id,))
    await connection.execute(_NOTE_RECORDED, (entry["file_id"],))


async def take_file_off(
    connection: psycopg.AsyncConnection, source_id: UUID, file_id: UUID, status: RegisterStatus
) -> None:
    """Take the file off the entry, which has ``status`` then; EntryHeld where a document was made of it or
    a job of it is open. Within the caller's transaction, which read the entry locked: a conversion or a
    document asked for meanwhile waits, and finds no file. The file itself goes in the same transaction
    where no other entry holds it (``drop_orphan_file``); how it came stays on record. The rights judged by it
    go too - ``unklar`` again, without evidence and licence -, but ``geschuetzt`` stays."""
    await _not_in_use(connection, source_id, file_id)
    await connection.execute(_TAKE_OFF, (status, source_id))
    await drop_orphan_file(connection, file_id)


async def _not_in_use(connection: psycopg.AsyncConnection, source_id: UUID, file_id: UUID | None) -> None:
    """EntryHeld where documents were made of the entry, or its fetch or a conversion of its file is open."""
    cursor = await connection.execute("SELECT count(*) FROM document WHERE source_id = %s", (source_id,))
    found = await cursor.fetchone()
    if found and found[0]:
        raise EntryHeld("has_documents", count=int(found[0]))
    cursor = await connection.execute(_OPEN_JOB, {"file": file_id, "source": source_id})
    if (job := await cursor.fetchone()) is not None:  # a conversion's job may be gone: none to name
        raise EntryHeld("job_open", job_id=job[0])


async def drop_orphan_file(connection: psycopg.AsyncConnection, file_id: UUID) -> str | None:
    """Where no entry holds the file and no conversion of it waits: take its row away with its conversions
    (their blocks cascade; the pages they booked stay) and note its object; the object's key, else None.
    The row stays where a record of how it came names it.
    Within the caller's transaction, under the file's lock: an upload of the same bytes meanwhile either
    finds the row still there or writes it anew - and takes the note away."""
    cursor = await connection.execute("SELECT storage_key FROM source_file WHERE id = %s", (file_id,))
    if (found := await cursor.fetchone()) is None:
        return None
    await lock_file(connection, found[0])
    cursor = await connection.execute(_ORPHAN, (file_id,))
    if (orphan := await cursor.fetchone()) is None:
        return None
    key = str(orphan[0])
    await connection.execute("DELETE FROM conversion WHERE source_file_id = %s", (file_id,))
    await connection.execute(_DROP_ROW, (file_id,))
    await connection.execute(_NOTE, ([key],))
    return key


async def orphan_files(
    connection: psycopg.AsyncConnection, *, batch: int = 100, passing: Sequence[UUID] = ()
) -> list[UUID]:
    """Files no entry holds, as a request broken after taking its entry away leaves them; unlocked - each
    is looked at again under its lock (``drop_orphan_file``); but those ``passing`` names."""
    cursor = await connection.execute(_ORPHANS, (list(passing), batch))
    return [row[0] for row in await cursor.fetchall()]


async def held_files(connection: psycopg.AsyncConnection, keys: Sequence[str]) -> set[str]:
    """Those of the files' objects that are not to be emptied: an entry holds the file, a conversion of it
    waits, or its row is still to be taken away. A row only a record of how it came keeps holds nothing."""
    cursor = await connection.execute(_HELD, (list(keys),))
    return {row[0] for row in await cursor.fetchall()}
