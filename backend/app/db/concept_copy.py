"""The concepts a draft copy names in place of the proposals of a revision it goes back to (plan M3b B2;
app/db/interpretation_copy.py): a proposal is its document's, and no other may name it.

Two proposals are one where app/db/concepts.py, ``propose``, finds them one: by class, language, label key and
qualifier, a competency by its operator and what its content is by now. All at once here, not by ``propose``
one by one: a thousand of them took a minute.
"""

from collections.abc import Collection, Set
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.core.ids import new_id
from app.db.concepts import canonical
from app.db.decompositions import PROPOSED, REJECTED

Name = tuple[Any, ...]

# Where merging made several competencies one, the first of them tells, as in app/db/concepts.py
_PROPOSALS = """
SELECT id, concept_class, language, label_key, qualifier, operator_iri, content_concept_id, review_status_iri
FROM concept WHERE home_document_id = %(document)s
ORDER BY review_status_iri <> %(rejected)s, merged_into_id IS NULL, id
"""
# What names a confirmed concept alone, of the labels asked for, and the confirmed competencies of operators
_CONFIRMED_LABELS = """
SELECT concept_class, language, label_key, qualifier FROM concept
WHERE label_key = ANY(%(keys)s) AND home_document_id IS NULL AND concept_class <> 'competency'
UNION
SELECT c.concept_class, l.language, l.label_key, '' FROM concept_label l JOIN concept c ON c.id = l.concept_id
WHERE l.label_key = ANY(%(keys)s) AND l.role IN ('alt', 'hidden') AND c.home_document_id IS NULL
    AND c.concept_class <> 'competency'
"""
_CONFIRMED_COMPETENCIES = """
SELECT operator_iri, content_concept_id FROM concept
WHERE concept_class = 'competency' AND operator_iri = ANY(%s) AND home_document_id IS NULL
"""
_COPY = """
INSERT INTO concept (id, home_document_id, concept_class, pref_label, language, label_key, qualifier,
    granularity_scheme, granularity_iri, operator_iri, content_concept_id, origin_scheme, origin_iri, rule_id,
    method_scheme, method_iri, review_status_scheme, review_status_iri, confidence)
SELECT %(new)s, %(copy)s, concept_class, pref_label, language, label_key, qualifier,
    granularity_scheme, granularity_iri, operator_iri, %(content)s, origin_scheme, origin_iri, rule_id,
    method_scheme, method_iri, review_status_scheme,
    CASE review_status_iri WHEN %(rejected)s THEN review_status_iri ELSE %(proposed)s END, confidence
FROM concept WHERE id = %(old)s
"""


async def own_concepts(
    connection: psycopg.AsyncConnection, copy: UUID, source: UUID, linked: Set[UUID]
) -> dict[UUID, UUID]:
    """What the document ``copy`` names in place of each proposal of ``source`` among ``linked``, the concepts
    its links name: the confirmed concept it was merged into, else a proposal of the copy's own, made where it
    has none. The rejected proposals of ``source`` are made too, and rejected, linked or not - but those a
    proposal of the copy or a confirmed concept names by now. In the caller's transaction, under
    ``lock_concepts``."""
    proposals, standing = await _of(connection, source), await _of(connection, copy)
    rows = proposals | standing
    linked = linked & proposals.keys()  # a confirmed one is named as it is, merged since or not
    contents = {row["content_concept_id"] for row in rows.values()} - {None}
    ends = await canonical(connection, {*proposals, *contents})

    def name(concept: UUID) -> Name:
        row = rows[concept]
        if row["content_concept_id"] is None:
            return row["concept_class"], row["language"], row["label_key"], row["qualifier"]
        content = ends[row["content_concept_id"]]
        return row["operator_iri"], name(content) if content in rows else content

    own: dict[Name, UUID] = {}
    for concept in standing:
        own.setdefault(name(concept), concept)
    rejected = {concept for concept, row in proposals.items() if row["review_status_iri"] == REJECTED}
    told = await _confirmed(connection, [rows[concept] for concept in rejected])
    wanted = {ends[concept] for concept in linked} | {each for each in rejected if name(each) not in told}
    wanted |= {ends[rows[each]["content_concept_id"]] for each in wanted if _is_competency(rows.get(each))}
    made: list[dict[str, Any]] = []
    # a competency after its content, of one name the first
    for concept in sorted(proposals, key=lambda each: _is_competency(rows[each])):
        if concept not in wanted or (named := name(concept)) in own:
            continue
        if (content := rows[concept]["content_concept_id"]) is not None:
            content = own[name(ends[content])] if ends[content] in rows else ends[content]
        own[named] = new_id()
        made.append(
            {"new": own[named], "old": concept, "copy": copy, "content": content}
            | {"rejected": REJECTED, "proposed": PROPOSED}
        )
    async with connection.cursor() as cursor:
        await cursor.executemany("INSERT INTO entity (id, kind) VALUES (%(new)s, 'concept')", made)
        await cursor.executemany(_COPY, made)
    return {
        concept: own[name(ends[concept])] if ends[concept] in proposals else ends[concept]
        for concept in linked
    }


def _is_competency(row: dict[str, Any] | None) -> bool:
    return row is not None and row["content_concept_id"] is not None


async def _of(connection: psycopg.AsyncConnection, document: UUID) -> dict[UUID, dict[str, Any]]:
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_PROPOSALS, {"document": document, "rejected": REJECTED})
        return {row["id"]: row for row in await cursor.fetchall()}


async def _confirmed(connection: psycopg.AsyncConnection, rows: Collection[dict[str, Any]]) -> set[Name]:
    """The names of the confirmed concepts that ``rows`` may name."""
    if not rows:
        return set()
    cursor = await connection.execute(_CONFIRMED_LABELS, {"keys": [row["label_key"] for row in rows]})
    named: set[Name] = set(await cursor.fetchall())
    operators = [row["operator_iri"] for row in rows if _is_competency(row)]
    cursor = await connection.execute(_CONFIRMED_COMPETENCIES, (operators,))
    competencies = await cursor.fetchall()
    ends = await canonical(connection, {content for _, content in competencies})
    return named | {(operator, ends[content]) for operator, content in competencies}
