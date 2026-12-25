"""What the editors have to decide on among the alignments (plan M3c D1; migration alignment): the proposals
of rule and model, the cases these left open, and what was confirmed of an entry its system does not know any
more. They decide in app/db/alignment_review.py.
"""

from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, LiteralString, get_args
from uuid import UUID

import psycopg
from psycopg.rows import class_row, dict_row

from app.db.alignment_source import SOURCES, SourceClass
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.domain.alignment import System, target_iri

# The steps the confidence is shown in (app/domain/interpretation.py, confidence_level)
_LIKELY, _SURE = Decimal("0.7"), Decimal("0.9")
_PLACES: Final = frozenset("012345")  # of the list: by confidence (_PLACE), a target gone, a case left open
# ``shown`` is what app/db/alignments.py, alignments_of, reads: a target once a concept and what was merged
# into it. An entry is looked up by itself (OFFSET 0): joined freely, a release of millions may be read whole
_PLACE: Final[LiteralString] = """CASE WHEN a.confidence >= %(sure)s THEN 1
        WHEN a.confidence >= %(likely)s THEN 0 WHEN a.confidence IS NOT NULL THEN 2 ELSE 3 END"""
_ENTRY: Final[LiteralString] = """SELECT e.description FROM authority_entry e
        WHERE e.release_id = n.release_id AND e.id = substr(a.target_iri, length(n.namespace) + 1) OFFSET 0"""
_ACTIVE: Final[LiteralString] = """
    SELECT s.source AS system, s.active_release_id AS release_id, n.namespace
    FROM authority_source s JOIN unnest(%(systems)s::text[], %(namespaces)s::text[]) AS n (source, namespace)
        USING (source)
    WHERE s.active_release_id IS NOT NULL
"""
_WAITING: Final[LiteralString] = f"""
WITH RECURSIVE up (id, reached) AS (
    SELECT id, merged_into_id FROM concept WHERE merged_into_id IS NOT NULL AND home_document_id IS NULL
    UNION ALL
    SELECT up.id, c.merged_into_id FROM up JOIN concept c ON c.id = up.reached
    WHERE c.merged_into_id IS NOT NULL
), ended AS (
    SELECT up.id, up.reached FROM up JOIN concept c ON c.id = up.reached WHERE c.merged_into_id IS NULL
), active AS ({_ACTIVE}), shown AS MATERIALIZED (
    SELECT DISTINCT ON (concept_id, a.system, a.target_iri)
        coalesce(e.reached, a.source_id) AS concept_id, a.id, a.source_id, a.system, a.target_iri,
        a.confidence, a.review_status_iri
    FROM alignment a LEFT JOIN ended e ON e.id = a.source_id
    WHERE %(system)s::text IS NULL OR a.system = %(system)s
    ORDER BY concept_id, a.system, a.target_iri,
        (a.origin_iri = %(human)s OR a.review_status_iri <> %(proposed)s) DESC, e.id IS NULL DESC,
        a.updated_at DESC, a.id
), waiting AS (
    SELECT {_PLACE} AS place, a.id AS item, a.system, a.concept_id, a.source_id
    FROM shown a WHERE a.review_status_iri = %(proposed)s
    UNION ALL
    SELECT 4, a.id, a.system, a.concept_id, a.source_id FROM shown a JOIN active n USING (system)
    WHERE a.review_status_iri = %(confirmed)s AND NOT EXISTS ({_ENTRY})
    UNION ALL
    SELECT 5, k.source_id, k.system, k.source_id, k.source_id
    FROM alignment_lookup k JOIN {SOURCES} c ON c.id = k.source_id
    WHERE k.outcome <> 'none' AND c.merged_into_id IS NULL
        AND (%(system)s::text IS NULL OR k.system = %(system)s)
        AND NOT EXISTS (
            SELECT FROM shown a WHERE a.concept_id = k.source_id AND a.system = k.system
                AND a.review_status_iri <> %(rejected)s
        )
)
"""  # noqa: S608 - fixed parts
_TO_REVIEW = f"""
{_WAITING}, page AS (
    SELECT * FROM waiting
    WHERE %(place)s::integer IS NULL
        OR (place, item, system COLLATE "C")
            > (%(place)s::integer, %(item)s::uuid, %(past)s::text COLLATE "C")
    ORDER BY place, item, system COLLATE "C" LIMIT %(limit)s
)
SELECT p.place, p.item, p.system, p.source_id, c.id AS concept_id, c.revision AS concept_revision,
    c.pref_label, c.qualifier, c.definition, c.concept_class, a.id AS alignment_id, a.target_iri,
    a.target_label, a.target_version, a.relation_iri, a.confidence, a.origin_iri, a.rule_id,
    a.review_status_iri, a.revision, entry.description,
    a.id IS NOT NULL AND n.release_id IS NOT NULL AND entry.found IS NULL AS target_gone
FROM page p
    JOIN {SOURCES} c ON c.id = p.concept_id
    LEFT JOIN alignment a ON a.id = p.item
    LEFT JOIN active n ON n.system = p.system
    LEFT JOIN LATERAL (SELECT true AS found, e.description FROM ({_ENTRY}) AS e) AS entry ON true
ORDER BY p.place, p.item, p.system COLLATE "C"
"""  # noqa: S608 - fixed parts
_GONE = f"""
WITH active AS ({_ACTIVE})
SELECT a.id FROM alignment a JOIN active n USING (system)
WHERE a.id = ANY(%(alignments)s) AND NOT EXISTS ({_ENTRY})
"""  # noqa: S608 - fixed parts
_CONCEPT = f"""
SELECT id, revision, pref_label AS label, qualifier, definition, concept_class FROM {SOURCES} c WHERE id = %s
"""  # noqa: S608 - fixed parts
_COUNTS = f"""
{_WAITING}
SELECT system, count(*) FILTER (WHERE place < 4), count(*) FILTER (WHERE place = 4),
    count(*) FILTER (WHERE place = 5)
FROM waiting GROUP BY system
"""  # noqa: S608 - fixed parts
# Compiled, the query takes longer to prepare than to run
_NO_JIT = "SET LOCAL jit = off"


