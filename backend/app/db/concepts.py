"""The concepts documents speak of (plan M3b B1; migration concept): proposed in a document, one row a label
there however many propose it (``propose``), followed to what the editors merged them into (``canonical``)
and found by what names them (``by_label``). Reviewed - confirmed, rejected, merged - in
app/db/concept_review.py.

A document's proposals are its own: no read here names another document's to it. One the editors merged into a
confirmed concept leads there by its label, and only that concept is shown.
"""

from collections.abc import Collection
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, Final, Literal
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.anchors import CV, new_entity
from app.domain.concepts import label_key
from app.domain.text import storable

ConceptClass = Literal["content", "competency", "area"]
LABEL_LIMIT: Final = 500  # signs of a label and bytes of its key, as the migration's checks have them
KEY_LIMIT: Final = 2000

# The document's competencies of an operator, those first the editors decided on: rejected, then merged
_COMPETENCIES = """
SELECT id, content_concept_id FROM concept
WHERE home_document_id = %(document)s AND concept_class = 'competency' AND operator_iri = %(operator)s
ORDER BY review_status_iri <> 'https://w3id.org/wlo/curriculum/vocab#rev_rejected', merged_into_id IS NULL, id
"""
_LABELLED = """
SELECT id FROM concept
WHERE home_document_id = %(document)s AND concept_class = %(class)s
    AND language = %(language)s AND label_key = %(key)s AND qualifier = ''
"""
_PROPOSE = """
INSERT INTO concept (id, home_document_id, concept_class, pref_label, language, label_key, qualifier,
    granularity_scheme, granularity_iri, operator_iri, content_concept_id, origin_scheme, origin_iri, rule_id,
    method_scheme, method_iri, review_status_scheme, review_status_iri, confidence, run_id)
VALUES (%(id)s, %(document)s, %(class)s, %(label)s, %(language)s, %(key)s, %(qualifier)s,
    CASE WHEN %(granularity)s::text IS NOT NULL THEN %(granularities)s END, %(granularity)s, %(operator)s,
    %(content)s, %(origins)s, %(origin)s, %(rule)s, %(methods)s, %(method)s, %(statuses)s, %(proposed)s,
    %(confidence)s, %(run)s)
"""
_CANONICAL = """
WITH RECURSIVE up (id, reached) AS (
    SELECT id, id FROM concept WHERE id = ANY(%s)
    UNION ALL
    SELECT up.id, c.merged_into_id FROM up JOIN concept c ON c.id = up.reached
    WHERE c.merged_into_id IS NOT NULL
)
SELECT up.id, up.reached FROM up JOIN concept c ON c.id = up.reached WHERE c.merged_into_id IS NULL
"""
_ENDS = """
WITH RECURSIVE up (id, reached, next, rejected) AS (
    SELECT id, id, merged_into_id, review_status_iri = 'https://w3id.org/wlo/curriculum/vocab#rev_rejected'
    FROM concept WHERE id = ANY(%s)
    UNION ALL
    SELECT up.id, c.id, c.merged_into_id,
        c.review_status_iri = 'https://w3id.org/wlo/curriculum/vocab#rev_rejected'
    FROM up JOIN concept c ON c.id = up.next WHERE NOT up.rejected
)
SELECT id, reached, rejected FROM up WHERE rejected OR next IS NULL
"""
# The confirmed concepts a label stands for, and the document's own that had it before they were renamed, and
# whether a merge or such a former label (role hidden, app/db/concept_names.py) led there. What the editors
# rejected and merged leads nowhere; nor does a homonym with a qualifier, but one everybody or the document
# sees leaves it open which is meant
_LED_TO = """
WITH RECURSIVE up (reached, led, bare, former) AS (
    SELECT id, false, qualifier = '', false FROM concept
    WHERE concept_class = %(class)s AND language = %(language)s AND label_key = %(key)s AND (
        home_document_id IS NULL
        OR (merged_into_id IS NOT NULL AND (qualifier = '' OR home_document_id = %(document)s))
    )
    UNION
    SELECT c.id, true, true, true FROM concept_label l JOIN concept c ON c.id = l.concept_id
    WHERE l.label_key = %(key)s AND l.language = %(language)s AND l.role = 'hidden'
        AND c.concept_class = %(class)s AND (
            c.home_document_id IS NULL OR c.home_document_id = %(document)s OR c.merged_into_id IS NOT NULL
        )
    UNION
    SELECT c.merged_into_id, up.bare, up.bare, up.former FROM up JOIN concept c ON c.id = up.reached
    WHERE c.merged_into_id IS NOT NULL
        AND c.review_status_iri <> 'https://w3id.org/wlo/curriculum/vocab#rev_rejected'
)
SELECT c.id, bool_or(up.led) FROM up JOIN concept c ON c.id = up.reached
WHERE c.merged_into_id IS NULL
    AND (c.home_document_id IS NULL OR (up.former AND c.home_document_id = %(document)s))
GROUP BY c.id
"""
_BY_LABEL = """
WITH RECURSIVE named (key, id, bare) AS (
    SELECT label_key, id, qualifier = '' FROM concept
    WHERE label_key = ANY(%(keys)s) AND language = %(language)s
    UNION
    SELECT l.label_key, l.concept_id, true FROM concept_label l JOIN concept c ON c.id = l.concept_id
    WHERE l.label_key = ANY(%(keys)s) AND l.language = %(language)s AND (
        l.role = 'alt' OR (l.role = 'hidden' AND (NOT %(told)s OR c.home_document_id = %(document)s))
    )
), led (key, id) AS (  -- from what other documents proposed, never shown itself
    SELECT n.key, c.merged_into_id FROM named n JOIN concept c ON c.id = n.id
    WHERE n.bare AND NOT %(told)s AND c.home_document_id <> %(document)s AND c.merged_into_id IS NOT NULL
        AND c.review_status_iri <> 'https://w3id.org/wlo/curriculum/vocab#rev_rejected'
    UNION
    SELECT l.key, c.merged_into_id FROM led l JOIN concept c ON c.id = l.id
    WHERE c.merged_into_id IS NOT NULL
        AND c.review_status_iri <> 'https://w3id.org/wlo/curriculum/vocab#rev_rejected'
), found (key, id) AS (
    SELECT key, id FROM named
    UNION
    SELECT l.key, l.id FROM led l JOIN concept c ON c.id = l.id WHERE c.merged_into_id IS NULL
)
SELECT found.key AS found_by, c.id, c.concept_class, c.pref_label AS label, c.language, c.qualifier,
    c.granularity_iri AS granularity, c.operator_iri, c.content_concept_id, c.origin_iri AS origin,
    c.method_iri AS method, c.review_status_iri AS review_status, c.confidence, c.home_document_id,
    c.merged_into_id, c.iri, c.revision
FROM found JOIN concept c ON c.id = found.id
WHERE c.home_document_id IS NULL OR c.home_document_id = %(document)s
ORDER BY c.id
"""


