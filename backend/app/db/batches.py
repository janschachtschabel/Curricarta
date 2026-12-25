"""The sources of the batches (migration batch; plan M4v B2): what the beat reads of them, and each change of
a state (app/domain/batches.py says which may follow which); the batch itself is app/db/batch_state.py's.

These functions run in the beat's transaction, which holds the batch's row. After it come the rows of jobs,
never the other way round. An item's row is written with its entry held (app/db/deleting.py hold_entry) where
the transaction holds an entry at all: whoever takes the entry away holds it first and then empties
``source_id`` here.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal, get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.access import DOCUMENT_READABLE
from app.db.batch_state import Batch
from app.db.runs import stage_iri
from app.domain.batches import (
    ENDED,
    FILE_TAKEN_OFF,
    ITEM_NEXT,
    LOST,
    READS_IN_WINDOWS,
    ItemState,
    Seen,
)

_OPEN = "('queued', 'running')"
# The jobs of steps alone: what a source follows of someone else's has no job here
_JOBS_OPEN = f"""
SELECT count(*) FROM batch_item i JOIN job j ON j.id = i.job_id
WHERE i.job_id IS NOT NULL AND j.status IN {_OPEN}
"""  # noqa: S608 - fixed parts
_READ = (
    "(SELECT FROM extraction_run r WHERE r.document_id = {} AND r.stage_iri = %(x5)s AND r.outcome = 'done')"
)
_FITS = "coalesce(c.source_file_id = s.file_id, false)"
# A document read of the item's conversion, no import, that who started the batch may read
_ELSEWHERE = f"""(i.state IN ('converting', 'prepared') AND i.document_id IS NULL AND c.status = 'done'
        AND EXISTS (SELECT FROM document d WHERE d.conversion_id = c.id AND d.mem_iri IS NULL
            AND {DOCUMENT_READABLE} AND EXISTS {_READ.format("d.id")}
    ))"""
ITEMS = f"""
SELECT i.position, i.source_id, i.document_id, i.conversion_id, i.sector, i.regions, i.code, i.state,
    i.rests, s.url, s.file_id IS NOT NULL AS has_file,
    j.status AS job, j.error->>'code' AS job_code, i.job_id IS NULL AS follows,
    j.progress->'params'->>'host' AS refused_by,
    c.status AS conversion, c.error_code AS conversion_code, {_FITS} AS conversion_fits,
    k.status AS conversion_job, k.error->>'code' AS conversion_job_code,
    i.expected_tokens IS NOT NULL AS reckoned, i.document_id IS NOT NULL AS has_document,
    EXISTS {_READ.format("i.document_id")} AS document_read,
    EXISTS (SELECT FROM job o WHERE o.unique_key = 'extract.run:' || i.document_id AND o.status IN {_OPEN})
        AS document_busy,
    {_ELSEWHERE} AS document_elsewhere
FROM batch_item i
    LEFT JOIN source s ON s.id = i.source_id
    LEFT JOIN job j ON j.id = i.job_id
    LEFT JOIN conversion c ON c.id = i.conversion_id
    LEFT JOIN job k ON k.id = c.job_id AND c.status = 'pending'
WHERE i.batch_id = %(batch)s AND i.state <> ALL(%(ended)s)
"""  # noqa: S608 - fixed parts
# Those of whom there may be something new to see: not one whose own job is open, nor one that waits to be
# started, nor one converted or prepared that nothing happened to - a batch waiting for its release costs no
# more than that
_FOLLOWED = f"""{ITEMS} AND i.position > %(after)s AND coalesce(j.status NOT IN {_OPEN}, true) AND CASE
    WHEN %(cancelled)s OR (i.source_id IS NULL AND i.document_id IS NULL) THEN true
    WHEN i.state = 'waiting' THEN false
    WHEN i.state = 'prepared' AND i.document_id IS NULL THEN NOT {_FITS}
    WHEN i.state = 'prepared' THEN EXISTS {_READ.format("i.document_id")}
    WHEN i.state = 'converting' AND {_FITS} AND c.status = 'done' THEN {_ELSEWHERE}
    WHEN i.state = 'converting' AND {_FITS} AND c.status = 'pending'
        THEN coalesce(k.status NOT IN {_OPEN}, true)
    ELSE true END
