"""The curricula the editors check, freeze and publish many at a time (plan M4 A2): the drafts X5 has checked
once, and what is frozen and not published, of an entry the reader may publish a document of
(app/db/publications.py) - no import from MEM-Schule, nor what hangs on another account's upload.

Each reading tells of all of them how far they are from their freeze (app/db/standing.py), then looks at the
part asked for, so that the total is that of the state asked. What they lack is proposed over all of them
too (app/domain/settling.py): the other draft of a new work may be on another page. The works and issuers
proposed are of documents the reader is shown here or could be; a work known by hidden documents alone is as
one that is not there. All of it is read of one moment, and nothing is written.
"""

import asyncio
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.access import DOCUMENT_EDITABLE
from app.db.facets import Facet, facets_told, read_together
from app.db.publications import entry_theirs
from app.db.source_queries import Reader
from app.db.standing import standings
from app.domain.settling import OF_THE_WORK, Draft, KnownWork, Proposal, Works, propose, settled
from app.domain.standing import LISTED, Listed, Missing, Standing, missing_of, state_of

_SEEN = f"(d.mem_iri IS NULL AND {entry_theirs('s')})"
_LISTED = f"""{DOCUMENT_EDITABLE} AND {_SEEN} AND d.id NOT IN (SELECT p.document_id FROM publication p)
    AND (d.frozen_at IS NOT NULL OR d.copy_of IS NOT NULL OR last.started_at IS NOT NULL)"""  # noqa: S608
_ROWS = """
SELECT d.id, d.source_id, d.title, d.regions, d.valid_from, d.issued, w.title AS work_title,
    (SELECT c.notation FROM vocab_concept c WHERE c.iri = d.sector_iri) AS sector, s.rights_status
FROM document d JOIN source s ON s.id = d.source_id LEFT JOIN work w ON w.id = d.work_id
WHERE d.id = ANY(%(documents)s) ORDER BY d.created_at DESC, d.id DESC
"""
_WORKS = f"""
SELECT w.id, w.title, w.region, w.short_title FROM work w
WHERE w.region = ANY(%(regions)s) AND (
    w.id NOT IN (SELECT d.work_id FROM document d WHERE d.work_id IS NOT NULL)
    OR w.id IN (SELECT d.work_id FROM document d JOIN source s ON s.id = d.source_id WHERE {_SEEN}))
ORDER BY w.title, w.id
"""  # noqa: S608 - fixed parts
# what the other documents of the same file say
_ISSUERS = f"""
SELECT asked.id, array_agg(DISTINCT d.issuer)
FROM document asked JOIN source own ON own.id = asked.source_id
    JOIN source s ON s.id = own.id OR s.file_id = own.file_id
    JOIN document d ON d.source_id = s.id AND d.id <> asked.id
WHERE asked.id = ANY(%(documents)s) AND d.issuer IS NOT NULL AND {_SEEN}
GROUP BY asked.id
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Told:
    """What a row says beside its standing."""

    id: UUID
    source_id: UUID
    title: str | None
    regions: list[str]
    valid_from: str | None
    issued: str | None
    work_title: str | None
    sector: str
    rights_status: str  # its entry's, as it is now


@dataclass(frozen=True)
class SettlingRow:
    told: Told
    standing: Standing
    state: Listed
    missing: tuple[Missing, ...]
    facets: list[Facet]
    proposal: Proposal | None  # None: it lacks nothing, or it carries its IRI, and with it all three


@dataclass(frozen=True)
class SettlingPage:
    rows: list[SettlingRow]
    total: int
    works: dict[UUID, KnownWork]  # the proposals name
    titles: dict[UUID, str | None]  # of the drafts they name


async def settling_page(
    connection: psycopg.AsyncConnection, reader: Reader, *, region: str | None, sector: str | None,
    state: Listed | None, limit: int, offset: int,
) -> SettlingPage:  # fmt: skip
    """The documents to settle that fit, the newest first, and how many there are."""
    async with connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        found = await standings(connection, _LISTED, reader.binds())
        rows = await _rows(connection, found)
        states: dict[UUID, Listed] = {
            each: now for each, standing in found.items() if (now := state_of(standing)) != "unread"
        }
        # one that is frozen, or a copy of one, has its IRI, and what that is made of stands
        lacking = {
            each: missing
            for each, standing in found.items()
            if each in states and standing.iri is None
            and (missing := missing_of(standing))
        }  # fmt: skip
        fitting = [
            row
            for row in rows
            if states.get(row.id) in ((state,) if state else LISTED)
            and (region is None or region in row.regions)
            and (sector is None or sector == row.sector)
        ]
        shown = fitting[offset : offset + limit]
        of_a_work = {each for each, missing in lacking.items() if OF_THE_WORK & set(missing)}
        read = await read_together(connection, of_a_work | {row.id for row in shown})
        works = await _works(connection, reader, rows, of_a_work)
        short_of_issuer = [each for each, missing in lacking.items() if "issuer" in missing]
        issuers = await _issuers(connection, reader, short_of_issuer)
    drafts = {
        row.id: (row, Draft(frozenset(lacking[row.id]), tuple(row.regions), row.title, row.valid_from,
                            row.issued, tuple(issuers.get(row.id, ()))))
        for row in rows
        if row.id in lacking
    }  # fmt: skip

    def told() -> tuple[dict[UUID, list[Facet]], dict[UUID, Proposal]]:
        facets, there = facets_told(read), Works(works)
        return facets, settled({
            each: propose(draft, [facet.facets for facet in facets.get(each, ())], there)
            for each, (_, draft) in drafts.items()
        })  # fmt: skip

    # beside the event loop: the rules over some thousand drafts take a while
    facets, proposals = await asyncio.to_thread(told)
    return SettlingPage(
        rows=[
            SettlingRow(row, found[row.id], states[row.id], missing_of(found[row.id]), facets[row.id],
                        proposals.get(row.id))
            for row in shown
        ],
        total=len(fitting), works={work.id: work for work in works},
        titles={each: row.title for each, (row, _) in drafts.items()},
    )  # fmt: skip


async def _rows(connection: psycopg.AsyncConnection, documents: Collection[UUID]) -> list[Told]:
    async with connection.cursor(row_factory=class_row(Told)) as cursor:
        await cursor.execute(_ROWS, {"documents": list(documents)})
        return await cursor.fetchall()


async def _works(
    connection: psycopg.AsyncConnection, reader: Reader, rows: Sequence[Told], drafts: set[UUID]
) -> list[KnownWork]:
    """The works of the countries of ``drafts``."""
    regions = sorted({region for row in rows if row.id in drafts for region in row.regions})
    async with connection.cursor(row_factory=class_row(KnownWork)) as cursor:
        await cursor.execute(_WORKS, reader.binds() | {"regions": regions})
        return await cursor.fetchall()


async def _issuers(
    connection: psycopg.AsyncConnection, reader: Reader, drafts: Sequence[UUID]
) -> dict[UUID, list[str]]:
    binds: dict[str, Any] = reader.binds() | {"documents": list(drafts)}
    return dict(await (await connection.execute(_ISSUERS, binds)).fetchall())
