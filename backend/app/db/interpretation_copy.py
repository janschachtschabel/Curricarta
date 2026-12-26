"""A draft copy's interpretation, taken over from the frozen revisions it goes back to (plan M3b B2, V15;
migration interpretation): the copy itself takes none (app/db/draft_copy.py), as it is no row of the document,
and the frozen one may be interpreted after it was copied. So N1 begins with it, and asks for the rest alone.

Statements and nodes are one where their IRI is. A statement not decomposed in the copy yet takes the
decompositions of the wording it has, a node or statement without a link there the links of its title or
wording, with their origin, review status and revision, and no run: each of the nearest revision that has any
for it, as one between may have been frozen without N1. A node's contents and its areas are looked at apart: a
copy linked before there were areas still takes what was decided on them. What the copy's editors changed
takes nothing: another wording, title or kind, a statement or node rejected, a competency where learners are
no longer addressed.

A copy keeps the owner and the entry of what it copies (app/db/draft_copy.py), so whoever reads it reads every
revision it goes back to. The way back ends all the same at a document of another owner or entry: what it
says, and the labels proposed in it, would reach readers who may not read it.

A concept proposed in a frozen revision is that document's, and the copy may not name it: it is proposed in
the copy (app/db/concept_copy.py) with its other labels - its definition and what is broader stay behind -, or
named by the concept the editors merged it into, or its label. So are those the editors rejected, linked or
not, lest they are proposed again - once, and none beside a concept confirmed since, or one a nearer revision
has, of the same label, or of the same operator and content.

A specification whose field and title read the same takes its links to occupations (app/db/occupations.py) the
same way; the occupations themselves are everyone's.
"""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.core.ids import new_id
from app.db.concept_copy import own_concepts
from app.db.concept_links import LEARNERS
from app.db.concepts import lock_concepts
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.nodes import lock_tree
from app.domain.interpretation import DECOMPOSED_KINDS
from app.domain.wording import text_hash

