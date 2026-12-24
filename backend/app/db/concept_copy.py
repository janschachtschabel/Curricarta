"""The concepts a draft copy names in place of the proposals of a revision it goes back to (plan M3b B2;
app/db/interpretation_copy.py): a proposal is its document's, and no other may name it.

Two proposals are one where app/db/concepts.py, ``propose``, finds them one: by class, language, label key and
qualifier, a competency by its operator and what its content is by now - in the copy, where the editors may
have merged it since. A label merged away, or given up when its concept was renamed, leads to that concept
here too; a rejected proposal stays one. A content the copy has none of is the confirmed concept its label
names, where that is one. All at once here, not by ``propose`` one by one: a thousand of them took a minute.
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
# Where the labels lead by a merge or as the former one of a concept renamed, as in app/db/concepts.py
_LED_TO = """
WITH RECURSIVE up (concept_class, language, label_key, qualifier, seen, reached, led, former) AS (
    SELECT concept_class, language, label_key, qualifier,
        home_document_id IS NULL OR home_document_id = %(copy)s, id, false, false
    FROM concept
    WHERE label_key = ANY(%(keys)s) AND concept_class <> 'competency'
        AND (home_document_id IS NULL OR merged_into_id IS NOT NULL)
    UNION
    SELECT c.concept_class, l.language, l.label_key, '', true, c.id, true, true
    FROM concept_label l JOIN concept c ON c.id = l.concept_id
    WHERE l.label_key = ANY(%(keys)s) AND l.role = 'hidden' AND c.concept_class <> 'competency'
        AND (c.home_document_id IS NULL OR c.home_document_id = %(copy)s OR c.merged_into_id IS NOT NULL)
    UNION
    SELECT up.concept_class, up.language, up.label_key, up.qualifier, up.seen, c.merged_into_id, true,
        up.former
    FROM up JOIN concept c ON c.id = up.reached
    WHERE c.merged_into_id IS NOT NULL AND c.review_status_iri <> %(rejected)s
)
SELECT up.concept_class, up.language, up.label_key, up.qualifier, bool_or(up.seen), c.id, bool_or(up.led)
FROM up JOIN concept c ON c.id = up.reached
WHERE c.merged_into_id IS NULL
    AND (c.home_document_id IS NULL OR (up.former AND c.home_document_id = %(copy)s))
GROUP BY up.concept_class, up.language, up.label_key, up.qualifier, c.id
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
_COPY_LABELS = """
INSERT INTO concept_label (concept_id, label, language, label_key, role)
SELECT t.new, l.label, l.language, l.label_key, l.role
FROM unnest(%s::uuid[], %s::uuid[]) AS t (new, old) JOIN concept_label l ON l.concept_id = t.old
"""


