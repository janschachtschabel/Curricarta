"""Reading the register (plan M1, 1.9): who sees which entry is decided here, in SQL.

An account sees its own entries and those of no account (seed, research) as metadata; editors and
admins see every entry. A search term is matched as written: its ``%`` and ``_`` are signs.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.access import Level, content_of_no_account, content_open

# The one rule of who sees an entry, in every query of the register
_VISIBLE = "(s.owner_id = %(me)s OR s.owner_id IS NULL OR %(all)s)"
_COLUMNS = """
    s.id, s.title, s.provenance, s.rights_status, s.source_type, s.register_status, s.country,
    s.sector_iri, s.url, s.license, s.rights_evidence, s.owner_id, s.created_at, s.updated_at,
    s.file_id, s.file_name, s.mime, f.size_bytes, f.sha256, f.storage_key
"""


@dataclass(frozen=True)
class Reader:
    account_id: UUID
    sees_all: bool  # editors and admins
    # THIRD_PARTY_VERBATIM: what others are told of a document's wording at most (app/db/access.py); who
    # leaves it out hides it
    verbatim: Level = "hidden"
    # THIRD_PARTY_MARKDOWN: whether accounts may read the content of an entry of no account; who leaves it out
    # keeps it closed
    opened: bool = False

    def binds(self) -> dict[str, Any]:
        """What the rules of who sees an entry, and of who reads or edits a document, ask of the reader."""
        return {
            "me": self.account_id, "all": self.sees_all, "verbatim": self.verbatim, "opened": self.opened,
        }  # fmt: skip


# the service itself, which is told all there is: for its exports, its jobs and its reports, never an answer
SERVICE: Final = Reader(UUID(int=0), sees_all=True, verbatim="full", opened=True)


def any_other(verbatim: Level) -> Reader:
    """Whoever has no right of their own to anything: what a file made for others is read as, so that it holds
    what all of them are told and nothing that the one who asks is told besides."""
    return Reader(UUID(int=0), sees_all=False, verbatim=verbatim)


@dataclass(frozen=True)
class Filters:
    status: str | None = None
    provenance: str | None = None
    country: str | None = None
    text: str | None = None
    candidates: bool = False  # only entries of no account still without their file: the seeds' candidates


@dataclass(frozen=True)
class Acquisition:
    method: str
    acquired_at: datetime
    chain: list[str]
    received_name: str | None


def like_pattern(text: str) -> str:
    """``text`` as a LIKE pattern that matches it anywhere, its wildcards escaped."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def list_sources(
    connection: psycopg.AsyncConnection, reader: Reader, filters: Filters, *, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    """A page of the entries ``reader`` sees, newest first, and how many there are in all."""
    where = [_VISIBLE]
    values: dict[str, Any] = reader.binds() | {"limit": limit, "offset": offset}
    if filters.status is not None:
        where.append("s.register_status = %(status)s")
        values["status"] = filters.status
    if filters.provenance is not None:
        where.append("s.provenance = %(provenance)s")
        values["provenance"] = filters.provenance
    if filters.country is not None:
        where.append("s.country = %(country)s")
        values["country"] = filters.country
    if filters.candidates:
        where.append("s.owner_id IS NULL AND s.file_id IS NULL")
    if filters.text:
        where.append("(s.title ILIKE %(pattern)s OR s.url ILIKE %(pattern)s)")
        values["pattern"] = like_pattern(filters.text)
    condition = " AND ".join(where)
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(
        f"SELECT {_COLUMNS} FROM source s LEFT JOIN source_file f ON f.id = s.file_id"  # noqa: S608 - fixed parts
        f" WHERE {condition} ORDER BY s.created_at DESC, s.id DESC LIMIT %(limit)s OFFSET %(offset)s",
        values,
    )
    entries = await cursor.fetchall()
    counted = await connection.execute(f"SELECT count(*) FROM source s WHERE {condition}", values)  # noqa: S608
    found = await counted.fetchone()
    return entries, int(found[0]) if found else 0


async def ownerless_source(
    connection: psycopg.AsyncConnection, source_id: UUID, *, verbatim: Level
) -> dict[str, Any] | None:
    """The entry, if it is of no account (seed, research) and its rights and ``verbatim``
    (THIRD_PARTY_VERBATIM) allow its wording to be told whole: what a visitor may get at most, where the
    caller lets visitors in at all."""
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(
        f"SELECT {_COLUMNS} FROM source s LEFT JOIN source_file f ON f.id = s.file_id"  # noqa: S608 - fixed parts
        f" WHERE s.id = %(id)s AND {content_of_no_account('s')}",
        {"id": source_id, "opened": True, "verbatim": verbatim},
    )
    return await cursor.fetchone()


async def get_source(
    connection: psycopg.AsyncConnection, reader: Reader, source_id: UUID, *, for_update: bool = False
) -> tuple[dict[str, Any], list[Acquisition]] | None:
    """The entry with how its file came, if ``reader`` sees it; ``content_open``: whether they may read its
    content too (app/db/access.py). ``for_update`` locks its row to
    the end of the caller's transaction: a change checked against the entry as read is then
    written to that entry, not to one another change wrote in between."""
    lock = " FOR UPDATE OF s" if for_update else ""
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(
        f"SELECT {_COLUMNS}, {content_open('s')} AS content_open"  # noqa: S608 - fixed parts
        f" FROM source s LEFT JOIN source_file f ON f.id = s.file_id"
        f" WHERE s.id = %(id)s AND {_VISIBLE}{lock}",
        reader.binds() | {"id": source_id},
    )
    entry = await cursor.fetchone()
    if entry is None:
        return None
    found = await connection.execute(
        "SELECT method, acquired_at, chain, received_name FROM acquisition"
        " WHERE source_id = %s ORDER BY acquired_at",
        (source_id,),
    )
    return entry, [Acquisition(*row) for row in await found.fetchall()]


async def seed_of(
    connection: psycopg.AsyncConnection, source_id: UUID
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """What a seed or research row said of the entry, and the access notes of its land, school
    form and subject (migrations 0008, 0009); nothing for an entry no dataset seeded. A note
    that names no school form or no subject holds for all of them in its land."""
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(
        "SELECT dataset, school_form, stage, subject_key, subject, grade_from, grade_to, binding,"
        " archive_url, archived_at, evidence FROM source_seed WHERE source_id = %s",
        (source_id,),
    )
    seed = await cursor.fetchone()
    if seed is None:
        return None, []
    await cursor.execute(
        "SELECT n.categories, n.text, n.url FROM access_note n"
        " JOIN source s ON s.id = %s JOIN source_seed x ON x.source_id = s.id"
        " WHERE n.country = s.country AND (n.school_form IS NULL OR n.school_form = x.school_form)"
        " AND (n.subject IS NULL OR n.subject = x.subject)"
        " ORDER BY n.text",
        (source_id,),
    )
    return seed, await cursor.fetchall()
