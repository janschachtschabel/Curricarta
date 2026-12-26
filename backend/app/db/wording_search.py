"""The search in the wording of curricula (plan M4 A5, V7, V8): which sections of the documents a reader may
search hold every word of a term.

First the right, then the word. (1) The documents that may be searched, for this reader and at this moment:
what is on the map (view mapped_document), and the reader's own while its content is theirs
(``CONTENT_EDITABLE``); with each whether its wording is told them whole (``WORDING``). (2) Of these alone the
sections, by the primary key. (3) Only then the word: in the wording where it is told whole, else in the
titles. So the same rows are read whatever the word is, the numbers are complete, and neither an answer nor
the time it takes tells that a word stands where the reader may not read. There is no index of the words on
purpose: it would find what is hidden too.

(1) and (2) are two queries, so that no estimate of the planner's can turn their order round, and
``enable_seqscan`` is off for the second: with few rows, or statistics of a day when there were few, the
planner would else read the whole table for each document. All queries of a search read one snapshot: what is
withdrawn or closed while it runs is so for all of them or for none.

A word fits by its stem ("Übungen" finds "Übung"), the last word of the term from three signs on also as a
beginning, folded as a stem is ("Übun" finds "Übungen"). All words stand in one section, its title counted.
Own drafts have no stored words (app/db/section_words.py): those of the ones changed last are told as they
are searched, the others counted. How many, and how long a search may take: app/db/search_bounds.py.

The term is what a person typed: it is bound, never part of a query's text, and in no error raised here.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal
from uuid import UUID

import psycopg

from app.db.access import CONTENT_EDITABLE, WORDING, content_shown
from app.db.countries import countries_of
from app.db.outdated import LATER, ON_MAP, SUPERSEDED
from app.db.search_bounds import bounded, drafts_within
from app.db.section_words import APART, PASSAGES, as_searched, sections_of
from app.db.source_queries import Reader
from app.domain.subjects import subjects_under
from app.sources.register import EDUCATION_SECTORS

SECTIONS: Final = 3  # shown of a document
State = Literal["draft", "frozen", "published"]

_ONE_MOMENT = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
# compiling costs more than any of these queries (app/db/access.py, ``row_shown``)
_NO_JIT = "SET LOCAL jit = off"
_BY_THE_KEY = "SET LOCAL enable_seqscan = off"
# the term as a query, and any of its words, for what is shown; no row of words where it has none. The last
# word is letters and digits alone, so it can be quoted as it is
_TERM = f"""
WITH typed AS MATERIALIZED (SELECT {as_searched("%(term)s::text")} AS term),
parted AS MATERIALIZED (
    SELECT term, regexp_replace(term, '[[:alnum:]]+[^[:alnum:]]*$', '') AS before,
        translate(replace(lower(substring(term FROM '([[:alnum:]]+)[^[:alnum:]]*$')), 'ß', 'ss'),
            'äöü', 'aou') AS last
    FROM typed
), asked AS MATERIALIZED (
    SELECT plainto_tsquery('german', term) AS stems, CASE WHEN length(last) >= 3
        THEN plainto_tsquery('german', before) && (quote_literal(last) || ':*')::tsquery END AS begun
    FROM parted
)
SELECT q.query::text, replace(q.query::text, ' & ', ' | ') FROM (
    SELECT CASE WHEN begun IS NULL THEN stems ELSE stems || begun END AS query FROM asked
    WHERE numnode(stems) > 0
) q
"""  # noqa: S608 - fixed parts
_PERMITTED = f"""
WITH {ON_MAP}, candidate AS MATERIALIZED (
    SELECT m.id, true AS on_map FROM on_map m
    UNION ALL
    SELECT o.id, false FROM document o WHERE o.owner_id = %(me)s AND o.id NOT IN (SELECT m.id FROM on_map m)
)
SELECT d.id, d.title, told.regions, sector.notation, d.issuer, d.edition, d.revision,
    CASE WHEN d.frozen_at IS NULL THEN 'draft' WHEN p.document_id IS NULL THEN 'frozen' ELSE 'published' END,
    {SUPERSEDED}, later.revision, {WORDING} = 'full', coalesce(number.value = 0, false)