async def own_concepts(
    connection: psycopg.AsyncConnection, copy: UUID, source: UUID, linked: Set[UUID], nearer: Sequence[UUID]
) -> dict[UUID, UUID]:
    """What the document ``copy`` names in place of each proposal of ``source`` among ``linked``, the concepts
    its links name: the confirmed concept it was merged into, else a proposal of the copy's own, else what its
    label leads to, else a proposal made in the copy, with its other labels. The rejected proposals of
    ``source`` are made too, and rejected, linked or not - but those a proposal of the copy or a confirmed
    concept names by now, or one of ``nearer``, the revisions between the two, the nearest first: whatever was
    decided there stands, what is made has its status, and what was merged into a confirmed concept there is
    that one, unless the copy has its own. In the caller's transaction, under ``lock_concepts``."""
    proposals, standing = await _of(connection, source), await _of(connection, copy)
    between = [await _of(connection, revision) for revision in nearer]
    rows = dict(standing)
    for some in (*between, proposals):
        rows |= some
    contents = {row["content_concept_id"] for row in rows.values()} - {None}
    ends = await canonical(connection, {*rows, *contents})
    confirmed = await _confirmed(connection, rows.values())
    leads = await _leads(connection, copy, rows.values())
    same = await _confirmed_competencies(connection, rows.values())
    own: dict[Name, UUID] = {}  # the copy's by their names, those made among them
    decided: dict[Name, str] = {}  # the review status of what the nearer revisions have
    merged: dict[Name, UUID] = {}  # and the confirmed concept it was merged into, where it was

    def known(label: Name) -> UUID | None:
        """What a content of the label is that the copy has no proposal of."""
        return merged.get(label) or leads.get(label) or confirmed.get(label)

    def meant(label: Name) -> Name | UUID | None:
        """What a content of the label is in the copy: a confirmed concept, or the label of a proposal."""
        if label not in own:
            if (end := known(label)) is None:
                return label
            return _label(rows[end]) if end in standing else end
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
            return name(row) in confirmed or name(row) in leads
        end = ends[row["content_concept_id"]]
        label = _label(rows[end]) if end in rows else ()
        by_label = leads.get(label) or confirmed.get(label)
        return name(row) in same or (row["operator_iri"], by_label) in same

    made: list[dict[str, Any]] = []

    def make(row: dict[str, Any]) -> None:
        if (named := name(row)) in own or named in merged:
            return
        status = decided.get(named, row["review_status_iri"])
        if named in leads and status != REJECTED:
            return
        if (content := row["content_concept_id"]) is not None:
            if (end := ends[content]) not in rows:
                content = end
            elif (label := _label(rows[end])) in own:
                content = own[label]
            elif (content := known(label)) is None:
                make(rows[end])
                content = own[label]
        own[named] = new_id()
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
                        if ends[row["id"]] not in rows and row["review_status_iri"] != REJECTED:
                            merged[held] = ends[row["id"]]
        for row in proposals.values():
            if _is_competency(row) == competencies and (
                row["id"] in wanted or (row["review_status_iri"] == REJECTED and not told(row))
            ):
                make(row)
    async with connection.cursor() as cursor:
        await cursor.executemany("INSERT INTO entity (id, kind) VALUES (%(new)s, 'concept')", made)
        await cursor.executemany(_COPY, made)
        await cursor.execute(_COPY_LABELS, ([each["new"] for each in made], [each["old"] for each in made]))
    named: dict[UUID, UUID] = {}
    for concept in linked & proposals.keys():  # a confirmed one is named as it is, merged since or not
        named[concept] = end = ends[concept]
        if end in proposals:
            held = name(proposals[end])
            named[concept] = own.get(held) or merged.get(held) or leads[held]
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


async def _leads(
    connection: psycopg.AsyncConnection, copy: UUID, rows: Collection[dict[str, Any]]
) -> dict[Name, UUID]:
    """The labels of ``rows`` that lead to one concept alone, confirmed or a proposal of the copy: a label
    without a qualifier not by a homonym with one, which leaves it open what is meant where the copy sees it,
    as ``propose`` has it; one with a qualifier by its own alone."""
    labels = {_label(row) for row in rows if not _is_competency(row)}
    cursor = await connection.execute(
        _LED_TO, {"keys": list({key for _, _, key, _ in labels}), "copy": copy, "rejected": REJECTED}
    )
    ends: dict[Name, dict[UUID, bool]] = defaultdict(dict)
    for *of, qualifier, seen, end, led in await cursor.fetchall():
        ends[(*of, qualifier)][end] = ends[(*of, qualifier)].get(end, False) or led
        if qualifier and seen:
            ends[(*of, "")].setdefault(end, False)
    return {
        label: next(iter(ends[label]))
        for label in labels & ends.keys()
        if len(ends[label]) == 1 and all(ends[label].values())
    }


async def _confirmed_competencies(
    connection: psycopg.AsyncConnection, rows: Collection[dict[str, Any]]
) -> set[Name]:
    operators = list({row["operator_iri"] for row in rows if _is_competency(row)})
    cursor = await connection.execute(_CONFIRMED_COMPETENCIES, (operators,))
    competencies = await cursor.fetchall()
    ends = await canonical(connection, {content for _, content in competencies})
    return {(operator, ends[content]) for operator, content in competencies}
