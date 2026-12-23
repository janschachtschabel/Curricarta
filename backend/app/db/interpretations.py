"""A document's interpretation read back (plan M3b B2; migration interpretation): its statements'
decompositions with their links, and the links of its nodes and statements.

It is never changed for what is edited beside it, so each row says how it stands now. ``stale``: it was read
from another text than there is. ``applies``: a decomposition's statement is still of a kind decomposed, and a
competency's still addresses learners - an editor of a draft may change both after, and the row stays: a run
adds none like it, and what leaves the service leaves it out. A link names the concept that was chosen, merged
since or not: app/db/concepts.py, ``canonical``, says into what.
"""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.concept_links import LEARNERS, Holder, Relation
from app.domain.interpretation import DECOMPOSED_KINDS, Check
from app.domain.wording import text_hash

_DECOMPOSITIONS = """
SELECT d.id, d.statement_id, d.position, d.text_hash, d.action_text, d.operator_iri, d.object_text,
    d.condition_text, d.quality_criterion, d.development_qualifier, d.autonomy_iri AS autonomy,
    d.knowledge_type_iri AS knowledge_type, d.competence_dimension_iri AS competence_dimension, d.checks,
    d.origin_iri AS origin, d.review_status_iri AS review_status, d.confidence, d.revision,
    d.text_hash <> s.text_hash AS stale, k.notation = ANY(%(kinds)s) AS applies
FROM decomposition d JOIN statement s ON s.id = d.statement_id
    JOIN vocab_concept k ON k.iri = s.statement_kind_iri
WHERE d.document_id = %(document)s AND (%(only)s::uuid[] IS NULL OR d.statement_id = ANY(%(only)s))
ORDER BY d.statement_id, d.position
"""
_LINKS = """
SELECT l.id, l.node_id, l.statement_id, l.decomposition_id, l.relation, l.concept_id, l.mention_text,
    l.text_hash, l.origin_iri AS origin, l.rule_id, l.method_iri AS method,
    l.review_status_iri AS review_status, l.confidence, l.candidate_rank, l.revision,
    n.original_title AS title, s.text_hash AS now,
    l.relation <> 'expresses' OR EXISTS (
        SELECT FROM statement_addressee a WHERE a.statement_id = s.id AND a.addressee_iri = %(learners)s
    ) AS applies
FROM concept_link l LEFT JOIN node n ON n.id = l.node_id
    LEFT JOIN decomposition d ON d.id = l.decomposition_id
    LEFT JOIN statement s ON s.id = coalesce(l.statement_id, d.statement_id)
WHERE l.document_id = %(document)s AND (%(only)s::uuid[] IS NULL OR s.id = ANY(%(only)s))
ORDER BY l.id
"""


@dataclass(frozen=True)
class LinkRow:
    id: UUID
    holder: Holder
    relation: Relation
    concept_id: UUID
    mention_text: str | None
    text_hash: str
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
    text_hash: str
    action_text: str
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


@dataclass(frozen=True)
class Interpretation:
    decompositions: tuple[DecompositionRow, ...]  # by statement, in their order there
    links: tuple[LinkRow, ...]  # of nodes and statements; a decomposition's are with it


async def interpretation_of(
    connection: psycopg.AsyncConnection, document_id: UUID, *, statement_ids: Collection[UUID] | None = None
) -> Interpretation:
    """What was read of the document, or of ``statement_ids`` of it alone - then without its nodes' links."""
    asked = {
        "document": document_id, "only": None if statement_ids is None else list(statement_ids),
        "kinds": list(DECOMPOSED_KINDS), "learners": LEARNERS,
    }  # fmt: skip
    of: dict[UUID, list[LinkRow]] = defaultdict(list)  # by decomposition
    beside: list[LinkRow] = []
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_DECOMPOSITIONS, asked)
        found = await rows.fetchall()
        await rows.execute(_LINKS, asked)
        for row in await rows.fetchall():
            title, now = row.pop("title"), row.pop("now")
            node, statement, decomposition = (
                row.pop("node_id"), row.pop("statement_id"), row.pop("decomposition_id"),
            )  # fmt: skip
            if node is not None:
                holder, now = Holder("node", node), None if title is None else text_hash(title)
            elif statement is not None:
                holder = Holder("statement", statement)
            else:
                holder = Holder("decomposition", decomposition)
            link = LinkRow(**row, holder=holder, stale=now != row["text_hash"])
            (beside if decomposition is None else of[decomposition]).append(link)
    return Interpretation(
        tuple(
            DecompositionRow(**row | {"checks": tuple(row["checks"])}, links=tuple(of[row["id"]]))
            for row in found
        ),
        tuple(beside),
    )