FROM candidate c JOIN document d ON d.id = c.id LEFT JOIN work w ON w.id = d.work_id {LATER}
    LEFT JOIN publication p ON p.document_id = d.id
    LEFT JOIN vocab_concept sector ON sector.iri = d.sector_iri
    LEFT JOIN document_measure number
        ON number.document_id = d.id AND number.measure = 'nodes' AND number.key = ''
    CROSS JOIN LATERAL (SELECT {countries_of("d", "w")} AS regions) told
WHERE (c.on_map OR {CONTENT_EDITABLE})
    AND (NOT %(mine)s OR d.owner_id = %(me)s)
    AND (%(sector)s::text IS NULL OR d.sector_iri IN (
        SELECT v.iri FROM vocab_concept v WHERE v.scheme_iri = %(sectors)s AND v.notation = %(sector)s))
    AND (%(region)s::text IS NULL OR %(region)s = ANY (told.regions))
    AND ((%(subjects)s::text[] IS NULL AND %(stage)s::text IS NULL) OR EXISTS (
        SELECT FROM specification_facet f WHERE f.document_id = d.id
            AND (%(subjects)s::text[] IS NULL OR f.subject_key = ANY (%(subjects)s))
            AND (%(stage)s::text IS NULL OR %(stage)s = ANY (f.stages))))
