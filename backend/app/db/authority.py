"""Releases of authority data (plan M3c A1; migration authority): what Wikidata, GND, ESCO and KldB name,
and what Wikipedia says of an item (migration introductions), read from files and looked up here alone. A
release is written beside the active one and takes its place in one transaction (``replace_release``): whoever
reads through ``authority_source`` in one statement sees one of the two, whole. What it took the place of goes
afterwards, in short transactions (``drop_inactive``).

Nothing here says what an entry is called but the tables: the log has counts.
"""

import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from itertools import batched
from typing import Final, Literal, LiteralString
from uuid import UUID

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.rows import class_row

from app.core.ids import new_id
from app.db.concepts import KEY_LIMIT, LABEL_LIMIT
from app.domain.alignment import base_key
from app.domain.concepts import label_key
from app.domain.text import storable

log = logging.getLogger(__name__)

# What is searched, by name or words (app/db/authority_search.py). Wikipedia's articles are neither searched
# nor linked to: their introductions are read by the item they are of
Searched = Literal["wikidata", "gnd", "esco", "kldb"]
Source = Literal[Searched, "wikipedia"]
SearchedKind = Literal["item", "subject", "place", "skill", "occupation", "isco", "kldb"]
Kind = Literal[SearchedKind, "article"]
Row = tuple[object, ...]
# What a source's entries are; to ESCO's groups nothing is aligned (app/db/alignment_review.py)
KINDS: Final[dict[Source, tuple[Kind, ...]]] = {
    "wikidata": ("item",), "gnd": ("subject", "place"), "esco": ("skill", "occupation", "isco"),
    "kldb": ("kldb",), "wikipedia": ("article",),
}  # fmt: skip
BATCH: Final = 10_000  # entries held at a time: a connection copies into one table after the other

_ENTRIES: Final = "authority_entry (release_id, id, kind, label, description, code, same_as, ambiguous)"
_LABELS: Final = "authority_label (release_id, source, entry_id, label, label_key, base_key, role)"
_RELATIONS: Final = "authority_relation (release_id, from_id, to_id, rank)"
_COLUMNS: Final = "r.id, r.source, r.version, r.released_on, r.files_hash, r.entries, r.loaded_at"
_ACTIVE = f"""
SELECT {_COLUMNS} FROM authority_source s JOIN authority_release r ON r.id = s.active_release_id
WHERE s.source = %s
"""  # noqa: S608 - fixed parts
# A date's epoch is its midnight in UTC, whatever the session's time zone
_STATES = """
SELECT s.source, extract(epoch FROM r.released_on)::float8, s.last_outcome IS NOT DISTINCT FROM 'failed'
FROM authority_source s LEFT JOIN authority_release r ON r.id = s.active_release_id
"""
# The entries are counted as they are read: their number is known last, the release's row is needed first
_BEGIN = """
INSERT INTO authority_release (id, source, version, released_on, files_hash, entries)
VALUES (%s, %s, %s, %s, %s, 0)
"""
_FINISH = f"UPDATE authority_release r SET entries = %s WHERE r.id = %s RETURNING {_COLUMNS}"  # noqa: S608
_POINT = """
INSERT INTO authority_source (source, active_release_id, last_attempt_at, last_outcome)
VALUES (%s, %s, now(), 'loaded')
ON CONFLICT (source) DO UPDATE SET active_release_id = EXCLUDED.active_release_id,
    last_attempt_at = EXCLUDED.last_attempt_at, last_outcome = EXCLUDED.last_outcome
"""
_INACTIVE = """
SELECT r.id FROM authority_release r
WHERE r.source = %s AND NOT EXISTS (SELECT FROM authority_source s WHERE s.active_release_id = r.id)
LIMIT 1 FOR UPDATE OF r SKIP LOCKED
"""
# The entries last: a release dropped in part has no label that leads to no entry
_DROP: Final = tuple(
    f"DELETE FROM {table} WHERE ctid = ANY(ARRAY(SELECT ctid FROM {table} WHERE release_id = %s LIMIT %s))"  # noqa: S608 - fixed names
    for table in ("authority_label", "authority_relation", "authority_entry")
)


@dataclass(frozen=True)
class Entry:
    """What a source names; ``id`` is its QID, GND number, ESCO IRI, ISCO or KldB code, ``same_as`` the QID a
    GND record gives, ``ambiguous`` says that it is a disambiguation page. Of an article ``id`` is the QID it
    is about, ``label`` its title and ``description`` its introduction."""

    id: str
    kind: str
    label: str
    description: str | None
    code: str | None
    same_as: str | None
    ambiguous: bool
    alternatives: tuple[str, ...]


@dataclass(frozen=True)
class Relation:
    """The way from a KldB code to an ISCO one; ``rank`` 1 is the main one."""

    from_id: str
    to_id: str
    rank: int


@dataclass(frozen=True)
class Release:
    """One state of a source; ``released_on`` is the day its files were made, ``files_hash`` is of their
    checksums."""

    id: UUID
    source: Source
    version: str
    released_on: date
    files_hash: str
    entries: int
    loaded_at: datetime


