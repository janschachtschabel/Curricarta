"""The links of a document's nodes, statements and decompositions to the concepts (plan M3b B2; migration
interpretation; cur:mentions, cur:expresses), written where their text still reads as it did when it was
linked (``add_links``). Read back in app/db/interpretations.py.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal
from uuid import UUID

import psycopg

from app.core.ids import new_id
from app.db.anchors import CV
from app.db.concepts import lock_concepts
from app.db.decompositions import PROPOSED, quoted
from app.db.nodes import lock_tree
from app.domain.wording import text_hash

Relation = Literal["mentions", "expresses"]
HolderKind = Literal["node", "statement", "decomposition"]
LEARNERS: Final = CV + "addr_learner"  # alone express competencies (cur-shapes.ttl, DecompositionShape)

# What the holders say now, and whether learners are addressed. A decomposition of a wording its statement no
# longer has says nothing any more; a node says its title, whose hash is not kept
_SAID = """
SELECT 'statement', s.id, s.text_hash, false FROM statement s
WHERE s.document_id = %(document)s AND s.id = ANY(%(statement)s)
UNION ALL
SELECT 'decomposition', d.id, d.text_hash, EXISTS (
    SELECT FROM statement_addressee a WHERE a.statement_id = s.id AND a.addressee_iri = %(learners)s
)
FROM decomposition d JOIN statement s ON s.id = d.statement_id AND s.text_hash = d.text_hash
WHERE d.document_id = %(document)s AND d.id = ANY(%(decomposition)s)
"""
_TITLES = """
SELECT id, original_title FROM node
WHERE document_id = %(document)s AND id = ANY(%(node)s) AND original_title IS NOT NULL
"""
_THERE = """
SELECT coalesce(node_id, statement_id, decomposition_id), relation, concept_id FROM concept_link
WHERE document_id = %s AND concept_id = ANY(%s)
"""
_INSERT = """
INSERT INTO concept_link (id, document_id, node_id, statement_id, decomposition_id, relation, concept_id,
    mention_text, text_hash, origin_scheme, origin_iri, rule_id, method_scheme, method_iri,
    review_status_scheme, review_status_iri, confidence, candidate_rank, run_id)
VALUES (%(id)s, %(document)s, %(node)s, %(statement)s, %(decomposition)s, %(relation)s, %(concept)s,
    %(mention)s, %(hash)s, %(origins)s, %(origin)s, %(rule)s, %(methods)s, %(method)s, %(statuses)s,
    %(status)s, %(confidence)s, %(rank)s, %(run)s)
"""


@dataclass(frozen=True)
class Holder:
    """What a link is of: a node, a statement or a decomposition."""

    kind: HolderKind
    id: UUID


@dataclass(frozen=True)
class NewLink:
    """A link as it is made, the values of lists by their IRIs. ``text_hash`` is of what it was read from: the
    statement's - a decomposition's is its statement's -, or of a node's title (app/domain/wording.py).
    ``rule_id`` names the rule where the origin is one, ``candidate_rank`` the concept's place among the
    candidates offered. ValueError for a ``mention_text`` the table does not keep."""

    holder: Holder
    relation: Relation
    concept_id: UUID
    text_hash: str
    origin: str
    method: str
    mention_text: str | None = None
    rule_id: str | None = None
    confidence: Decimal | None = None
    candidate_rank: int | None = None
    run_id: UUID | None = None
    review_status: str = PROPOSED

    def __post_init__(self) -> None:
        quoted(self.mention_text)


async def add_links(connection: psycopg.AsyncConnection, document_id: UUID, links: Sequence[NewLink]) -> int:
    """Write ``links`` of the document; how many were. Left out is a link whose holder is gone or reads
    otherwise than ``text_hash`` by now, one that expresses a competency where no learners are addressed (any
    more), and one there already, rejected or not. CheckViolation for a concept of another class than the
    relation's or another document's proposal: a caller's mistake, and none is written. Under the tree's lock,
    then the concepts': a review of two of them waits for neither the other way round."""
    if not links:
        return 0
    async with connection.transaction():
        await lock_tree(connection, document_id)
        await lock_concepts(connection)
        said = await _said(connection, document_id, {link.holder for link in links})
        cursor = await connection.execute(_THERE, (document_id, [link.concept_id for link in links]))
        there = set(await cursor.fetchall())
        rows = []
        for link in links:
            key = (link.holder.id, link.relation, link.concept_id)
            hashed, learners = said.get(link.holder, (None, False))
            if key in there or link.text_hash != hashed or (link.relation == "expresses" and not learners):
                continue
            there.add(key)
            rows.append(
                {
                    "id": new_id(), "document": document_id, "node": None, "statement": None,
                    "decomposition": None, "relation": link.relation, "concept": link.concept_id,
                    "mention": link.mention_text, "hash": link.text_hash, "origins": CV + "Origins",
                    "origin": link.origin, "rule": link.rule_id, "methods": CV + "Methods",
                    "method": link.method, "statuses": CV + "ReviewStatuses", "status": link.review_status,
                    "confidence": link.confidence, "rank": link.candidate_rank, "run": link.run_id,
                }
                | {link.holder.kind: link.holder.id}
            )  # fmt: skip
        async with connection.cursor() as writing:
            await writing.executemany("INSERT INTO entity (id, kind) VALUES (%(id)s, 'concept_link')", rows)
            await writing.executemany(_INSERT, rows)
        return len(rows)


async def _said(
    connection: psycopg.AsyncConnection, document_id: UUID, holders: Collection[Holder]
) -> dict[Holder, tuple[str, bool]]:
    """The hash of what each holder says now, and whether it is a decomposition that addresses learners."""
    asked: dict[str, object] = {"document": document_id, "learners": LEARNERS}
    for kind in ("node", "statement", "decomposition"):
        asked[kind] = [holder.id for holder in holders if holder.kind == kind]
    cursor = await connection.execute(_SAID, asked)
    said = {Holder(kind, row): (hashed, learners) for kind, row, hashed, learners in await cursor.fetchall()}
    cursor = await connection.execute(_TITLES, asked)
    return said | {Holder("node", row): (text_hash(title), False) for row, title in await cursor.fetchall()}