ORDER BY coalesce(d.edited_at, d.created_at) DESC, d.id DESC
"""  # noqa: S608 - fixed parts
# the sections of the documents asked for, with whether each holds the words: the rows are had first (OFFSET 0
# keeps the condition out of them), one document after the other
_SEARCHED = f"""
asked AS MATERIALIZED (SELECT %(query)s::tsquery AS query),
searched (document_id, node_id, in_title, found) AS MATERIALIZED (
    SELECT p.id, w.node_id, w.title_words @@ a.query,
        CASE WHEN p.whole THEN w.words ELSE w.title_words END @@ a.query
    FROM unnest(%(frozen)s::uuid[], %(whole)s::boolean[]) p (id, whole) CROSS JOIN LATERAL (
        SELECT s.node_id, s.title_words, s.words FROM section_words s WHERE s.document_id = p.id OFFSET 0
    ) w CROSS JOIN asked a
    UNION ALL
    SELECT w.document_id, w.node_id, w.title_words @@ a.query, w.words @@ a.query
    FROM ({sections_of("%(drafts)s::uuid[]")}) w CROSS JOIN asked a
)"""  # noqa: S608 - fixed parts
_FOUND = f"""
WITH {_SEARCHED}
SELECT document_id, count(*) FILTER (WHERE found), coalesce(bool_or(in_title), false)
FROM searched GROUP BY document_id
"""  # noqa: S608 - fixed parts
# signs no text holds in one spelling, so what they enclose is what was found
_FROM, _TO = "\x02", "\x03"
_MARKED = "'StartSel=\"' || chr(2) || '\", StopSel=\"' || chr(3) || '\""
# of a document's sections those a title of which is found, then the others, each as the document goes on;
# only of these the statements are looked at, and the passage that holds most of the words is cut
_SHOWN = f"""
WITH RECURSIVE {_SEARCHED}, words AS MATERIALIZED (SELECT %(any)s::tsquery AS any_of),
way (document_id, id, path) AS (
    SELECT n.document_id, n.id, ARRAY[n.position] FROM node n
    WHERE n.document_id = ANY(%(frozen)s::uuid[] || %(drafts)s::uuid[]) AND n.parent_id IS NULL
    UNION ALL
    SELECT n.document_id, n.id, up.path || n.position
    FROM way up JOIN node n ON n.document_id = up.document_id AND n.parent_id = up.id
), placed AS MATERIALIZED (
    SELECT f.document_id, f.node_id,
        row_number() OVER (PARTITION BY f.document_id ORDER BY f.in_title DESC, w.path) AS place
    FROM searched f JOIN way w ON w.id = f.node_id WHERE f.found
), chosen AS MATERIALIZED (SELECT * FROM placed WHERE place <= {SECTIONS})
SELECT c.document_id, c.node_id,
    ts_headline('german', {as_searched("section.title")}, q.any_of, {_MARKED}, HighlightAll=true'),
    cut.excerpt, NOT starts_with(best.text, cut.plain), right(best.text, length(cut.plain)) <> cut.plain
FROM chosen c CROSS JOIN words q CROSS JOIN LATERAL (
    SELECT n.original_title AS title FROM node n WHERE n.id = c.node_id OFFSET 0  -- a look-up for each
) section
LEFT JOIN LATERAL (
    SELECT t.text FROM statement s CROSS JOIN LATERAL {PASSAGES} AS passage (place, said)
        CROSS JOIN LATERAL (SELECT {as_searched("passage.said")} AS text) t
        CROSS JOIN LATERAL (SELECT to_tsvector('german', t.text) AS stems) v
    WHERE s.node_id = c.node_id AND {content_shown("s")} AND passage.said IS NOT NULL
        AND c.document_id = ANY(%(told_whole)s::uuid[]) AND v.stems @@ q.any_of
    ORDER BY ts_rank(v.stems, q.any_of) DESC, s.position, passage.place LIMIT 1
) best ON true
LEFT JOIN LATERAL (
    SELECT h.excerpt, translate(h.excerpt, chr(2) || chr(3), '') AS plain FROM (
        SELECT ts_headline('german', best.text, q.any_of, {_MARKED}, MaxWords=40, MinWords=20') AS excerpt
    ) h
) cut ON true
ORDER BY c.document_id, c.place
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class SearchFilters:
    sector: str | None = None  # a notation, "school"
    region: str | None = None  # a notation, "DE-NW": one of the document's own, or its work's
    # of one and the same curriculum (table specification_facet), a draft's once somebody set it by hand
    subject: str | None = None  # with the finer ones of its group
    stage: str | None = None
    mine: bool = False  # the reader's own alone


@dataclass(frozen=True)
class Piece:
    text: str
    hit: bool  # a word of the term


@dataclass(frozen=True)
class SectionHit:
    node_id: UUID
    title: tuple[Piece, ...] | None  # none where the document names none
    excerpt: tuple[Piece, ...] | None  # of its wording: none where the title alone was found, or is told


@dataclass(frozen=True)
class FoundDocument:
    id: UUID
    title: str | None
    regions: list[str]
    sector: str | None  # the notation
    issuer: str | None
    edition: str | None
    revision: int
    state: State
    superseded: bool  # by another edition
    newer_revision: int | None  # published after it
    whole: bool  # its wording was searched; else its titles alone
    sections: int  # that hold every word
    first: tuple[SectionHit, ...]  # SECTIONS of them at most


@dataclass(frozen=True)
class SearchPage:
    documents: list[FoundDocument]
    total: int
    # of the documents the reader may search and the filters leave
    searched_whole: int
    searched_titles: int
    not_searchable: int  # frozen by an image that wrote no words: until python -m app.db.map_rules ran
    drafts_left_out: int


class OnlyStopWords(Exception):
    """The term holds no word that is searched for."""


@dataclass(frozen=True)
class _Permitted:
    id: UUID
    title: str | None
    regions: list[str]
    sector: str | None
    issuer: str | None
    edition: str | None
    revision: int
    state: State
    superseded: bool
    newer_revision: int | None
    whole: bool
    empty: bool  # counted, and without a section


async def search_wording(
    connection: psycopg.AsyncConnection, reader: Reader, term: str, filters: SearchFilters, *,
    limit: int, offset: int,
) -> SearchPage:  # fmt: skip
    """The documents with a section that holds the ``term``, as above: first those of which a title does, then
    those with the most sections. OnlyStopWords where it holds no word, SearchTooLong if it takes too long."""
    async with bounded() as bound, connection.transaction():
        await connection.execute(_ONE_MOMENT)
        await connection.execute(_NO_JIT)
        await bound.hold(connection)
        cursor = await connection.execute(_TERM, {"term": term})
        asked = await cursor.fetchone()
        if asked is None:
            raise OnlyStopWords
        words = {"query": asked[0], "any": asked[1]}
        await bound.hold(connection)
        cursor = await connection.execute(_PERMITTED, reader.binds() | {
            "sector": filters.sector, "sectors": EDUCATION_SECTORS, "region": filters.region,
            "subjects": filters.subject and subjects_under(filters.subject), "stage": filters.stage,
            "mine": filters.mine,
        })  # fmt: skip
        permitted = [_Permitted(*row) for row in await cursor.fetchall()]
        drafts = [each for each in permitted if each.state == "draft"]
        frozen = [each for each in permitted if each.state != "draft"]
        await connection.execute(_BY_THE_KEY)
        await bound.hold(connection)
        read = await drafts_within(connection, drafts)
        await bound.hold(connection)
        cursor = await connection.execute(_FOUND, words | _of([*frozen, *read]))
        held = {document_id: (sections, named) for document_id, sections, named in await cursor.fetchall()}
        found = sorted(
            (each for each in permitted if held.get(each.id, (0, False))[0]),
            key=lambda one: (not held[one.id][1], -held[one.id][0], (one.title or "").casefold(), one.id),
        )
        page = found[offset : offset + limit]
        first: dict[UUID, list[SectionHit]] = {each.id: [] for each in page}
        if page:
            await bound.hold(connection)
            told = {"told_whole": [each.id for each in page if each.whole]}
            cursor = await connection.execute(_SHOWN, words | _of(page) | told)
            for document_id, node_id, title, excerpt, ahead, after in await cursor.fetchall():
                first[document_id].append(
                    SectionHit(node_id, _pieces(title), _pieces(excerpt, ahead=ahead, after=after))
                )
    unread = [each for each in frozen if each.id not in held and not each.empty]
    whole = sum(each.whole for each in frozen) - sum(each.whole for each in unread)
    return SearchPage(
        documents=[
            FoundDocument(
                id=each.id, title=each.title, regions=each.regions, sector=each.sector, issuer=each.issuer,
                edition=each.edition, revision=each.revision, state=each.state, superseded=each.superseded,
                newer_revision=each.newer_revision, whole=each.whole, sections=held[each.id][0],
                first=tuple(first[each.id]),
            )
            for each in page
        ],
        total=len(found), searched_whole=whole + len(read),
        searched_titles=len(frozen) - len(unread) - whole, not_searchable=len(unread),
        drafts_left_out=len(drafts) - len(read),
    )  # fmt: skip


def _of(documents: Sequence[_Permitted]) -> dict[str, Any]:
    """The documents as _SEARCHED asks for them."""
    frozen = [each for each in documents if each.state != "draft"]
    return {
        "frozen": [each.id for each in frozen], "whole": [each.whole for each in frozen],
        "drafts": [each.id for each in documents if each.state == "draft"],
    }  # fmt: skip


def _pieces(marked: str | None, *, ahead: bool = False, after: bool = False) -> tuple[Piece, ...] | None:
    """The text as pieces of what was found and what stands around it, with a mark where it was cut."""
    if marked is None:
        return None
    text = " ".join(marked.replace(APART, "").split())
    text = ("… " if ahead else "") + text + (" …" if after else "")
    parts = re.split(f"[{_FROM}{_TO}]", text)
    return tuple(Piece(part, bool(at % 2)) for at, part in enumerate(parts) if part)
