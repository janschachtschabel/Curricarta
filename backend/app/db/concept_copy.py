"""The concepts a draft copy names in place of the proposals of a revision it goes back to (plan M3b B2;
app/db/interpretation_copy.py): a proposal is its document's, and no other may name it.

Two proposals are one where app/db/concepts.py, ``propose``, finds them one: by class, language, label key and
qualifier, a competency by its operator and what its content is by now - in the copy, where the editors may
have merged it since. A content the copy has none of is the confirmed concept its label names, where that is
one. All at once here, not by ``propose`` one by one: a thousand of them took a minute.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence, Set
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.core.ids import new_id
from app.db.concepts import canonical
from app.db.decompositions import PROPOSED, REJECTED

Name = tuple[Any, ...]
Rows = dict[UUID, dict[str, Any]]

# Where merging made several competencies one, the first of them tells, as in app/db/concepts.py
_PROPOSALS = """
SELECT id, concept_class, language, label_key, qualifier, operator_iri, content_concept_id, review_status_iri
FROM concept WHERE home_document_id = %(document)s
ORDER BY review_status_iri <> %(rejected)s, merged_into_id IS NULL, id
"""
# What names a confirmed concept alone, of the labels asked for - its own first, where it was not merged and
# so is the only one of the label -, and the confirmed competencies of operators
_CONFIRMED_LABELS = """
SELECT concept_class, language, label_key, qualifier, id, merged_into_id IS NULL AS alone FROM concept
WHERE label_key = ANY(%(keys)s) AND home_document_id IS NULL AND concept_class <> 'competency'
UNION
SELECT c.concept_class, l.language, l.label_key, '', c.id, false
FROM concept_label l JOIN concept c ON c.id = l.concept_id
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
    %(status)s, confidence
