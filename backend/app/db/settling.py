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
from collections import Counter
from collections.abc import Collection, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import class_row, dict_row

from app.db.access import DOCUMENT_EDITABLE
from app.db.countries import countries_of
from app.db.editing import CV
from app.db.facets import Facet, as_written, facets_told, read_together
from app.db.other_editions import OtherEdition, other_editions
from app.db.publications import LISTS_DOCUMENT as _SEEN
from app.db.publications import LISTS_WORK
from app.db.runs import stage_iri
from app.db.source_queries import Reader
from app.db.standing import standings
from app.domain.settling import OF_THE_WORK, Draft, KnownWork, Proposal, Works, edition_of, propose, settled
from app.domain.standing import (
    LISTED,
    AtOdds,
    Listed,
    Missing,
    Standing,
    at_odds_of,
    missing_of,
    state_of,
)
from app.pipeline.extraction import CHECK_KIND, KEY

_LISTED = f"""{DOCUMENT_EDITABLE} AND {_SEEN} AND d.id NOT IN (SELECT p.document_id FROM publication p)
    AND (d.frozen_at IS NOT NULL OR d.copy_of IS NOT NULL OR last.started_at IS NOT NULL)"""  # noqa: S608
_ROWS = f"""
SELECT d.id, d.source_id, d.title, d.regions, {countries_of("d", "w")} AS countries, d.valid_from, d.issued,
    w.title AS work_title,
    (SELECT c.notation FROM vocab_concept c WHERE c.iri = d.sector_iri) AS sector, s.rights_status
FROM document d JOIN source s ON s.id = d.source_id LEFT JOIN work w ON w.id = d.work_id
WHERE d.id = ANY(%(documents)s) ORDER BY d.created_at DESC, d.id DESC
"""  # noqa: S608 - fixed parts
# each with what those of its documents say that the reader may see: an edition not set is the year their
# dates agree on
_WORKS = f"""
SELECT w.id, w.title, w.region, w.short_title,
    array(SELECT coalesce(d.edition, CASE
            WHEN coalesce(left(d.valid_from, 4), left(d.issued, 4))
                = coalesce(left(d.issued, 4), left(d.valid_from, 4))
            THEN left(coalesce(d.valid_from, d.issued), 4) END)
        FROM document d JOIN source s ON s.id = d.source_id WHERE d.work_id = w.id AND {_SEEN}) AS editions,
    array(SELECT said.text FROM document d JOIN source s ON s.id = d.source_id
        CROSS JOIN LATERAL (SELECT d.title UNION ALL SELECT unnest(ARRAY[p.title, p.field_text])
            FROM specification p WHERE p.document_id = d.id) said (text)
        WHERE d.work_id = w.id AND {_SEEN} AND said.text IS NOT NULL) AS titles
FROM work w
WHERE w.region = ANY(%(regions)s) AND {LISTS_WORK}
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


# of the rows shown alone: a list of thousands would count every statement of all of them. A check that ended
# its run of X5 did what it was for, whatever broke behind it
_PAST = """
SELECT d.id, p.withdrawn_at, coalesce(s.looked_at, 0) AS looked_at, coalesce(s.statements, 0) AS statements,
    CASE WHEN j.kind = %(check)s AND j.status IN ('failed', 'cancelled') AND NOT EXISTS (
        SELECT FROM extraction_run r WHERE r.document_id = d.id AND r.stage_iri = %(x5)s
            AND r.outcome = 'done' AND r.job_id = j.id
    ) THEN coalesce(CASE WHEN j.status = 'failed' THEN j.error ->> 'code' END, j.status) END AS check_failed,
    CASE WHEN d.frozen_at IS NOT NULL THEN (SELECT max(later.revision) FROM document later
        WHERE later.iri = d.iri AND later.frozen_at IS NOT NULL AND later.revision > d.revision
    ) END AS later_revision
FROM document d LEFT JOIN publication_withdrawn p ON p.document_id = d.id
    LEFT JOIN LATERAL (SELECT job.id, job.kind, job.status, job.error, job.finished_at FROM job
        WHERE job.unique_key = %(key)s || d.id ORDER BY job.created_at DESC, job.id DESC LIMIT 1) j ON true
    LEFT JOIN LATERAL (SELECT count(*) AS statements,
        count(*) FILTER (WHERE st.review_status_iri <> %(proposed)s) AS looked_at
        FROM statement st WHERE st.document_id = d.id) s ON true
WHERE d.id = ANY(%(documents)s)
"""


@dataclass(frozen=True)
class Told:
    """What a row says beside its standing."""

    id: UUID
    source_id: UUID
    title: str | None
    regions: list[str]  # that it names itself
    countries: list[str]  # that it is for (app/db/countries.py)
    valid_from: str | None
    issued: str | None
    work_title: str | None
    sector: str
    rights_status: str  # its entry's, as it is now


@dataclass(frozen=True)
class Past:
    """What became of a row's checks and publication, and how much of it a person has looked at."""

    check_failed: str | None  # why its last job failed, or "cancelled", where that was a check
    later_revision: int | None  # the last one frozen under its IRI after it
    withdrawn_at: datetime | None  # when its publication was taken back, the last time
    looked_at: int  # of its statements those the review has left "proposed" no more
    statements: int


@dataclass(frozen=True)
class SettlingRow:
    told: Told
    standing: Standing
    state: Listed
    missing: tuple[Missing, ...]
    at_odds: tuple[AtOdds, ...]
    facets: list[Facet]
    # None: it lacks nothing and is not at odds with its work, carries its IRI, and with it all three, or it
    # was not asked for
    proposal: Proposal | None
    past: Past
    other_editions: list[OtherEdition] | None  # that would count beside the draft; None: not asked, as above