async def active_release(connection: psycopg.AsyncConnection, source: Source) -> Release | None:
    """The release of ``source`` that is read; None before the first load."""
    async with connection.cursor(row_factory=class_row(Release)) as found:
        await found.execute(_ACTIVE, (source,))
        return await found.fetchone()


async def source_states(connection: psycopg.AsyncConnection) -> list[tuple[str, float | None, bool]]:
    """Each source a load was tried of: when its active release was made, in unix seconds - None before the
    first -, and whether the last load failed. A row a source, found by keys: cheap enough for a scrape."""
    cursor = await connection.execute(_STATES)
    return [(source, released, failed) for source, released, failed in await cursor.fetchall()]


async def replace_release(
    connection: psycopg.AsyncConnection, source: Source, version: str, released_on: date, files_hash: str,
    entries: Iterable[Entry], relations: Iterable[Relation],
) -> Release:  # fmt: skip
    """Write a release of ``source`` and make it the active one, in one transaction: until it commits, and
    where anything fails, the one before is read. ``entries`` is read as it is written, ``BATCH`` at a time.

    An article gets no label, as it is not searched. A label no key can be made of, or one the table does not
    take, is left out and counted in the log: its entry stays, with its other names. Anything else
    the tables refuse fails the whole release, and the reader of the files answers for it:

    - an id that comes twice, or a relation that does (UniqueViolation);
    - a text that is blank - None says that there is none - or past its limit, in signs: id and own label 500,
      description 10,000, code 100, version 200, a relation's ends 500; a ``kind`` the table does not list, a
      ``same_as`` that is no QID, a rank below 1 (CheckViolation);
    - a NUL or a lone surrogate in any text but an alternative (DataError, UnicodeEncodeError).

    Within a transaction of the caller's nothing is committed here: the caller may look at ``entries`` and
    roll back."""
    release = new_id()
    written = labels = left_out = 0
    async with connection.transaction():
        await connection.execute(_BEGIN, (release, source, version, released_on, files_hash))
        for batch in batched(entries, BATCH, strict=False):
            written += len(batch)
            await _copy(connection, _ENTRIES, (
                (release, each.id, each.kind, each.label, each.description, each.code, each.same_as,
                 each.ambiguous) for each in batch
            ))  # fmt: skip
            named = [name for each in batch for name in _names(each)]
            kept = [(release, source, *name) for name in named if name is not None]
            await _copy(connection, _LABELS, kept)
            labels += len(kept)
            left_out += len(named) - len(kept)
        related = await _copy(connection, _RELATIONS, (
            (release, each.from_id, each.to_id, each.rank) for each in relations
        ))  # fmt: skip
        async with connection.cursor(row_factory=class_row(Release)) as finished:
            await finished.execute(_FINISH, (written, release))
            made = await finished.fetchone()
        assert made is not None  # noqa: S101 - inserted above, in this transaction
        await connection.execute(_POINT, (source, release))
    committed = connection.info.transaction_status is TransactionStatus.IDLE
    log.info(
        "a release of %s %s: %d entries, %d labels, %d labels left out, %d relations",
        source, "committed" if committed else "not yet committed", written, labels, left_out, related,
    )  # fmt: skip
    return made


async def drop_inactive(connection: psycopg.AsyncConnection, source: Source, batch: int = 50_000) -> int:
    """Delete every release of ``source`` but the active one, at most ``batch`` of their rows a transaction;
    how many entries, labels and relations went. Broken off, it leaves releases nobody reads, in part, for the
    next call. One that another session is at is passed by. To be called outside a transaction: within one,
    all batches are that one, and what they took is locked until it ends."""
    dropped = 0
    while True:
        async with connection.transaction():
            # held until the batch is committed: the next statement sees what the holder before left
            found = await (await connection.execute(_INACTIVE, (source,))).fetchone()
            if found is None:
                return dropped
            left = batch
            for delete in _DROP:
                left -= (await connection.execute(delete, (found[0], left))).rowcount
                if left == 0:
                    break
            else:
                await connection.execute("DELETE FROM authority_release WHERE id = %s", found)
        dropped += batch - left


def _names(entry: Entry) -> Iterator[tuple[str, str, str, str, str] | None]:
    """The names of ``entry`` as rows of their table, None for each that is left out; an article has
    none."""
    if entry.kind == "article":
        return
    for role, label in (("pref", entry.label), *(("alt", other) for other in entry.alternatives)):
        keys = _keys(label)
        yield None if keys is None else (entry.id, label, *keys, role)


def _keys(label: str) -> tuple[str, str] | None:
    """The label's key and base key; None where it has none, or the table takes the label or a key of it no
    more."""
    if len(label) > LABEL_LIMIT:
        return None
    try:
        storable(label)
        keys = label_key(label), base_key(label)
    except ValueError:
        return None
    return keys if all(len(key.encode()) <= KEY_LIMIT for key in keys) else None


async def _copy(connection: psycopg.AsyncConnection, columns: LiteralString, rows: Iterable[Row]) -> int:
    """How many rows were written."""
    async with connection.cursor() as cursor:
        async with cursor.copy(f"COPY {columns} FROM STDIN") as copying:
            for row in rows:
                await copying.write_row(row)
        return cursor.rowcount
