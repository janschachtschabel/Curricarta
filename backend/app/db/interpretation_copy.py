"""A draft copy's interpretation, taken over from the frozen revision it copies (plan M3b B2, V15; migration
interpretation): the copy itself takes none (app/db/draft_copy.py), as it is no row of the document, and the
frozen one may be interpreted after it was copied. So N1 begins with it, and asks for the rest alone.

Statements and nodes are one where their IRI is. A statement not decomposed in the copy yet takes the
decompositions of the wording it has, a node or statement without a link there the links of its title or
wording, with their origin, review status and revision, and no run. What the copy's editors changed takes
nothing: another wording, title or kind, a statement rejected, a competency where learners are no longer
addressed.

A concept proposed in the frozen revision is that document's, and the copy may not name it: it is proposed in
the copy, by its label as ever (app/db/concepts.py, ``propose``) - its other labels, its definition and what
is broader stay behind -, or named by the confirmed concept the editors merged it into. So are those the
editors rejected, linked or not, lest they are proposed again.
"""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.core.ids import new_id
from app.db.concept_links import LEARNERS
from app.db.concepts import NewConcept, canonical, lock_concepts, propose
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.nodes import lock_tree
from app.domain.interpretation import DECOMPOSED_KINDS
from app.domain.wording import text_hash

_FITTING = """
SELECT d.id, t.id FROM decomposition d JOIN statement s ON s.id = d.statement_id
    JOIN statement t ON t.document_id = %(copy)s AND t.iri = s.iri AND t.text_hash = d.text_hash
    JOIN vocab_concept k ON k.iri = t.statement_kind_iri
WHERE d.document_id = %(source)s AND k.notation = ANY(%(kinds)s) AND t.review_status_iri <> %(rejected)s
    AND NOT EXISTS (SELECT FROM decomposition own WHERE own.statement_id = t.id)
"""
_DECOMPOSITION = """
INSERT INTO decomposition (id, document_id, statement_id, position, text_hash, action_text, operator_iri,
    object_text, condition_text, quality_criterion, development_qualifier, autonomy_scheme, autonomy_iri,
    knowledge_type_scheme, knowledge_type_iri, competence_dimension_iri, checks, origin_scheme, origin_iri,
    review_status_scheme, review_status_iri, confidence, revision, created_at, updated_at)
SELECT %(new)s, %(copy)s, %(statement)s, position, text_hash, action_text, operator_iri,
    object_text, condition_text, quality_criterion, development_qualifier, autonomy_scheme, autonomy_iri,
    knowledge_type_scheme, knowledge_type_iri, competence_dimension_iri, checks, origin_scheme, origin_iri,
    review_status_scheme, review_status_iri, confidence, revision, created_at, updated_at
FROM decomposition WHERE id = %(old)s
"""
# The links with what holds them in the copy - a decomposition's by the one it was taken over as -, those a
# person decided on first: of two whose concepts were merged one stays
_LINKS = """
SELECT l.id, l.decomposition_id, tn.id AS node, tn.original_title AS title, ts.id AS statement, l.relation,
    l.concept_id, l.text_hash
FROM concept_link l
    LEFT JOIN node n ON n.id = l.node_id
    LEFT JOIN node tn ON tn.document_id = %(copy)s AND tn.iri = n.iri
        AND NOT EXISTS (SELECT FROM concept_link own WHERE own.node_id = tn.id)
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
SELECT %(new)s, %(copy)s, %(node)s, %(statement)s, %(decomposition)s, relation, %(concept)s,
    mention_text, text_hash, origin_scheme, origin_iri, rule_id, method_scheme, method_iri,
    review_status_scheme, review_status_iri, confidence, candidate_rank, revision, created_at, updated_at
FROM concept_link WHERE id = %(old)s
"""
_PROPOSALS = """
SELECT id, concept_class, pref_label, language, granularity_iri, operator_iri, content_concept_id, origin_iri,
    rule_id, method_iri, confidence, review_status_iri FROM concept WHERE home_document_id = %s ORDER BY id
"""