@dataclass(frozen=True)
class SettlingPage:
    rows: list[SettlingRow]
    total: int
    counts: dict[Listed, int] | None  # by state, those of the region and sector; None for who follows some
    works: dict[UUID, KnownWork]  # the proposals name
    titles: dict[UUID, str | None]  # of the drafts they name


async def settling_page(
    connection: psycopg.AsyncConnection, reader: Reader, *, region: str | None, sector: str | None,
    state: Listed | None, limit: int, offset: int, proposals: bool = True,
    documents: AbstractSet[UUID] | None = None,
) -> SettlingPage:  # fmt: skip
    """The documents to settle that fit, the newest first, and how many there are, or those of ``documents``
    among them; without ``proposals`` as who only looks for a change of their states asks: nothing is
    reckoned over the whole list then, and of ``documents`` no other is read."""
    which, binds = _LISTED, reader.binds()
    if documents is not None and not proposals:
        which, binds = f"{_LISTED} AND d.id = ANY(%(asked)s)", binds | {"asked": list(documents)}
    async with connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        found = await standings(connection, which, binds)
        rows = await _rows(connection, found)
        states: dict[UUID, Listed] = {
            each: now for each, standing in found.items() if (now := state_of(standing)) != "unread"
        }
        at_odds = {
            row.id: at_odds_of(own.region, own.short_title, own.iri, row.regions)
            for row, own in ((row, found[row.id]) for row in rows)
            if row.id in states
        }
        # one that is frozen, or a copy of one, has its IRI, and what that is made of stands
        lacking = {
            each: missing
            for each, standing in found.items()
            if proposals and each in states and standing.iri is None
            and ((missing := missing_of(standing)) or at_odds[each])
        }  # fmt: skip
        of_any_state = [
            row
            for row in rows
            if row.id in states
            and (documents is None or row.id in documents)
            and (region is None or region in row.countries)
            and (sector is None or sector == row.sector)
        ]
        fitting = [row for row in of_any_state if state is None or states[row.id] == state]
        shown = fitting[offset : offset + limit]
        of_a_work = {each for each, missing in lacking.items() if at_odds[each] or OF_THE_WORK & set(missing)}
        read = await read_together(connection, of_a_work | {row.id for row in shown})
        works = await _works(connection, reader, rows, of_a_work)
        short_of_issuer = [each for each, missing in lacking.items() if "issuer" in missing]
        issuers = await _issuers(connection, reader, short_of_issuer)
        past = await _past(connection, [row.id for row in shown])
        of_works = {work for row in shown if (work := found[row.id].work_id) is not None}
        beside = await other_editions(connection, reader, of_works, states) if proposals else {}
    lacks = {row.id: row for row in rows if row.id in lacking}
    counted = Counter(states[row.id] for row in of_any_state)

    def told() -> tuple[dict[UUID, list[Facet]], dict[UUID, Proposal]]:
        facets, there = facets_told(read), Works(works)
        drafts = {
            each: replace(
                _draft(row, lacking[each], found[each], facets.get(each, ()), issuers.get(each, ())),
                elsewhere=bool(at_odds[each]),
            )
            for each, row in lacks.items()
        }
        proposed = {
            each: propose(draft, [facet.facets for facet in facets.get(each, ())], there)
            for each, draft in drafts.items()
        }
        own = {each: proposal for each, proposal in proposed.items() if not drafts[each].elsewhere}
        return facets, proposed | settled(own, {each: edition_of(drafts[each]) for each in own})

    # beside the event loop: the rules over some thousand drafts take a while
    facets, proposed = await asyncio.to_thread(told)
    return SettlingPage(
        rows=[
            SettlingRow(row, found[row.id], states[row.id], missing_of(found[row.id]), at_odds[row.id],
                        # of a frozen one what the map counts it by
                        as_written(facets[row.id]) if found[row.id].frozen else facets[row.id],
                        proposed.get(row.id), past[row.id], beside.get(row.id, []) if proposals else None)
            for row in shown
        ],
        total=len(fitting),
        counts={each: counted[each] for each in LISTED} if proposals and documents is None else None,
        works={work.id: work for work in works},
        titles={each: row.title for each, row in lacks.items()},
    )  # fmt: skip


def _draft(
    row: Told,
    missing: tuple[Missing, ...],
    standing: Standing,
    facets: Sequence[Facet],
    issuers: Sequence[str],
) -> Draft:
    titles = [row.title, *(said for each in facets for said in (each.known.title, each.known.field_text))]
    schools = [
        said
        for each in facets
        if each.facets.forms_basis != "human"  # a hand has settled which they are
        for said in (
            each.known.institution_text, *each.known.institutions,
            *(entry.school_form for entry in each.known.register),
        )
    ]  # fmt: skip
    return Draft(
        missing=frozenset(missing), regions=tuple(row.regions), title=row.title, valid_from=row.valid_from,
        issued=row.issued, issuers=tuple(issuers), edition=standing.edition, work_id=standing.work_id,
        titles=tuple(said for said in titles if said), schools=tuple(said for said in schools if said),
        times=tuple(each.known.time_text for each in facets if each.known.time_text),
    )  # fmt: skip


async def _past(connection: psycopg.AsyncConnection, documents: Sequence[UUID]) -> dict[UUID, Past]:
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(
            _PAST,
            {"documents": list(documents), "key": KEY, "check": CHECK_KIND, "x5": stage_iri("X5"),
             "proposed": CV + "rev_proposed"},
        )  # fmt: skip
        return {row.pop("id"): Past(**row) for row in await cursor.fetchall()}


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
