"""Concepts merged and taken apart again (plan M3b F1, V4): a merge is a reference from the one to the other
(``merged_into_id``), and nothing that names either is rewritten - no link, no label, nothing broader -, so
taking it back gives all of it back as it was.

Merging two contents makes their competencies of one operator one as well, by the same operation
(``merge_id``), and taking any concept of it back takes back the whole operation, and nothing else. What
changed in between:

- the target renamed to the label of the one merged into it, or that label confirmed anew: taken apart there
  would be two concepts of one label - ConceptExists;
- a competency merged since - by hand, by a confirmation or with other contents - into one that is of the same
  content only through this merge: it would stand for another content's - MergeBuiltUpon, those go first;
- the target merged further, a proposal confirmed, a link made: each is a decision of its own and stays. A
  competency confirmed meanwhile is of its own content again where that is confirmed; one of a proposal took
  what that was merged into for good, and ``undo_merge`` returns it.

A merge copies no label to the target: the source's leads there while it is merged. What it takes and does not
give back is the label as a former one of a third concept (app/db/concept_names.py).

A merged concept is not changed until it is taken out again (app/db/concept_editing.py), so its
``updated_at`` says when it was merged: read off the clock under the concepts' lock, not at the
transaction's start.
"""

from collections.abc import Collection
from dataclasses import dataclass
from itertools import groupby
from typing import Literal
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.core.ids import new_id
from app.db.concept_names import take_name
from app.db.concept_standing import (
    ConceptExists,
    Standing,
    allow,
    confirmed_as,
    identities,
    standing,
    standing_at,
)
from app.db.concepts import canonical, lock_concepts
from app.db.decompositions import REJECTED

# The competencies of both contents and of all that was merged into either, those of an operator together: the
# ones merged into none first, then those of the content itself
_COMPETENCIES = """
WITH RECURSIVE same (of_source, id) AS (
    VALUES (true, %(source)s::uuid), (false, %(target)s::uuid)
    UNION ALL
    SELECT same.of_source, c.id FROM concept c JOIN same ON c.merged_into_id = same.id
)
SELECT k.id, same.of_source, k.operator_iri, k.home_document_id, k.merged_into_id IS NOT NULL AS merged
FROM concept k JOIN same ON k.content_concept_id = same.id
WHERE k.concept_class = 'competency' AND k.review_status_iri <> %(rejected)s
ORDER BY k.operator_iri, merged, k.content_concept_id NOT IN (%(source)s, %(target)s), k.id
"""
_MERGE = """
UPDATE concept c SET merged_into_id = pair.target, merge_id = %s, revision = c.revision + 1,
    updated_at = clock_timestamp()
FROM unnest(%s::uuid[], %s::uuid[]) AS pair (source, target) WHERE c.id = pair.source
"""
_OF_MERGE = "SELECT id FROM concept WHERE merge_id = %s ORDER BY id"
_SINCE = """
SELECT k.id, k.content_concept_id, t.content_concept_id
FROM concept k JOIN concept t ON t.id = k.merged_into_id
WHERE k.concept_class = 'competency' AND k.updated_at > %s AND k.id <> ALL(%s) ORDER BY k.id
"""
_IS_REJECTED = "SELECT id FROM concept WHERE id = ANY(%s) AND review_status_iri = %s"
# The confirmed competencies that were of a proposal among those taken apart, or merged into one
_REPLACED = """
WITH RECURSIVE same (id) AS (
    SELECT unnest(%s::uuid[])
    UNION
    SELECT c.id FROM concept c JOIN same ON c.merged_into_id = same.id
)
SELECT k.id, k.replaced_content_id, k.content_concept_id
FROM concept k JOIN same ON k.replaced_content_id = same.id ORDER BY k.id
"""
_TAKE_APART = """
UPDATE concept SET merged_into_id = NULL, merge_id = NULL, revision = revision + 1,
    updated_at = clock_timestamp()
WHERE id = ANY(%s)
"""


class MergeRing(Exception):
    """The target is the concept itself, or was merged into it."""


class MergeUnfit(Exception):
    """The target is of another class, or a proposal of another document than the one merged into it - a
    confirmed concept is of none."""

    def __init__(self, reason: Literal["class", "home"]) -> None:
        super().__init__(f"the concepts do not merge: {reason}")
        self.reason = reason


class NotMerged(Exception):
    """The concept is merged into none."""


class MergeBuiltUpon(Exception):
    """The competencies ``concepts`` were merged since because this merge made their contents one: they are
    taken apart first."""

    def __init__(self, concepts: Collection[UUID]) -> None:
        super().__init__(f"{len(concepts)} later merges rest on this one")
        self.concepts = tuple(concepts)


@dataclass(frozen=True)
class _Competency:
    id: UUID
    of_source: bool
    operator_iri: str
    home_document_id: UUID | None
    merged: bool