# The revisions the copy goes back to, the nearest first
_BACK = """
WITH RECURSIVE back (id, copy_of, owner_id, source_id, depth) AS (
    SELECT id, copy_of, owner_id, source_id, 0 FROM document WHERE id = %s
    UNION ALL
    SELECT d.id, d.copy_of, d.owner_id, d.source_id, b.depth + 1
    FROM back b JOIN document d ON d.id = b.copy_of AND d.owner_id = b.owner_id AND d.source_id = b.source_id
)
SELECT id FROM back WHERE depth > 0 ORDER BY depth
"""
# The two are matched here, not by a join: in tables not analyzed yet the planner compared every decomposition
# with every statement of the copy, 5 to 10 s for 3,000
_OPEN = """
SELECT t.iri, t.text_hash, t.id FROM statement t JOIN vocab_concept k ON k.iri = t.statement_kind_iri
WHERE t.document_id = %(copy)s AND t.iri IS NOT NULL AND k.notation = ANY(%(kinds)s)
    AND t.review_status_iri <> %(rejected)s
    AND NOT EXISTS (SELECT FROM decomposition own WHERE own.statement_id = t.id)
"""
_OFFERED = """
SELECT s.iri, d.text_hash, d.id FROM decomposition d JOIN statement s ON s.id = d.statement_id
WHERE d.document_id = %(source)s
"""
_DECOMPOSITION = """
INSERT INTO decomposition (id, document_id, statement_id, position, text_hash, action_text, operator_iri,
    object_text, condition_text, quality_criterion, development_qualifier, autonomy_scheme, autonomy_iri,
    knowledge_type_scheme, knowledge_type_iri, competence_dimension_iri, checks, origin_scheme, origin_iri,
    review_status_scheme, review_status_iri, confidence, revision, created_at, updated_at)
SELECT t.new, %(copy)s, t.statement, position, text_hash, action_text, operator_iri,
    object_text, condition_text, quality_criterion, development_qualifier, autonomy_scheme, autonomy_iri,
    knowledge_type_scheme, knowledge_type_iri, competence_dimension_iri, checks, origin_scheme, origin_iri,
    review_status_scheme, review_status_iri, confidence, revision, created_at, updated_at
FROM decomposition JOIN unnest(%(new)s::uuid[], %(old)s::uuid[], %(statement)s::uuid[])
    AS t (new, old, statement) ON decomposition.id = t.old
"""
# The links with what holds them in the copy - a decomposition's by the one it was taken over as -, those a
# person decided on first: of two whose concepts were merged one stays
_LINKS = """
SELECT l.id, l.decomposition_id, tn.id AS node, tn.original_title AS title, ts.id AS statement, l.relation,
    l.concept_id, l.text_hash
FROM concept_link l
    LEFT JOIN node n ON n.id = l.node_id
    LEFT JOIN node tn ON tn.document_id = %(copy)s AND tn.iri = n.iri
        AND tn.review_status_iri <> %(rejected)s
        AND NOT EXISTS (
            SELECT FROM concept_link own WHERE own.node_id = tn.id AND own.relation = l.relation
        )
    LEFT JOIN decomposition d ON d.id = l.decomposition_id
    LEFT JOIN statement s ON s.id = coalesce(l.statement_id, d.statement_id)
    LEFT JOIN statement ts ON ts.document_id = %(copy)s AND ts.iri = s.iri
WHERE l.document_id = %(source)s AND (
    tn.id IS NOT NULL
    OR l.decomposition_id IS NOT NULL AND (l.relation <> 'expresses' OR EXISTS (
        SELECT FROM statement_addressee a WHERE a.statement_id = ts.id AND a.addressee_iri = %(learners)s
    ))
    OR l.statement_id IS NOT NULL AND ts.text_hash = l.text_hash
        AND ts.statement_kind_iri = s.statement_kind_iri AND ts.review_status_iri <> %(rejected)s
        AND NOT EXISTS (SELECT FROM concept_link own WHERE own.statement_id = ts.id)
)
ORDER BY l.origin_iri <> %(human)s AND l.review_status_iri = %(proposed)s, l.id
"""
_LINK = """
INSERT INTO concept_link (id, document_id, node_id, statement_id, decomposition_id, relation, concept_id,
    mention_text, text_hash, origin_scheme, origin_iri, rule_id, method_scheme, method_iri,
    review_status_scheme, review_status_iri, confidence, candidate_rank, revision, created_at, updated_at)
SELECT t.new, %(copy)s, t.node, t.statement, t.decomposition, relation, t.concept,
    mention_text, text_hash, origin_scheme, origin_iri, rule_id, method_scheme, method_iri,
    review_status_scheme, review_status_iri, confidence, candidate_rank, revision, created_at, updated_at
FROM concept_link JOIN unnest(%(new)s::uuid[], %(old)s::uuid[], %(node)s::uuid[], %(statement)s::uuid[],
    %(decomposition)s::uuid[], %(concept)s::uuid[]) AS t (new, old, node, statement, decomposition, concept)
    ON concept_link.id = t.old
"""

_OCCUPATIONS = """
SELECT l.id AS old, ts.id AS specification FROM occupation_link l
    JOIN specification s ON s.id = l.specification_id
    JOIN specification ts ON ts.document_id = %(copy)s AND ts.iri = s.iri
        AND (ts.field_text, ts.title) IS NOT DISTINCT FROM (s.field_text, s.title)
WHERE l.document_id = %(source)s
    AND NOT EXISTS (SELECT FROM occupation_link own WHERE own.specification_id = ts.id)
ORDER BY l.id
"""
_OCCUPATION = """
INSERT INTO occupation_link (id, document_id, specification_id, occupation_id, mention_text, origin_scheme,
    origin_iri, rule_id, method_scheme, method_iri, review_status_scheme, review_status_iri, confidence,
    revision, created_at, updated_at)
SELECT t.new, %(copy)s, t.specification, occupation_id, mention_text, origin_scheme,
    origin_iri, rule_id, method_scheme, method_iri, review_status_scheme, review_status_iri, confidence,
    revision, created_at, updated_at
FROM occupation_link JOIN unnest(%(new)s::uuid[], %(old)s::uuid[], %(specification)s::uuid[])
    AS t (new, old, specification) ON occupation_link.id = t.old
"""


