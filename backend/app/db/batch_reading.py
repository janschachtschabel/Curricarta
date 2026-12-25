"""The batches as their page shows them (plan M4v B4): whose they are is decided here, in SQL - an account's
own, an admin's all -, and what of a source's document its reader may see by the rule of app/db/access.py."""

from collections.abc import Sequence
from typing import Any, get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.access import DOCUMENT_READABLE
from app.db.batch_budget import RESERVED_OF, SPENT_OF
from app.db.batch_state import Batch, held_batch
from app.db.runs import stage_iri
from app.db.source_queries import Reader
from app.domain.batches import ENDED, ItemState

_MINE = "(b.account_id = %(me)s OR %(every)s)"
_BATCH = f"""
SELECT b.id, b.account_id, b.title, b.state, b.held_code, b.created_at, b.cap_tokens,
    {SPENT_OF}::bigint AS spent, {RESERVED_OF}::bigint AS reserved,
    (SELECT jsonb_object_agg(c.state, c.count) FROM (
        SELECT i.state, count(*) FROM batch_item i WHERE i.batch_id = b.id GROUP BY i.state) c) AS counts
FROM"""  # noqa: S608 - fixed parts
_ONE = f"{_BATCH} batch b WHERE {_MINE} AND b.id = %(batch)s"
# The page first, then the sums of its batches alone
_PAGE = f"""{_BATCH} (
    SELECT * FROM batch b WHERE {_MINE} ORDER BY b.created_at DESC, b.id DESC
    LIMIT %(limit)s OFFSET %(offset)s
) b ORDER BY b.created_at DESC, b.id DESC"""  # noqa: S608 - fixed parts
_COUNT = f"SELECT count(*) FROM batch b WHERE {_MINE}"  # noqa: S608 - fixed parts
_HELD = f"SELECT b.id FROM batch b WHERE b.id = %(batch)s AND {_MINE}"  # noqa: S608 - fixed parts
_OF_STATE = "i.batch_id = %(batch)s AND (%(state)s::text IS NULL OR i.state = %(state)s)"
_STAGE_DONE = (
    "(SELECT FROM extraction_run r WHERE r.document_id = d.id AND r.stage_iri = '{}' AND r.outcome = 'done')"
)
# The document read in part of the conversion an item ``i`` is to read, which is to have one of its own: that
# one's units are paid for again. One the reader may read goes before
_BEGUN = f"""
SELECT CASE WHEN {DOCUMENT_READABLE} THEN d.id END AS document_id, 'begun_before' AS note
FROM document d WHERE d.conversion_id = i.conversion_id AND d.mem_iri IS NULL
    AND EXISTS {_STAGE_DONE.format(stage_iri("X2"))} AND NOT EXISTS {_STAGE_DONE.format(stage_iri("X5"))}
ORDER BY {DOCUMENT_READABLE} DESC, d.id DESC LIMIT 1
"""  # noqa: S608 - fixed parts
# A job retention took is no link any more
_ITEMS = f"""
SELECT i.position, i.state, i.code, i.wait_until, i.sector, i.regions, i.source_id, s.title AS source_title,
    d.id AS document_id, j.id AS job_id, i.expected_tokens, i.unfavourable_tokens, i.changed_at,
    h.note, h.document_id AS begun_document_id
FROM batch_item i LEFT JOIN source s ON s.id = i.source_id
    LEFT JOIN document d ON d.id = i.document_id AND {DOCUMENT_READABLE}
    LEFT JOIN job j ON j.id = i.job_id
    LEFT JOIN LATERAL ({_BEGUN}) h ON i.document_id IS NULL AND i.state <> ALL(%(ended)s)
WHERE {_OF_STATE} ORDER BY i.position LIMIT %(limit)s OFFSET %(offset)s
"""  # noqa: S608 - fixed parts
_ITEM_COUNT = f"SELECT count(*) FROM batch_item i WHERE {_OF_STATE}"  # noqa: S608 - fixed parts
# What a retry takes up (app/db/batch_state.py), and what is being read
_FAILED = """
SELECT count(*) FILTER (WHERE state = 'extracting'),
    count(*) FILTER (WHERE state = 'failed' AND (source_id IS NOT NULL OR document_id IS NOT NULL))
FROM batch_item WHERE batch_id = %s
"""


async def batches_of(
    connection: psycopg.AsyncConnection, account_id: UUID, *, every: bool, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    """A page of the account's batches - of ``every`` account's -, the newest first, and how many there
    are."""
    values = {"me": account_id, "every": every, "limit": limit, "offset": offset}
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(_PAGE, values)
    rows = [_counted(row) for row in await cursor.fetchall()]
    counted = await (await connection.execute(_COUNT, values)).fetchone()
    return rows, int(counted[0]) if counted else 0


async def batch_of(
    connection: psycopg.AsyncConnection, batch_id: UUID, account_id: UUID, *, every: bool
) -> dict[str, Any] | None:
    """The batch, where it is the account's, or whosever with ``every``."""
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(_ONE, {"batch": batch_id, "me": account_id, "every": every})
    found = await cursor.fetchone()
    return None if found is None else _counted(found)


async def hold_batch_of(
    connection: psycopg.AsyncConnection, batch_id: UUID, account_id: UUID, *, every: bool
) -> Batch | None:
    """The same with its row held to the end of the caller's transaction, as it is once it is held."""
    cursor = await connection.execute(_HELD, {"batch": batch_id, "me": account_id, "every": every})
    return None if await cursor.fetchone() is None else await held_batch(connection, batch_id)


async def items_shown(
    connection: psycopg.AsyncConnection,
    reader: Reader,
    batch_id: UUID,
    *,
    state: ItemState | None,
    limit: int,
    offset: int,
) -> tuple[Sequence[dict[str, Any]], int]:
    """A page of the batch's sources by position - those in ``state`` alone, where one is named - as
    ``reader``, an editor, sees them, and how many there are."""
    values = reader.binds() | {"batch": batch_id, "state": state, "limit": limit, "offset": offset}
    values["ended"] = list(ENDED)
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(_ITEMS, values)
    rows = await cursor.fetchall()
    counted = await (await connection.execute(_ITEM_COUNT, values)).fetchone()
    return rows, int(counted[0]) if counted else 0


async def to_retry(connection: psycopg.AsyncConnection, batch_id: UUID) -> tuple[int, int]:
    """How many of the batch's sources are being read, and how many a retry would take up."""
    cursor = await connection.execute(_FAILED, (batch_id,))
    found = await cursor.fetchone()
    assert found is not None  # noqa: S101 - an aggregate always has its row
    return found[0], found[1]


def _counted(row: dict[str, Any]) -> dict[str, Any]:
    return row | {"counts": dict.fromkeys(get_args(ItemState), 0) | (row["counts"] or {})}