ORDER BY i.position LIMIT %(limit)s
"""
_STARTABLE = f"""{ITEMS} AND i.state = 'waiting' AND i.source_id IS NOT NULL
    AND (s.file_id IS NOT NULL OR i.wait_until IS NULL OR i.wait_until <= now())
    AND (s.file_id IS NOT NULL) = %(file)s
"""
# Whom the host refused before goes first: it is asked for one source, and the others learn of its answer
_IN_TURN = "ORDER BY i.rests DESC, i.position LIMIT %(limit)s"
# Those whose conversion is there or under way: they need no job
_CONVERTED = f"""{_STARTABLE} AND EXISTS (
    SELECT FROM conversion t WHERE t.source_file_id = s.file_id AND t.engine = ANY(%(engines)s) AND (
        t.status = 'done'
        OR t.status = 'pending' AND EXISTS (SELECT FROM job o WHERE o.id = t.job_id AND o.status IN {_OPEN})
    )
)
"""  # noqa: S608 - fixed parts
_ONE = f"{ITEMS} AND i.position = %(position)s"
# What was reckoned is of the conversion the source stands on: it goes with it, and where it is reckoned anew.
# A document once made stays the source's
_MOVE = """
UPDATE batch_item SET state = %(state)s, code = %(code)s, job_id = %(job)s,
    wait_until = CASE WHEN %(rest)s::interval IS NOT NULL
        THEN greatest(%(until)s::timestamptz, now() + %(rest)s) END,
    rests = coalesce(%(rests)s::integer, rests), changed_at = now(),
    document_id = coalesce(%(document)s, document_id),
    conversion_id = CASE WHEN %(keep)s THEN conversion_id ELSE %(conversion)s END,
    expected_tokens = CASE WHEN %(figures)s THEN expected_tokens END,
    unfavourable_tokens = CASE WHEN %(figures)s THEN unfavourable_tokens END,
    room_tokens = CASE WHEN %(figures)s THEN room_tokens END,
    whole_tokens = CASE WHEN %(figures)s THEN whole_tokens END,
    price = CASE WHEN %(figures)s THEN price END,
    reckoned_for = CASE WHEN %(figures)s THEN reckoned_for END,
    reckoned_at = CASE WHEN %(figures)s THEN reckoned_at END
WHERE batch_id = %(batch)s AND position = %(position)s AND state = %(was)s
"""
_COUNTS = """
SELECT i.state, count(*) FROM batch b JOIN batch_item i ON i.batch_id = b.id
WHERE b.state NOT IN ('done', 'cancelled') GROUP BY i.state
"""


@dataclass(frozen=True)
class Item:
    position: int
    source_id: UUID | None
    url: str | None  # its entry's
    rests: int  # refusals by a host that served nobody between them
    refused_by: str | None  # the host its fetch met at rest: its entry's, or one a redirect led to
    document_id: UUID | None
    conversion_id: UUID | None
    sector: str
    regions: tuple[str, ...]
    seen: Seen


async def jobs_open(connection: psycopg.AsyncConnection) -> int:
    """How many jobs of all batches together wait or run: counted under the instance's beat."""
    cursor = await connection.execute(_JOBS_OPEN)
    found = await cursor.fetchone()
    return int(found[0]) if found else 0


async def followed(
    connection: psycopg.AsyncConnection, batch: Batch, *, after: int, limit: int
) -> list[Item]:
    """A page, by position, of the sources something may have become of."""
    return await items_of(connection, _FOLLOWED, batch, after=after, limit=limit)


async def startable(
    connection: psycopg.AsyncConnection, batch: Batch, *, file: bool, limit: int
) -> list[Item]:
    """The first sources that wait for nothing but their start: those whose ``file`` is there, or those whose
    is not and whose host may be asked."""
    return await items_of(connection, _STARTABLE + _IN_TURN, batch, file=file, limit=limit)


async def converted(
    connection: psycopg.AsyncConnection, batch: Batch, engines: Sequence[str], *, limit: int
) -> list[Item]:
    """The first waiting sources whose conversion by one of ``engines`` is there or under way."""
    values = {"file": True, "engines": list(engines), "limit": limit}
    return await items_of(connection, _CONVERTED + _IN_TURN, batch, **values)