@dataclass(frozen=True)
class NewConcept:
    """A concept as it is proposed: the values of lists by their IRIs. A competency has its operator and
    its content, a content its granularity where it is known; ``rule_id`` names the rule where the origin is
    one."""

    concept_class: ConceptClass
    label: str
    origin: str
    method: str
    language: str = "de"
    granularity: str | None = None
    operator_iri: str | None = None
    content_concept_id: UUID | None = None
    rule_id: str | None = None
    confidence: Decimal | None = None
    run_id: UUID | None = None


@dataclass(frozen=True)
class ConceptRow:
    """A concept as it stands, and the key it was found by; confirmed where it has no home document."""

    found_by: str
    id: UUID
    concept_class: ConceptClass
    label: str
    language: str
    qualifier: str
    granularity: str | None
    operator_iri: str | None
    content_concept_id: UUID | None
    origin: str
    method: str
    review_status: str
    confidence: Decimal | None
    home_document_id: UUID | None
    merged_into_id: UUID | None
    iri: str | None
    revision: int


@dataclass(frozen=True)
class End:
    """Where a concept leads: itself or what it was merged into at last - or the first of these the editors
    ``rejected``, which leads no further."""

    id: UUID
    rejected: bool


async def lock_concepts(connection: psycopg.AsyncConnection) -> None:
    """Wait for, then hold until the transaction ends, the lock all writes to concepts share (migration
    concept) - taken before any row of theirs is written, and after the tree's lock where both are held
    (app/db/nodes.py, lock_tree); within a transaction alone."""
    await connection.execute("SELECT lock_concepts()")


def checked_label(label: str) -> str:
    """The key of a concept's label; ValueError where it is none the table keeps - of signs alone, over
    ``LABEL_LIMIT``, with a NUL."""
    storable(label)
    key = label_key(label)
    if len(label) > LABEL_LIMIT or len(key.encode()) > KEY_LIMIT:
        raise ValueError(f"a concept's label has at most {LABEL_LIMIT} signs, not {len(label)}")
    return key