async def merge(connection: psycopg.AsyncConnection, source: UUID, target: UUID, revision: int) -> None:
    """Merge ``source``, seen at ``revision``, into ``target``. MergeRing, NoConcept, StaleConcept,
    ConceptDecided - either is rejected or merged already - or MergeUnfit, and then nothing is changed."""
    if source == target:
        raise MergeRing("a concept is not merged into itself")
    async with connection.transaction():
        await lock_concepts(connection)
        (taken,) = await standing_at(connection, {source: revision})
        kept = (await standing(connection, [target]))[target]
        if (await canonical(connection, [target]))[target] == source:
            raise MergeRing("the target was merged into the concept")
        for each in (taken, kept):
            allow(each, "proposed", "confirmed")
        if taken.concept_class != kept.concept_class:
            raise MergeUnfit("class")
        if kept.home_document_id not in (None, taken.home_document_id):
            raise MergeUnfit("home")
        pairs = [(source, target)]
        if taken.concept_class == "content":
            pairs += await _competencies(connection, source, target)
        sources, targets = zip(*pairs, strict=True)
        await connection.execute(_MERGE, (new_id(), list(sources), list(targets)))
        if kept.home_document_id is None and not taken.qualifier:  # to which its label leads now
            await take_name(connection, taken, taken.label_key, target)


async def _competencies(
    connection: psycopg.AsyncConnection, source: UUID, target: UUID
) -> list[tuple[UUID, UUID]]:
    """The competencies to merge as the two contents are, each with its target. Of one operator the source's
    go into the target's confirmed one; where only the source has a confirmed one, the target's go into that,
    as a confirmed concept is merged into no proposal; where neither has, a document's proposal goes into the
    document's own - those of two documents stay apart until the editors confirm them. Two of one side were
    beside each other before, and stay so; one merged already goes where its target goes, and
    none goes into one that was rejected, itself or at its end."""
    async with connection.cursor(row_factory=class_row(_Competency)) as rows:
        await rows.execute(_COMPETENCIES, {"source": source, "target": target, "rejected": REJECTED})
        found = await rows.fetchall()
    ends = await canonical(connection, [each.id for each in found])
    cursor = await connection.execute(_IS_REJECTED, (list(ends.values()), REJECTED))
    rejected = {each for (each,) in await cursor.fetchall()}
    found = [each for each in found if ends[each.id] not in rejected]
    pairs = []
    for _, of_operator in groupby(found, key=lambda each: each.operator_iri):
        sides: tuple[list[_Competency], list[_Competency]] = ([], [])
        for each in of_operator:
            sides[each.of_source].append(each)
        theirs, ours = sides
        if not _of(theirs, None) and _of(ours, None):
            theirs, ours = ours, theirs
        for each in ours:
            into = _of(theirs, None) or _of(theirs, each.home_document_id)
            # not where that was merged into this one before, by hand
            if not each.merged and into is not None and ends[into.id] != each.id:
                pairs.append((each.id, into.id))
                end = ends[into.id]
                ends = {concept: end if at == each.id else at for concept, at in ends.items()}
    return pairs


def _of(competencies: Collection[_Competency], home: UUID | None) -> _Competency | None:
    """The first of the document ``home``, the first confirmed one where that is None."""
    return next((each for each in competencies if each.home_document_id == home), None)


async def undo_merge(connection: psycopg.AsyncConnection, source: UUID, revision: int) -> tuple[UUID, ...]:
    """Take apart what the operation that merged ``source``, seen at ``revision``, made one - for a content
    its competencies too, for one of these its content. NoConcept, StaleConcept, NotMerged, ConceptExists or
    MergeBuiltUpon, and then nothing is changed.
    Returned are the confirmed competencies that do not get their content back: of a proposal, they took
    the target's when they were confirmed, and go on naming it."""
    async with connection.transaction():
        await lock_concepts(connection)
        (taken,) = await standing_at(connection, {source: revision})
        if taken.merge_id is None:
            raise NotMerged(f"the concept {source} is merged into none")
        cursor = await connection.execute(_OF_MERGE, (taken.merge_id,))
        rows = await standing(connection, [row for (row,) in await cursor.fetchall()])
        released = [row for row in rows.values() if row.home_document_id is None]
        # before the index would refuse it; a competency is told apart by its content, so after
        await _alone(connection, [row for row in released if row.concept_class != "competency"])
        cursor = await connection.execute(_SINCE, (taken.updated_at, list(rows)))
        since = await cursor.fetchall()
        cursor = await connection.execute(_REPLACED, (list(rows),))
        replaced = await cursor.fetchall()
        contents = {content for _, *both in since + replaced for content in both}
        before = await canonical(connection, contents)
        await connection.execute(_TAKE_APART, (list(rows),))
        after = await canonical(connection, contents)

        def parted(pairs: list[tuple[UUID, UUID, UUID]]) -> tuple[UUID, ...]:
            """The concepts whose two contents were one through this merge."""
            return tuple(
                concept
                for concept, one, other in pairs
                if before[one] == before[other] and after[one] != after[other]
            )

        if resting := parted(since):
            raise MergeBuiltUpon(resting)
        await _alone(connection, [row for row in released if row.concept_class == "competency"])
        for row in released:
            await take_name(connection, row, row.label_key, row.id, qualifier=row.qualifier)
        return parted(replaced)


async def _alone(connection: psycopg.AsyncConnection, rows: Collection[Standing]) -> None:
    """ConceptExists where another confirmed concept is what one of the confirmed ``rows`` is."""
    for row, identity in (await identities(connection, rows)).items():
        if other := (await confirmed_as(connection, {identity}, but=row)).get(identity):
            raise ConceptExists(other, "competency" if identity[0] == "competency" else "merged")
