"""A document's interpretation read back (plan M3b B2; migration interpretation): its statements'
decompositions with their links, and the links of its nodes and statements.

It is never changed for what is edited beside it, so each row says how it stands now. ``stale``: it was read
from another text than there is. ``applies``: the statement or node it is of is not rejected, a
decomposition's statement is still of a kind decomposed, and a competency's still addresses learners - an
editor of a draft may change each after, and the row stays: a run adds none like it, and what leaves the
service leaves it out. A link names the concept that was chosen, merged
since or not: app/db/concepts.py, ``canonical``, says into what.

Who reads the document without editing it is told of it what an editor confirmed and what still holds
(``interpretation_shown``, app/db/access.py; neither ``stale`` nor no longer ``applies``), of what is shown of
the document, a link only to what is a confirmed concept by now, one of a decomposition only with it; the
words, where the document's wording is told.

A large document has thousands of rows, and making objects of them holds the event loop: ``interpreted`` takes
them from the driver and makes them ``BATCH`` at a time, the loop turning between. Who needs not all of them
at once keeps what it needs of each: the more is kept, the longer the garbage collector holds the loop too.
"""

import asyncio
from collections.abc import AsyncIterator, Collection
from dataclasses import dataclass, fields
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.access import SHOWN, interpretation_shown
from app.db.concept_links import LEARNERS, Holder, Relation
from app.db.decompositions import REJECTED
from app.db.source_queries import SERVICE, Reader
from app.domain.interpretation import DECOMPOSED_KINDS, Check
from app.domain.wording import text_hash

BATCH = 100  # rows, some 10 to 30 ms of work

