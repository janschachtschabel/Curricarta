"""The documents of the first layer (plan M1 4.6): made from a register entry's finished
conversion, read by those who may see them - decided in SQL, by the rules of app/db/access.py.

A document is the account's that made it, and every editor's and admin's (``Reader.sees_all``): they read
and edit it. Published, it is every account's to read, and theirs alone to edit still. It is made of a
conversion of its entry's own file, by one who may read that entry's content, and its rights are the entry's
when it is made. Its regions are the vocabulary's, its document type one of its sector's profile - each chosen
only while active (app/vocab/lookup.py). Which roles may make documents at all is the API's to decide (plan M1
7.5).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.core.ids import new_id
from app.db.access import CONTENT_EDITABLE, DOCUMENT_EDITABLE, DOCUMENT_READABLE, WORDING, Level, content_open
from app.db.publications import WITHDRAWABLE
from app.db.source_queries import Reader
from app.db.sources import sector_by_notation
from app.domain.iris import draft_iri
from app.domain.l1 import ProfileProblem
from app.sources.register import EDUCATION_SECTORS
from app.vocab.lookup import REGIONS, profile_concepts

_COLUMNS = """
    d.id, d.source_id, d.conversion_id, d.owner_id, d.work_id, d.draft_iri, d.iri, d.revision, d.frozen_at,
    d.title, d.document_type_iri, d.sector_iri, d.regions, d.created_at, d.updated_at,
    d.copy_of, d.issuer, d.edition, d.mem_iri, d.mem_attribution, d.mem_licence, d.supersedes_id
"""
# besides, to a reader: how they stand to it, and where its file came from - an entry's address is its owner's
# to know, while it has one
TOLD = f"""{_COLUMNS}, {CONTENT_EDITABLE} AS may_edit, {WORDING} AS wording,
    (SELECT p.published_at FROM publication p WHERE p.document_id = d.id) AS published_at,
    EXISTS (SELECT FROM publication p JOIN source s ON s.id = d.source_id
        WHERE p.document_id = d.id AND {WITHDRAWABLE}) AS may_withdraw,
    (SELECT u.url FROM source u WHERE u.id = d.source_id AND (u.owner_id IS NULL OR {CONTENT_EDITABLE}))
        AS origin_url
"""  # noqa: S608 - fixed parts
_BY_ID = f"SELECT {_COLUMNS} FROM document d WHERE d.id = %(id)s"  # noqa: S608 - fixed parts
_TOLD_BY_ID = f"SELECT {TOLD} FROM document d WHERE d.id = %(id)s"  # noqa: S608 - fixed parts
_READABLE_BY_ID = f"{_TOLD_BY_ID} AND {DOCUMENT_READABLE}"
_EDITABLE_BY_ID = f"{_TOLD_BY_ID} AND {DOCUMENT_EDITABLE}"
_READABLE = f"""
SELECT {TOLD} FROM document d
WHERE {DOCUMENT_READABLE} AND (%(source)s::uuid IS NULL OR d.source_id = %(source)s)
    AND (%(work)s::uuid IS NULL OR d.work_id = %(work)s)
ORDER BY d.created_at DESC, d.id DESC LIMIT %(limit)s
"""  # noqa: S608 - fixed parts
_MADE_OF = f"""
SELECT {TOLD} FROM document d
WHERE d.owner_id = %(me)s AND d.source_id = %(source)s AND d.conversion_id = %(conversion)s
ORDER BY d.created_at DESC, d.id DESC
"""  # noqa: S608 - fixed parts
# The entry whose content the maker may read (app/db/access.py). Locked, so its rights and its conversion stay
# what the document takes from them
_ENTRY_RIGHTS = f"""
SELECT s.rights_status FROM source s JOIN conversion c ON c.source_file_id = s.file_id
WHERE s.id = %(source)s AND c.id = %(conversion)s AND c.status = 'done'
    AND {content_open("s")}
FOR SHARE OF s, c
"""  # noqa: S608 - fixed parts
_KNOWN_REGIONS = """
SELECT notation FROM vocab_concept WHERE scheme_iri = %s AND retired_in IS NULL AND notation = ANY(%s)
"""
_INSERT = """
INSERT INTO document (id, source_id, conversion_id, owner_id, draft_iri, sector_scheme, sector_iri, regions,
    rights_status)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