FROM concept WHERE id = %(old)s
"""


async def own_concepts(
    connection: psycopg.AsyncConnection, copy: UUID, source: UUID, linked: Set[UUID], nearer: Sequence[UUID]
) -> dict[UUID, UUID]:
    """What the document ``copy`` names in place of each proposal of ``source`` among ``linked``, the concepts
    its links name: the confirmed concept it was merged into, else a proposal of the copy's own, made where it
    has none. The rejected proposals of ``source`` are made too, and rejected, linked or not - but those a
    proposal of the copy or a confirmed concept names by now, or one of ``nearer``, the revisions between the
    two, the nearest first: whatever was decided there stands, what is made has its status, and what was
    merged into a confirmed concept there is that one, unless the copy has its own. In the caller's
    transaction, under ``lock_concepts``."""
    proposals, standing = await _of(connection, source), await _of(connection, copy)
    between = [await _of(connection, revision) for revision in nearer]
    rows = dict(standing)
    for some in (*between, proposals):
        rows |= some
    contents = {row["content_concept_id"] for row in rows.values()} - {None}
    ends = await canonical(connection, {*rows, *contents})
    confirmed = await _confirmed(connection, rows.values())
    same = await _confirmed_competencies(connection, rows.values())
    own: dict[Name, UUID] = {}  # the copy's by their names, those made among them
    decided: dict[Name, str] = {}  # the review status of what the nearer revisions have
    merged: dict[Name, UUID] = {}  # and the confirmed concept it was merged into, where it was

    def meant(label: Name) -> Name | UUID | None:
        """What a content of the label is in the copy: a confirmed concept, or the label of a proposal."""
        if label not in own:
            return merged.get(label) or confirmed.get(label) or label
        if (end := ends.get(own[label])) is None:  # made just now
            return label
        return _label(rows[end]) if end in standing else end

    def name(row: dict[str, Any]) -> Name:
        if row["content_concept_id"] is None:
            return _label(row)
        end = ends[row["content_concept_id"]]
        return row["operator_iri"], meant(_label(rows[end])) if end in rows else end

    def told(row: dict[str, Any]) -> bool:
        if name(row) in decided:
            return True
        if row["content_concept_id"] is None:
            return name(row) in confirmed
        end = ends[row["content_concept_id"]]
        by_label = confirmed.get(_label(rows[end])) if end in rows else None
        return name(row) in same or (row["operator_iri"], by_label) in same

    made: list[dict[str, Any]] = []

    def make(row: dict[str, Any]) -> None:
        if (named := name(row)) in own or named in merged:
            return
        if (content := row["content_concept_id"]) is not None:
            if (end := ends[content]) not in rows:
                content = end
            elif (label := _label(rows[end])) in own:
                content = own[label]
            elif (content := merged.get(label) or confirmed.get(label)) is None:
                make(rows[end])
                content = own[label]
        own[named] = new_id()
        status = decided.get(named, row["review_status_iri"])
        made.append(
            {"new": own[named], "old": row["id"], "copy": copy, "content": content}
            | {"status": REJECTED if status == REJECTED else PROPOSED}
        )

    wanted = {ends[concept] for concept in linked & proposals.keys()}
    # contents and areas first: a competency's name is by what the copy has of them
    for competencies in (False, True):
        for some in (standing, *between):
            for row in some.values():
                if _is_competency(row) == competencies:
                    if some is standing:
                        own.setdefault(name(row), row["id"])
                    elif (held := name(row)) not in decided:
                        decided[held] = row["review_status_iri"]
                        if ends[row["id"]] not in rows:
                            merged[held] = ends[row["id"]]
        for row in proposals.values():
            if _is_competency(row) == competencies and (
                row["id"] in wanted or (row["review_status_iri"] == REJECTED and not told(row))
            ):
                make(row)
    async with connection.cursor() as cursor:
        await cursor.executemany("INSERT INTO entity (id, kind) VALUES (%(new)s, 'concept')", made)
        await cursor.executemany(_COPY, made)
    named: dict[UUID, UUID] = {}
    for concept in linked & proposals.keys():  # a confirmed one is named as it is, merged since or not
        named[concept] = end = ends[concept]
        if end in proposals:
            held = name(proposals[end])
            named[concept] = own[held] if held in own else merged[held]
    return named


def _label(row: dict[str, Any]) -> Name:
    return row["concept_class"], row["language"], row["label_key"], row["qualifier"]


def _is_competency(row: dict[str, Any]) -> bool:
    return row["content_concept_id"] is not None


async def _of(connection: psycopg.AsyncConnection, document: UUID) -> Rows:
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_PROPOSALS, {"document": document, "rejected": REJECTED})
        return {row["id"]: row for row in await cursor.fetchall()}


async def _confirmed(
    connection: psycopg.AsyncConnection, rows: Collection[dict[str, Any]]
) -> dict[Name, UUID | None]:
    """The labels of ``rows`` that name confirmed concepts, each with what that is by now; None where they are
    several."""
    keys = list({row["label_key"] for row in rows if not _is_competency(row)})
    cursor = await connection.execute(_CONFIRMED_LABELS, {"keys": keys})
    alone: dict[Name, set[UUID]] = defaultdict(set)
    named: dict[Name, set[UUID]] = defaultdict(set)
    for *label, concept, first in await cursor.fetchall():
        (alone if first else named)[tuple(label)].add(concept)
    named |= alone
    ends = await canonical(connection, {concept for some in named.values() for concept in some})
    found = {label: {ends[concept] for concept in some} for label, some in named.items()}
    return {label: next(iter(some)) if len(some) == 1 else None for label, some in found.items()}


async def _confirmed_competencies(
    connection: psycopg.AsyncConnection, rows: Collection[dict[str, Any]]
) -> set[Name]:
    operators = list({row["operator_iri"] for row in rows if _is_competency(row)})
    cursor = await connection.execute(_CONFIRMED_COMPETENCIES, (operators,))
    competencies = await cursor.fetchall()
    ends = await canonical(connection, {content for _, content in competencies})
    return {(operator, ends[content]) for operator, content in competencies}