async def adopt_interpretation(connection: psycopg.AsyncConnection, document_id: UUID) -> int:
    """Take over into the draft copy ``document_id`` what still fits of the interpretation of the revisions it
    goes back to; how many decompositions and links were. 0 for a document that is no copy, or where there is
    nothing (more) to take."""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        cursor = await connection.execute(_BACK, (document_id,))
        revisions = [row for (row,) in await cursor.fetchall()]
        # a copy before what it copies, so no two wait for each other; then no review of any goes on beside
        for revision in revisions:
            await lock_tree(connection, revision)
        await lock_concepts(connection)
        return sum(
            [
                await _adopt_from(connection, document_id, revision, revisions[:nearer])
                for nearer, revision in enumerate(revisions)
            ]
        )


async def _adopt_from(
    connection: psycopg.AsyncConnection, copy: UUID, source: UUID, nearer: list[UUID]
) -> int:
    """What fits of ``source`` alone, where the copy has nothing yet, not from ``nearer`` either; how many
    rows."""
    asked = {
        "copy": copy, "source": source, "kinds": list(DECOMPOSED_KINDS), "learners": LEARNERS,
        "human": HUMAN, "proposed": PROPOSED, "rejected": REJECTED,
    }  # fmt: skip
    cursor = await connection.execute(_OPEN, asked)
    open_ones = {(iri, hashed): statement for iri, hashed, statement in await cursor.fetchall()}
    cursor = await connection.execute(_OFFERED, asked)
    rows = [
        {"old": old, "new": new_id(), "statement": open_ones[iri, hashed]}
        for iri, hashed, old in await cursor.fetchall()
        if (iri, hashed) in open_ones
    ]
    await _write(connection, copy, "decomposition", _DECOMPOSITION, rows)
    taken = {row["old"]: row["new"] for row in rows}
    links = await _adopt_links(connection, asked, taken, nearer)
    return len(rows) + links + await _adopt_occupations(connection, asked)


async def _adopt_occupations(connection: psycopg.AsyncConnection, asked: dict[str, Any]) -> int:
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_OCCUPATIONS, asked)
        rows = [row | {"new": new_id()} for row in await cursor.fetchall()]
    await _write(connection, asked["copy"], "occupation_link", _OCCUPATION, rows)
    return len(rows)


async def _adopt_links(
    connection: psycopg.AsyncConnection, asked: dict[str, Any], taken: dict[UUID, UUID], nearer: list[UUID]
) -> int:
    """The links of nodes and statements, and those of the decompositions ``taken`` over by their new ids."""
    fitting: list[dict[str, Any]] = []
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_LINKS, asked)
        for link in await cursor.fetchall():
            if (of := link["decomposition_id"]) is not None:
                if of not in taken:
                    continue
                link |= {"decomposition": taken[of], "statement": None}
            elif link["node"] is not None and (
                link["title"] is None or text_hash(link["title"]) != link["text_hash"]
            ):
                continue
            fitting.append({"decomposition": None} | link)
    own = await own_concepts(
        connection, asked["copy"], asked["source"], {f["concept_id"] for f in fitting}, nearer
    )
    rows: dict[tuple[Any, ...], dict[str, Any]] = {}
    for link in fitting:
        held = {name: link[name] for name in ("node", "statement", "decomposition")}
        concept = own.get(link["concept_id"], link["concept_id"])
        rows.setdefault(
            (*held.values(), link["relation"], concept),
            held | {"old": link["id"], "concept": concept},
        )
    # chosen with those a person decided on first, they stand in the copy as they stood
    copied = [row | {"new": new_id()} for row in sorted(rows.values(), key=lambda row: row["old"])]
    await _write(connection, asked["copy"], "concept_link", _LINK, copied)
    return len(copied)


async def _write(
    connection: psycopg.AsyncConnection, copy: UUID, kind: str, query: str, rows: list[dict[str, Any]]
) -> None:
    """The rows at once, each column of ``rows`` an array: one by one, thousands took most of the time."""
    if rows:
        columns = {name: [row[name] for row in rows] for name in rows[0]}
        await connection.execute(
            "INSERT INTO entity (id, kind) SELECT unnest(%s::uuid[]), %s", (columns["new"], kind)
        )
        await connection.execute(query, columns | {"copy": copy})