async def item_at(connection: psycopg.AsyncConnection, batch: Batch, position: int) -> Item | None:
    """The source as it is now; None where it is at its end."""
    found = await items_of(connection, _ONE, batch, position=position)
    return found[0] if found else None


async def items_of(
    connection: psycopg.AsyncConnection, query: str, batch: Batch, **values: Any
) -> list[Item]:
    """What ``query`` finds of the batch's sources not at their end: ``ITEMS`` and a condition more."""
    cancelled = batch.state == "cancelled"
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(
        query,
        {
            "batch": batch.id,
            "ended": list(ENDED),
            "x5": stage_iri("X5"),
            "cancelled": cancelled,
            # the documents who started the batch may read, an editor (app/db/access.py)
            "me": batch.account_id,
            "all": True,
            **values,
        },
    )
    return [
        Item(
            row["position"],
            row["source_id"],
            row["url"],
            row["rests"],
            row["refused_by"],
            row["document_id"],
            row["conversion_id"],
            row["sector"],
            tuple(row["regions"]),
            _seen(row, cancelled),
        )
        for row in await cursor.fetchall()
    ]


def _seen(row: Mapping[str, Any], cancelled: bool) -> Seen:
    conversion, code = _conversion(row)
    return Seen(
        state=row["state"],
        batch_cancelled=cancelled,
        has_source=row["source_id"] is not None,
        has_file=row["has_file"],
        job="open" if row["job"] in ("queued", "running") else row["job"],
        job_code=row["job_code"],
        follows=row["follows"],
        conversion=conversion,
        conversion_code=code,
        conversion_fits=row["conversion_fits"],
        reckoned=row["reckoned"],
        in_windows=row["code"] == READS_IN_WINDOWS,
        document_elsewhere=row["document_elsewhere"],
        has_document=row["has_document"],
        document_read=row["document_read"],
        document_busy=row["document_busy"],
    )


def _conversion(row: Mapping[str, Any]) -> tuple[Literal["pending", "done", "failed"] | None, str | None]:
    """The conversion's state and code; one still pending whose job ended without it failed, as its page
    shows it (app/db/conversions.py conversion_for) - and one whose job is gone, which would wait for good."""
    if row["conversion"] != "pending" or row["conversion_job"] in ("queued", "running"):
        return row["conversion"], row["conversion_code"]
    if row["conversion_job"] == "failed":
        return "failed", row["conversion_job_code"] or LOST
    return "failed", "cancelled" if row["conversion_job"] == "cancelled" else LOST


async def move(
    connection: psycopg.AsyncConnection,
    batch: Batch,
    position: int,
    was: ItemState,
    state: ItemState,
    *,
    code: str | None = None,
    job_id: UUID | None = None,
    conversion_id: UUID | None = None,
    document_id: UUID | None = None,
    rest: timedelta | None = None,
    until: datetime | None = None,
    rests: int | None = None,
) -> None:
    """The source goes from ``was`` to ``state``, which must follow it: with the job of its new step,
    where that has one, the conversion it stands on from "converting" on, and the document made for it.
    It waits ``until`` its host may be asked, for ``rest`` at the least; ``rests`` is their new
    count."""
    if state not in ITEM_NEXT[was]:
        raise ValueError(f"no source of a batch goes from {was!r} to {state!r}")
    keep = state not in ("waiting", "converting") and code != FILE_TAKEN_OFF
    await connection.execute(
        _MOVE,
        {
            "batch": batch.id,
            "position": position,
            "was": was,
            "state": state,
            "code": code,
            "job": job_id,
            "until": until,
            "rest": rest,
            "rests": rests,
            "conversion": conversion_id,
            "document": document_id,
            "keep": keep,
            "figures": keep and state != "reckoning",
        },
    )


async def item_counts(connection: psycopg.AsyncConnection) -> dict[str, int]:
    """The sources of the batches neither done nor cancelled, by state, each state named."""
    cursor = await connection.execute(_COUNTS)
    return dict.fromkeys(get_args(ItemState), 0) | {state: count for state, count in await cursor.fetchall()}