@dataclass(frozen=True)
class ReviewConcept:
    """The concept, or the occupation, as it is called now, at the ``revision`` a confirmation names."""

    id: UUID
    revision: int
    label: str
    qualifier: str
    definition: str | None
    concept_class: SourceClass


@dataclass(frozen=True)
class ReviewTarget:
    """The entry, its label and ``version`` as they were copied; the description is the active release's."""

    iri: str
    label: str
    version: str
    description: str | None


@dataclass(frozen=True)
class ReviewItem:
    """What there is to decide on: an alignment, or a case left open, which has none of what is None here.
    ``concept`` is what the ``source_id`` was merged into at last, itself where it was not. ``target_gone``:
    the system's active release does not know the target; not said where none is loaded. ``key``, to go on
    after, has ids alone: it goes into addresses and logs, where no label may."""

    key: str
    system: System
    concept: ReviewConcept
    source_id: UUID
    alignment_id: UUID | None
    target: ReviewTarget | None
    relation: str | None
    confidence: Decimal | None
    origin: str | None
    rule_id: str | None
    review_status: str | None
    revision: int | None
    target_gone: bool


@dataclass(frozen=True)
class ReviewCounts:
    """What waits for the editors in a system: proposals, confirmed alignments whose target is gone, cases
    left open."""

    unreviewed: int
    target_gone: int
    open: int


async def alignments_to_review(
    connection: psycopg.AsyncConnection, *, system: System | None, after: str | None, limit: int
) -> list[ReviewItem]:
    """The first ``limit`` past the key ``after`` of what waits for the editors, in ``system`` or all: the
    proposals - those of middle confidence first, where a look decides most, then the sure, the doubtful and
    those without one -, the confirmed alignments whose target is gone, and the cases left open. A target
    proposed to several concepts merged into one is there once, and not where a person decided on it for one
    of them. A case is open while its concept has no alignment there but rejected ones, unless the look-up
    found no candidate or the editors closed it (app/db/alignment_cases.py). What others decide moves nothing
    else: an item keeps its place while nobody decides on it. A proposal whose target is gone comes again
    among the confirmed ones once it is confirmed, also in the pages still to come: ``alignment_id`` tells it
    is the same. ValueError where ``after`` is no key."""
    place, item, past = (None, None, None) if after is None else read_key(after)
    values = _values(system) | {"place": place, "item": item, "past": past, "limit": limit}
    async with connection.transaction(), connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_NO_JIT)
        await rows.execute(_TO_REVIEW, values)
        return [_item(row) for row in await rows.fetchall()]


async def targets_gone(connection: psycopg.AsyncConnection, alignments: Collection[UUID]) -> set[UUID]:
    """Those of the alignments whose target is gone, as ``ReviewItem`` has it."""
    if not alignments:
        return set()
    cursor = await connection.execute(_GONE, _values(None) | {"alignments": list(alignments)})
    return {alignment for (alignment,) in await cursor.fetchall()}


async def concept_to_review(connection: psycopg.AsyncConnection, concept_id: UUID) -> ReviewConcept | None:
    """The concept itself, whatever it was merged into, or the occupation with its IRI; None for no such."""
    async with connection.cursor(row_factory=class_row(ReviewConcept)) as rows:
        await rows.execute(_CONCEPT, (concept_id,))
        return await rows.fetchone()


async def review_counts(connection: psycopg.AsyncConnection) -> dict[System, ReviewCounts]:
    """How much ``alignments_to_review`` has of each system in all, one with nothing too."""
    async with connection.transaction():
        await connection.execute(_NO_JIT)
        cursor = await connection.execute(_COUNTS, _values(None))
        found = {system: ReviewCounts(*counts) for system, *counts in await cursor.fetchall()}
    return {system: found.get(system, ReviewCounts(0, 0, 0)) for system in get_args(System)}


def _values(system: System | None) -> dict[str, Any]:
    systems = get_args(System)
    return {
        "system": system, "systems": list(systems), "namespaces": [target_iri(each, "") for each in systems],
        "likely": _LIKELY, "sure": _SURE, "human": HUMAN, "proposed": PROPOSED, "confirmed": CONFIRMED,
        "rejected": REJECTED,
    }  # fmt: skip


def read_key(key: str) -> tuple[int, UUID, str]:
    """The place, the id and the system a key is made of; ValueError where it is none."""
    place, item, system = key.split(".")
    if place not in _PLACES or system not in get_args(System):
        raise ValueError("no key of an item")
    return int(place), UUID(item), system


def _item(row: dict[str, Any]) -> ReviewItem:
    target = ReviewTarget(row["target_iri"], row["target_label"], row["target_version"], row["description"])
    return ReviewItem(
        key=f"{row['place']}.{row['item']}.{row['system']}",
        system=row["system"],
        concept=ReviewConcept(
            id=row["concept_id"],
            revision=row["concept_revision"],
            label=row["pref_label"],
            qualifier=row["qualifier"],
            definition=row["definition"],
            concept_class=row["concept_class"],
        ),
        source_id=row["source_id"],
        alignment_id=row["alignment_id"],
        target=None if row["alignment_id"] is None else target,
        relation=row["relation_iri"],
        confidence=row["confidence"],
        origin=row["origin_iri"],
        rule_id=row["rule_id"],
        review_status=row["review_status_iri"],
        revision=row["revision"],
        target_gone=row["target_gone"],
    )