async def propose(connection: psycopg.AsyncConnection, document_id: UUID, concept: NewConcept) -> UUID:
    """The document's proposal of this concept, made where it has none: of a competency's operator and
    what its content was merged into at last, else of the class, the language and the label's key, without a
    qualifier. One the editors rejected is returned too, itself or the first on the way its merges lead: the
    caller asks for it (``led_to``). A label merged away, or given up when its concept was renamed, is not
    proposed again, unless it needed a qualifier: what it leads to is returned - for another document's or a
    confirmed concept's label only where that is one confirmed concept alone. A merged competency is returned
    itself, for the caller to follow by ``canonical``: where merging made several one, a rejected one goes
    first, then a merged one, then the oldest. Holds ``lock_concepts``: of two sessions proposing the same the
    second finds the first's.
    ValueError as ``checked_label``."""
    values = {
        "document": document_id, "class": concept.concept_class, "language": concept.language,
        "key": checked_label(concept.label), "operator": concept.operator_iri,
    }  # fmt: skip
    async with connection.transaction():
        await lock_concepts(connection)
        if concept.content_concept_id is not None:
            standing = await _competency(connection, values, concept.content_concept_id)
        else:
            cursor = await connection.execute(_LABELLED, values)
            if (found := await cursor.fetchone()) is not None:
                standing = (await led_to(connection, found))[found[0]].id
            else:
                cursor = await connection.execute(_LED_TO, values)
                ends: list[tuple[UUID, bool]] = await cursor.fetchall()
                standing = ends[0][0] if len(ends) == 1 and ends[0][1] else None
        if standing is not None:
            return standing
        return await propose_anew(connection, document_id, concept)


async def propose_anew(
    connection: psycopg.AsyncConnection, document_id: UUID, concept: NewConcept, *, qualifier: str = ""
) -> UUID:
    """The document's proposal of this concept, made whatever else its label leads to. For who looked for one
    before, under ``lock_concepts`` in the same transaction: the document has none of label and qualifier."""
    made = await new_entity(connection, "concept")
    values = {
        "id": made, "document": document_id, "class": concept.concept_class, "label": concept.label,
        "language": concept.language, "key": checked_label(concept.label), "qualifier": qualifier,
        "granularity": concept.granularity, "granularities": CV + "ContentGranularities",
        "operator": concept.operator_iri, "content": concept.content_concept_id, "origins": CV + "Origins",
        "origin": concept.origin, "rule": concept.rule_id, "methods": CV + "Methods",
        "method": concept.method, "statuses": CV + "ReviewStatuses", "proposed": CV + "rev_proposed",
        "confidence": concept.confidence, "run": concept.run_id,
    }  # fmt: skip
    await connection.execute(_PROPOSE, values)
    return made


async def _competency(
    connection: psycopg.AsyncConnection, values: dict[str, Any], content: UUID
) -> UUID | None:
    """The document's competency of the operator and of ``content``, or of one that is the same by now."""
    cursor = await connection.execute(_COMPETENCIES, values)
    rows: list[tuple[UUID, UUID]] = await cursor.fetchall()
    ends = await canonical(connection, {content, *(of for _, of in rows)})
    return next((row for row, of in rows if ends[of] == ends.get(content)), None)


async def canonical(connection: psycopg.AsyncConnection, ids: Collection[UUID]) -> dict[UUID, UUID]:
    """What each concept of ``ids`` was merged into at last, itself where it was not; an id of no concept is
    left out."""
    cursor = await connection.execute(_CANONICAL, (list(ids),))
    return dict(await cursor.fetchall())


async def led_to(connection: psycopg.AsyncConnection, ids: Collection[UUID]) -> dict[UUID, End]:
    """Where each concept of ``ids`` leads; an id of no concept is left out."""
    cursor = await connection.execute(_ENDS, (list(ids),))
    return {concept: End(reached, rejected) for concept, reached, rejected in await cursor.fetchall()}


async def by_label(
    connection: psycopg.AsyncConnection, document_id: UUID, keys: Collection[str], language: str = "de",
    *, told: bool = False,
) -> dict[str, list[ConceptRow]]:  # fmt: skip
    """The concepts each key of ``keys`` (app/domain/concepts.py, ``label_key``) names in ``language``, none
    where it names none: the confirmed ones and the document's own proposals, by their label or another that
    names them alone - never by an ambiguous one, a context's or a counter term. As they stand, the rejected
    and the merged ones among them: a proposal merged into the confirmed concept of its label is found beside
    it, and ``canonical`` tells the two are one. For another document's merged proposal stands the confirmed
    concept it leads to, if it leads to one and needed no qualifier. With ``told`` neither that is
    found nor a confirmed concept by its former name: either may be a private document's word, which its
    readers alone are told (app/api/concepts.py). A competency's content is what that was merged into at
    last."""
    named: dict[str, list[ConceptRow]] = {key: [] for key in keys}
    async with connection.cursor(row_factory=class_row(ConceptRow)) as rows:
        asked = {"keys": list(named), "language": language, "document": document_id, "told": told}
        await rows.execute(_BY_LABEL, asked)
        for row in await rows.fetchall():
            named[row.found_by].append(row)
    contents = {row.content_concept_id for rows in named.values() for row in rows if row.content_concept_id}
    if ends := await canonical(connection, contents) if contents else {}:
        for key, found in named.items():
            named[key] = [
                replace(row, content_concept_id=ends.get(row.content_concept_id)) if row.content_concept_id
                else row for row in found
            ]  # fmt: skip
    return named