async def adopt_interpretation(connection: psycopg.AsyncConnection, document_id: UUID) -> int:
    """Take over into the draft copy ``document_id`` what still fits of the interpretation of the revision it
    copies; how many decompositions and links were. 0 for a document that is no copy, or where there is
    nothing (more) to take."""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        cursor = await connection.execute("SELECT copy_of FROM document WHERE id = %s", (document_id,))
        found = await cursor.fetchone()
        if found is None or (source := found[0]) is None:
            return 0
        # a copy before what it copies, so no two wait for each other; then no review of it goes on beside
        await lock_tree(connection, source)
        await lock_concepts(connection)
        asked = {
            "copy": document_id, "source": source, "kinds": list(DECOMPOSED_KINDS), "learners": LEARNERS,
            "human": HUMAN, "proposed": PROPOSED, "rejected": REJECTED,
        }  # fmt: skip
        cursor = await connection.execute(_FITTING, asked)
        rows = [
            {"old": old, "new": new_id(), "copy": document_id, "statement": statement}
            for old, statement in await cursor.fetchall()
        ]
        await _write(connection, "decomposition", _DECOMPOSITION, rows)
        taken = {row["old"]: row["new"] for row in rows}
        return len(rows) + await _adopt_links(connection, asked, taken)


async def _adopt_links(
    connection: psycopg.AsyncConnection, asked: dict[str, Any], taken: dict[UUID, UUID]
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
    own = await _own_concepts(connection, asked["copy"], asked["source"], {f["concept_id"] for f in fitting})
    rows: dict[tuple[Any, ...], dict[str, Any]] = {}
    for link in fitting:
        held = {name: link[name] for name in ("node", "statement", "decomposition")}
        concept = own.get(link["concept_id"], link["concept_id"])
        rows.setdefault(
            (*held.values(), link["relation"], concept),
            held | {"old": link["id"], "new": new_id(), "copy": asked["copy"], "concept": concept},
        )
    await _write(connection, "concept_link", _LINK, list(rows.values()))
    return len(rows)


async def _own_concepts(
    connection: psycopg.AsyncConnection, copy: UUID, source: UUID, linked: set[UUID]
) -> dict[UUID, UUID]:
    """What the copy names in place of each proposal of ``source`` among ``linked``: the confirmed concept it
    was merged into, else a proposal of its own; the rejected ones are proposed, and rejected, beside."""
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_PROPOSALS, (source,))
        proposals = {row["id"]: row for row in await cursor.fetchall()}
        await cursor.execute("SELECT id FROM concept WHERE home_document_id = %s", (copy,))
        standing = {row["id"] for row in await cursor.fetchall()}
    ends = await canonical(connection, proposals)
    own: dict[UUID, UUID] = {}

    async def named(concept: UUID) -> UUID:
        end = ends.get(concept, concept)
        if (row := proposals.get(end)) is None:
            return end  # confirmed
        if end in own:
            return own[end]
        content = row["content_concept_id"]
        made = await propose(
            connection,
            copy,
            NewConcept(
                concept_class=row["concept_class"], label=row["pref_label"], language=row["language"],
                granularity=row["granularity_iri"], operator_iri=row["operator_iri"],
                content_concept_id=None if content is None else await named(content),
                origin=row["origin_iri"], rule_id=row["rule_id"], method=row["method_iri"],
                confidence=row["confidence"],
            ),
        )  # fmt: skip
        if row["review_status_iri"] == REJECTED and made not in standing:
            await connection.execute(
                "UPDATE concept SET review_status_iri = %s, revision = revision + 1, updated_at = now()"
                " WHERE id = %s",
                (REJECTED, made),
            )
        own[end] = made
        return made

    rejected = {row["id"] for row in proposals.values() if row["review_status_iri"] == REJECTED}
    return {concept: await named(concept) for concept in sorted((linked & proposals.keys()) | rejected)}


async def _write(
    connection: psycopg.AsyncConnection, kind: str, query: str, rows: list[dict[str, Any]]
) -> None:
    async with connection.cursor() as cursor:
        await cursor.executemany(
            "INSERT INTO entity (id, kind) VALUES (%s, %s)", [(row["new"], kind) for row in rows]
        )
        await cursor.executemany(query, rows)
