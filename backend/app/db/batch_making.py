"""A batch of sources as an editor makes it (plan M4v B4): each entry with the sector and the regions its
document is to have - its own, or those the editor names for all without -, refused before anything is
written where one could never be read. Runs in the caller's transaction."""

import hashlib
import json
from collections.abc import Sequence
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.core.ids import new_id
from app.db.documents import unknown_regions
from app.db.sources import sector_by_notation
from app.domain.batches import BATCH_ENDED
from app.vocab.lookup import REGIONS

MOST_OPEN = 3  # batches an account has open at once
_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"
_OPEN = "SELECT count(*) FROM batch WHERE account_id = %s AND state <> ALL(%s)"
# The entries, held against a deletion until the batch names them. An account's own entry is fetched once,
# when it is made (app/sources/fetch_start.py); a sector or a region no longer in force makes no document
_ENTRIES = """
SELECT s.id, s.file_id IS NOT NULL OR (s.owner_id IS NULL AND s.url IS NOT NULL) AS comes,
    (SELECT v.notation FROM vocab_concept v WHERE v.iri = s.sector_iri AND v.retired_in IS NULL) AS sector,
    (SELECT v.notation FROM vocab_concept v
        WHERE v.scheme_iri = %(regions)s AND v.notation = s.country AND v.retired_in IS NULL) AS region
FROM source s WHERE s.id = ANY(%(ids)s) ORDER BY s.id FOR KEY SHARE OF s
"""
_MADE = "SELECT id, request_digest FROM batch WHERE account_id = %s AND request_key = %s"
_BATCH = """
INSERT INTO batch (id, account_id, title, request_key, request_digest) VALUES (%s, %s, %s, %s, %s)
"""
_ITEM = "INSERT INTO batch_item (batch_id, position, source_id, sector, regions) VALUES (%s, %s, %s, %s, %s)"


class BatchRefused(Exception):
    """No batch is made: ``source_ids`` are the entries that stand in the way, where some do."""

    def __init__(
        self,
        code: Literal[
            "unknown_source",
            "no_way_to_fetch",
            "sector_missing",
            "unknown_sector",
            "unknown_region",
            "too_many_batches",
            "key_taken",
        ],
        source_ids: Sequence[UUID] = (),
    ) -> None:
        super().__init__(code)
        self.code, self.source_ids = code, list(source_ids)


async def make_batch(
    connection: psycopg.AsyncConnection,
    account_id: UUID,
    title: str,
    source_ids: Sequence[UUID],
    *,
    request_key: UUID,
    sector: str | None,
    regions: Sequence[str],
) -> tuple[UUID, bool]:
    """A batch of ``account_id``'s, an editor's, of these entries in their order, each once; its id, and
    whether it was made now. By a ``request_key`` of the account's that made one before, it is that one,
    whatever became of it, where the same was asked for; ``key_taken`` otherwise."""
    digest = _digest(title, source_ids, sector, regions)
    await _one_after_the_other(connection, account_id)  # a repeat sees what the first made
    cursor = await connection.execute(_MADE, (account_id, request_key))
    if (made := await cursor.fetchone()) is not None:
        if made[1] != digest:
            raise BatchRefused("key_taken")
        return made[0], False
    if not await take_place(connection, account_id):
        raise BatchRefused("too_many_batches")
    if sector is not None and await sector_by_notation(connection, sector) is None:
        raise BatchRefused("unknown_sector")
    if await unknown_regions(connection, regions):
        raise BatchRefused("unknown_region")
    entries = await _entries(connection, list(dict.fromkeys(source_ids)), sector)
    batch_id = new_id()
    await connection.execute(_BATCH, (batch_id, account_id, title, request_key, digest))
    everywhere = list(dict.fromkeys(regions))
    async with connection.cursor() as writing:
        await writing.executemany(
            _ITEM,
            [
                (
                    batch_id,
                    position,
                    entry["id"],
                    entry["sector"] or sector,
                    [entry["region"]] if entry["region"] else everywhere,
                )
                for position, entry in enumerate(entries, start=1)
            ],
        )
    return batch_id, True


def _digest(title: str, source_ids: Sequence[UUID], sector: str | None, regions: Sequence[str]) -> bytes:
    """What a request asks for, as it was sent."""
    asked = [title, [str(source_id) for source_id in source_ids], sector, list(regions)]
    return hashlib.sha256(json.dumps(asked).encode()).digest()


async def take_place(connection: psycopg.AsyncConnection, account_id: UUID) -> bool:
    """Whether the account may have one batch more open, made or opened again in the caller's transaction:
    one after the other, so that two at once do not both take the last place. A transaction that holds the
    row of a batch asks for this after it."""
    await _one_after_the_other(connection, account_id)
    cursor = await connection.execute(_OPEN, (account_id, list(BATCH_ENDED)))
    counted = await cursor.fetchone()
    return counted is None or counted[0] < MOST_OPEN


async def _one_after_the_other(connection: psycopg.AsyncConnection, account_id: UUID) -> None:
    await connection.execute(_LOCK, (f"batches:{account_id}",))


async def _entries(
    connection: psycopg.AsyncConnection, source_ids: list[UUID], sector: str | None
) -> list[dict[str, Any]]:
    """The entries in the order asked, each one that can be read; BatchRefused names those that cannot."""
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(_ENTRIES, {"ids": source_ids, "regions": REGIONS})
    found = {row["id"]: row for row in await cursor.fetchall()}
    if unknown := [source_id for source_id in source_ids if source_id not in found]:
        raise BatchRefused("unknown_source", unknown)
    entries = [found[source_id] for source_id in source_ids]
    if stuck := [entry["id"] for entry in entries if not entry["comes"]]:
        raise BatchRefused("no_way_to_fetch", stuck)
    if without := [entry["id"] for entry in entries if entry["sector"] is None and sector is None]:
        raise BatchRefused("sector_missing", without)
    return entries