async def unknown_regions(connection: psycopg.AsyncConnection, regions: Sequence[str]) -> list[str]:
    """The notations among ``regions`` the region vocabulary holds no current concept of, sorted."""
    cursor = await connection.execute(_KNOWN_REGIONS, (REGIONS, list(regions)))
    return sorted(set(regions) - {row[0] for row in await cursor.fetchall()})


class DocumentError(Exception):
    """A document that cannot be made or changed as asked: its conversion, sector or id. ``code``
    says why it was not made, for an answer that never compares words: ``no_conversion``,
    ``unknown_sector`` or ``unknown_region``; None for a change."""

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class ProfileValueError(ValueError):
    """A value the document may not take: a profile value that is none of its profile's or under
    another core value, or a core value retired from the vocabularies."""

    def __init__(self, problem: ProfileProblem | Literal["retired"], value: str) -> None:
        super().__init__(f"{value}: {problem}")
        self.problem = problem
        self.value = value


@dataclass(frozen=True)
class Document:
    id: UUID
    source_id: UUID
    conversion_id: UUID
    owner_id: UUID
    work_id: UUID | None
    draft_iri: str
    iri: str | None
    revision: int
    frozen_at: datetime | None
    title: str | None
    document_type_iri: str | None
    sector_iri: str
    regions: tuple[str, ...]
    created_at: datetime
    updated_at: datetime
    copy_of: UUID | None  # the frozen revision a draft copy copies
    issuer: str | None
    edition: str | None
    mem_iri: str | None = None  # the MEM-Schule plan it was imported from (plan M2, E1)
    mem_attribution: str | None = None  # the plan's attribution and licence, as recorded at its import (E14)
    mem_licence: str | None = None
    supersedes_id: UUID | None = None  # the edition of its work it supersedes (plan M3a B2)
    # as it was read for somebody (``Reader``); read for a job it says nothing, and names nobody who may
    may_edit: bool = False  # and read its entry's content: is told all of it
    published_at: datetime | None = None  # to every account
    may_withdraw: bool = False  # published, and the reader's to take back (app/db/publications.py)
    wording: Level = "hidden"  # how much of its wording the reader is told
    origin_url: str | None = None  # its entry's address, where the reader may know it

    @property
    def published(self) -> bool:
        return self.published_at is not None


def document_of(row: dict[str, Any]) -> Document:
    """The document of a row of ``TOLD``."""
    return Document(**{**row, "regions": tuple(row["regions"])})


async def create_document(
    connection: psycopg.AsyncConnection,
    maker: Reader,
    *,
    source_id: UUID,
    conversion_id: UUID,
    sector: str,
    regions: Sequence[str] = (),
) -> Document:
    """A new document of ``maker``'s, of the entry's finished conversion, in the sector of this
    notation (``school``) and the regions of these notations (``DE-NW``).
    DocumentError where the conversion is none the maker may read, the sector or a region unknown."""
    document_id = new_id()
    regions = list(dict.fromkeys(regions))  # each once, in the order first given
    async with connection.transaction():
        cursor = await connection.execute(
            _ENTRY_RIGHTS,
            maker.binds() | {"source": source_id, "conversion": conversion_id},
        )
        entry = await cursor.fetchone()
        if entry is None:  # none, or none the maker may read: alike to the maker
            raise DocumentError("no finished conversion of this entry's file", "no_conversion")
        sector_iri = await sector_by_notation(connection, sector)
        if sector_iri is None:
            raise DocumentError(f"no sector {sector!r}", "unknown_sector")
        unknown = await unknown_regions(connection, regions)
        if unknown:
            raise DocumentError(f"no region {', '.join(unknown)}", "unknown_region")
        await connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'document')", (document_id,))
        await connection.execute(
            _INSERT,
            (
                document_id,
                source_id,
                conversion_id,
                maker.account_id,
                draft_iri(document_id),
                EDUCATION_SECTORS,
                sector_iri,
                regions,
                entry[0],
            ),
        )
        await connection.execute("INSERT INTO document_profile (document_id) VALUES (%s)", (document_id,))
        made = await get_document(connection, maker, document_id)
    assert made is not None  # noqa: S101 - written in this transaction
    return made