# In one statement, so at one moment: a run may replace decompositions, with their links, beside the reading.
# A row is a decomposition with one of its links or none, or a link of a node or statement alone. A title's
# hash is made here (app/domain/wording.py), not in the database: ``titles`` and ``hashes`` are those of the
# nodes with links, for who is told no stale one
_READ = f"""
WITH RECURSIVE {SHOWN}, read AS (
    SELECT d.id, d.statement_id, d.position, CASE WHEN a.edits THEN d.text_hash END AS text_hash,
        CASE WHEN a.whole THEN d.action_text END AS action_text, d.operator_iri,
        CASE WHEN a.whole THEN d.object_text END AS object_text,
        CASE WHEN a.whole THEN d.condition_text END AS condition_text,
        CASE WHEN a.whole THEN d.quality_criterion END AS quality_criterion,
        CASE WHEN a.whole THEN d.development_qualifier END AS development_qualifier,
        d.autonomy_iri AS autonomy, d.knowledge_type_iri AS knowledge_type,
        d.competence_dimension_iri AS competence_dimension, d.checks,
        d.origin_iri AS origin, d.review_status_iri AS review_status, d.confidence, d.revision,
        d.text_hash <> s.text_hash AS stale,
        k.notation = ANY(%(kinds)s) AND s.review_status_iri <> %(rejected)s AS applies
    FROM decomposition d JOIN statement s ON s.id = d.statement_id
        JOIN vocab_concept k ON k.iri = s.statement_kind_iri CROSS JOIN asked a
        LEFT JOIN shown w ON w.id = s.id
    WHERE d.document_id = %(document)s AND (%(only)s::uuid[] IS NULL OR d.statement_id = ANY(%(only)s))
        AND (a.edits OR (
            {interpretation_shown("d")} AND d.text_hash = s.text_hash AND k.notation = ANY(%(kinds)s)
            AND w.id IS NOT NULL
        ))
), up (id, reached) AS (  -- what the linked concepts were merged into, for who is told confirmed ones alone
    SELECT DISTINCT l.concept_id, l.concept_id FROM concept_link l CROSS JOIN asked a
    WHERE l.document_id = %(document)s AND NOT a.edits
    UNION ALL
    SELECT up.id, c.merged_into_id FROM up JOIN concept c ON c.id = up.reached
    WHERE c.merged_into_id IS NOT NULL
), standing (id) AS (
    SELECT up.id FROM up JOIN concept c ON c.id = up.reached
    WHERE c.merged_into_id IS NULL AND {interpretation_shown("c")}
), title (id, hash) AS (
    SELECT * FROM unnest(%(titles)s::uuid[], %(hashes)s::text[])
), every_link AS (
    SELECT l.id AS link_id, l.node_id AS link_node, l.statement_id AS link_statement,
        l.decomposition_id AS link_decomposition, l.relation AS link_relation,
        l.concept_id AS link_concept_id, CASE WHEN a.whole THEN l.mention_text END AS link_mention_text,
        CASE WHEN a.edits THEN l.text_hash END AS link_text_hash, a.edits, l.origin_iri AS link_origin,
        l.rule_id AS link_rule_id, l.method_iri AS link_method, l.review_status_iri AS link_review_status,
        l.confidence AS link_confidence, l.candidate_rank AS link_candidate_rank, l.revision AS link_revision,
        CASE WHEN a.edits THEN n.original_title END AS title,
        CASE WHEN a.edits THEN s.text_hash END AS now,
        coalesce(n.review_status_iri, s.review_status_iri) <> %(rejected)s
            AND (l.decomposition_id IS NULL OR k.notation = ANY(%(kinds)s))
            AND (l.relation <> 'expresses' OR EXISTS (
                SELECT FROM statement_addressee a
                WHERE a.statement_id = s.id AND a.addressee_iri = %(learners)s
            )) AS link_applies
    FROM concept_link l LEFT JOIN node n ON n.id = l.node_id
        LEFT JOIN decomposition d ON d.id = l.decomposition_id
        LEFT JOIN statement s ON s.id = coalesce(l.statement_id, d.statement_id)
        LEFT JOIN vocab_concept k ON k.iri = s.statement_kind_iri
        LEFT JOIN title t ON t.id = l.node_id CROSS JOIN asked a
    WHERE l.document_id = %(document)s AND (
        %(only)s::uuid[] IS NULL OR s.id = ANY(%(only)s) OR l.node_id = %(node)s
    ) AND (a.edits OR (
        {interpretation_shown("l")} AND l.text_hash = coalesce(s.text_hash, t.hash)
        AND l.concept_id IN (SELECT id FROM standing)
        AND coalesce(l.node_id, l.statement_id, l.decomposition_id) IN (
            SELECT id FROM shown UNION ALL SELECT id FROM read
        )
    ))
), link AS (
    SELECT * FROM every_link WHERE edits OR link_applies
)
SELECT * FROM read FULL JOIN link ON link.link_decomposition = read.id
ORDER BY read.statement_id, read.position, link.link_id
"""  # noqa: S608 - fixed parts
_TITLES = f"""
WITH RECURSIVE {SHOWN}
SELECT n.id, n.original_title FROM node n CROSS JOIN asked a
WHERE n.document_id = %(document)s AND NOT a.edits AND n.original_title IS NOT NULL
    AND n.id IN (SELECT id FROM shown) AND (%(only)s::uuid[] IS NULL OR n.id = %(node)s)
    AND EXISTS (SELECT FROM concept_link l WHERE l.node_id = n.id)
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class LinkRow:
    id: UUID
    holder: Holder
    relation: Relation
    concept_id: UUID
    mention_text: str | None
    text_hash: str | None  # told to who edits the document, as a decomposition's
    origin: str
    rule_id: str | None
    method: str
    review_status: str
    confidence: Decimal | None
    candidate_rank: int | None
    revision: int
    stale: bool
    applies: bool


@dataclass(frozen=True)
class DecompositionRow:
    id: UUID
    statement_id: UUID
    position: int
    text_hash: str | None
    action_text: str | None  # none where the reader is not told the document's wording, as its other words
    operator_iri: str | None
    object_text: str | None
    condition_text: str | None
    quality_criterion: str | None
    development_qualifier: str | None
    autonomy: str | None
    knowledge_type: str | None
    competence_dimension: str | None
    checks: tuple[Check, ...]
    origin: str
    review_status: str
    confidence: Decimal | None
    revision: int
    stale: bool
    applies: bool
    links: tuple[LinkRow, ...]


_OF_DECOMPOSITION = [field.name for field in fields(DecompositionRow) if field.name != "links"]
_OF_LINK = [field.name for field in fields(LinkRow) if field.name not in ("holder", "stale")]


@dataclass(frozen=True)
class Interpretation:
    decompositions: tuple[DecompositionRow, ...]  # by statement, in their order there
    links: tuple[LinkRow, ...]  # of nodes and statements; a decomposition's are with it


async def in_batches[R](cursor: psycopg.AsyncCursor[R]) -> AsyncIterator[list[R]]:
    """The rows of the query ``cursor`` ran, ``BATCH`` at a time, the loop turning after each. The driver has
    them all since the query, but makes Python's values of those it is asked for alone."""
    while rows := await cursor.fetchmany(BATCH):
        yield rows
        await asyncio.sleep(0)