async def get_document(
    connection: psycopg.AsyncConnection, reader: Reader, document_id: UUID
) -> Document | None:
    """The document, if ``reader`` reads it."""
    return await _document(connection, _READABLE_BY_ID, document_id, reader)


async def get_editable_document(
    connection: psycopg.AsyncConnection, reader: Reader, document_id: UUID
) -> Document | None:
    """The document, if ``reader`` may edit it: none too where it is only theirs to read."""
    return await _document(connection, _EDITABLE_BY_ID, document_id, reader)


async def documents_of(
    connection: psycopg.AsyncConnection,
    reader: Reader,
    *,
    source_id: UUID | None = None,
    work_id: UUID | None = None,
    limit: int | None = 100,
) -> list[Document]:
    """The documents ``reader`` reads, of one entry where ``source_id`` names it, of one work where
    ``work_id`` does; the newest first, ``limit`` at most (None: all)."""
    params = reader.binds() | {"source": source_id, "work": work_id, "limit": limit}
    return await _documents(connection, _READABLE, params)


async def documents_made_of(
    connection: psycopg.AsyncConnection, maker: Reader, source_id: UUID, conversion_id: UUID
) -> list[Document]:
    """The documents of ``maker``'s own made of the entry's conversion, the newest first. Another
    entry of the same file shares the conversion, not its documents."""
    params = maker.binds() | {"source": source_id, "conversion": conversion_id}
    return await _documents(connection, _MADE_OF, params)


async def _documents(
    connection: psycopg.AsyncConnection, query: str, params: dict[str, Any]
) -> list[Document]:
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(query, params)
        rows = await cursor.fetchall()
    return [document_of(row) for row in rows]


async def document_for_job(connection: psycopg.AsyncConnection, document_id: UUID) -> Document | None:
    """The document, for a job that works on it: whom it may be started for is checked when it is
    started (plan M1 7.5), so the job reads it as it stands."""
    return await _document(connection, _BY_ID, document_id, None)


async def imported_document(
    connection: psycopg.AsyncConnection, conversion_id: UUID, mem_iri: str
) -> Document | None:
    """The document a conversion took a MEM plan into (app/api/mem.py) - one at most, the index
    ``document_mem_import`` holds to it; never a draft copy of it."""
    found = await _documents(
        connection,
        f"SELECT {_COLUMNS} FROM document d WHERE d.conversion_id = %(conversion)s"  # noqa: S608 - fixed parts
        " AND d.mem_iri = %(plan)s AND d.copy_of IS NULL",
        {"conversion": conversion_id, "plan": mem_iri},
    )
    return found[0] if found else None


async def set_document_type(connection: psycopg.AsyncConnection, document_id: UUID, type_iri: str) -> None:
    """Type the document with one of its sector's active document types; ProfileValueError for any
    other, DocumentError for a document that is none."""
    async with connection.transaction():
        cursor = await connection.execute(
            "SELECT s.notation FROM document d JOIN vocab_concept s ON s.iri = d.sector_iri"
            # no key changes: rows naming the document keep their key share meanwhile
            " WHERE d.id = %s FOR NO KEY UPDATE OF d",
            (document_id,),
        )
        found = await cursor.fetchone()
        if found is None:
            raise DocumentError(f"no document {document_id}")
        profile = await profile_concepts(connection, found[0])
        if profile is None or type_iri not in profile.document_types:
            raise ProfileValueError("not_in_profile", type_iri)
        await connection.execute(
            "UPDATE document SET document_type_iri = %s, updated_at = now() WHERE id = %s",
            (type_iri, document_id),
        )


async def _document(
    connection: psycopg.AsyncConnection, query: str, document_id: UUID, reader: Reader | None
) -> Document | None:
    params = {"id": document_id} | (reader.binds() if reader is not None else {})
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(query, params)
        row = await cursor.fetchone()
    return None if row is None else document_of(row)