async def interpretation_of(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    reader: Reader = SERVICE,
    *,
    statement_ids: Collection[UUID] | None = None,
    node_id: UUID | None = None,
) -> Interpretation:
    """What was read of the document as ``reader`` is told it, or of ``statement_ids`` of it alone - then of
    its nodes the links of ``node_id`` alone."""
    decompositions: list[DecompositionRow] = []
    links: list[LinkRow] = []
    async for row in interpreted(
        connection, document_id, reader, statement_ids=statement_ids, node_id=node_id
    ):
        if isinstance(row, LinkRow):
            links.append(row)
        else:
            decompositions.append(row)
    return Interpretation(tuple(decompositions), tuple(links))


async def interpreted(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    reader: Reader = SERVICE,
    *,
    statement_ids: Collection[UUID] | None = None,
    node_id: UUID | None = None,
) -> AsyncIterator[DecompositionRow | LinkRow]:
    """``interpretation_of`` row by row: the decompositions, each with its links, then the links of nodes and
    statements."""
    asked = reader.binds() | {
        "document": document_id, "only": None if statement_ids is None else list(statement_ids),
        "kinds": list(DECOMPOSED_KINDS), "learners": LEARNERS, "rejected": REJECTED,
        "node": node_id, "titles": [], "hashes": [],
    }  # fmt: skip
    if not reader.sees_all:  # who sees all edits it
        titles = await (await connection.execute(_TITLES, asked)).fetchall()
        asked |= {"titles": [row[0] for row in titles], "hashes": [text_hash(row[1]) for row in titles]}
    read: dict[str, Any] | None = None  # the decomposition whose links are being read: they follow it
    links: list[LinkRow] = []
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_READ, asked)
        async for batch in in_batches(rows):
            for row in batch:
                if read is not None and row["id"] != read["id"]:
                    yield _decomposition(read, links)
                    read, links = None, []
                if row["id"] is None:  # sorted last
                    yield _link(row)
                    continue
                read = row
                if row["link_id"] is not None:
                    links.append(_link(row))
    if read is not None:
        yield _decomposition(read, links)


def _decomposition(row: dict[str, Any], links: list[LinkRow]) -> DecompositionRow:
    values = {name: row[name] for name in _OF_DECOMPOSITION} | {"checks": tuple(row["checks"])}
    return DecompositionRow(**values, links=tuple(links))


def _link(row: dict[str, Any]) -> LinkRow:
    now = row["now"]
    if (node := row["link_node"]) is not None:
        holder, now = Holder("node", node), None if row["title"] is None else text_hash(row["title"])
    elif (statement := row["link_statement"]) is not None:
        holder = Holder("statement", statement)
    else:
        holder = Holder("decomposition", row["link_decomposition"])
    values = {name: row[f"link_{name}"] for name in _OF_LINK}
    return LinkRow(**values, holder=holder, stale=now != row["link_text_hash"])
