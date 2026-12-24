"""How a concept stands when the editors decide on it (plan M3b F1): read with the revision they saw it at,
what makes it one with another - of its class, language, label and qualifier, a competency of its operator
and its content -, the confirmed concept that is the same already, and the refusals the decisions share
(app/db/concept_review.py, concept_merging.py, concept_editing.py).

All of it under the concepts' lock (app/db/concepts.py, lock_concepts), which every writer of a concept takes
first: what is read here stays so until the decision is written.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.anchors import CV
from app.db.concepts import KEY_LIMIT, LABEL_LIMIT, ConceptClass, canonical
from app.db.decompositions import REJECTED
from app.db.editing import StaleRevision
from app.domain.concepts import label_key
from app.domain.text import storable
from app.vocab.form_values import FieldError

CONFIRMED: Final = CV + "rev_confirmed"
MANUAL: Final = CV + "meth_manual"
QUALIFIER_LIMIT: Final = 100  # signs, as the migration's check has them

State = Literal["proposed", "confirmed", "rejected", "merged"]
# A concept's: its class, language, label key and qualifier; a competency's: its class, its operator and what
# its content was merged into at last
Identity = tuple[Any, ...]

_STANDING = """
SELECT id, revision, concept_class, pref_label AS label, language, label_key, qualifier, definition,
    granularity_iri AS granularity, operator_iri, content_concept_id, review_status_iri AS review_status,
    home_document_id, merged_into_id, merge_id, updated_at
FROM concept WHERE id = ANY(%s)
"""
_LABELLED = """
SELECT c.concept_class, c.language, c.label_key, c.qualifier, c.id
FROM concept c JOIN unnest(%s::text[], %s::text[], %s::text[], %s::text[])
    AS named (concept_class, language, label_key, qualifier)
    USING (concept_class, language, label_key, qualifier)
WHERE c.home_document_id IS NULL AND c.merged_into_id IS NULL AND c.id IS DISTINCT FROM %s
"""
_COMPETENCIES = """
SELECT id, operator_iri, content_concept_id FROM concept
WHERE concept_class = 'competency' AND home_document_id IS NULL AND operator_iri = ANY(%s) ORDER BY id
"""
# The confirmed concepts a label names, by itself or beside another
_CARRYING = """
SELECT id FROM concept WHERE home_document_id IS NULL AND concept_class = %(class)s
    AND language = %(language)s AND label_key = %(former)s
UNION
SELECT c.id FROM concept_label l JOIN concept c ON c.id = l.concept_id
WHERE l.label_key = %(former)s AND l.language = %(language)s AND l.role IN ('alt', 'hidden')
    AND c.home_document_id IS NULL AND c.concept_class = %(class)s
"""
_NO_SECOND_NAME = """
DELETE FROM concept_label
WHERE concept_id = %(concept)s AND role = 'hidden' AND language = %(language)s AND label_key = %(key)s
"""
_KEEP_FORMER = """
INSERT INTO concept_label (concept_id, label, language, label_key, role)
SELECT %(concept)s, %(label)s, %(language)s, %(former)s, 'hidden'
WHERE NOT EXISTS (
    SELECT FROM concept_label WHERE concept_id = %(concept)s AND language = %(language)s
        AND label_key = %(former)s AND role IN ('alt', 'hidden')
)
"""
_GRANULARITY = """
SELECT FROM vocab_concept WHERE iri = %s AND scheme_iri = %s AND retired_in IS NULL
"""


class NoConcept(Exception):
    """There is no such concept (any more): a proposal goes with its document."""

    def __init__(self, concept_id: UUID) -> None:
        super().__init__(f"no concept {concept_id}")
        self.concept_id = concept_id


class StaleConcept(StaleRevision):
    """The concept stands at another revision than the decision was made on."""

    def __init__(self, concept_id: UUID, current: int) -> None:
        super().__init__(current)
        self.concept_id = concept_id


class ConceptDecided(Exception):
    """The concept's state does not allow what was asked: it is ``state`` already."""

    def __init__(self, concept_id: UUID, state: State) -> None:
        super().__init__(f"the concept {concept_id} is {state}")
        self.concept_id, self.state = concept_id, state


class ConceptExists(Exception):
    """``concept_id`` is that concept already: of the label and qualifier, or of the operator and content."""

    def __init__(self, concept_id: UUID) -> None:
        super().__init__(f"the concept {concept_id} is the same")
        self.concept_id = concept_id


@dataclass(frozen=True)
class Standing:
    """A concept's row; confirmed, and everyone's, where it has no home document."""

    id: UUID
    revision: int
    concept_class: ConceptClass
    label: str
    language: str
    label_key: str
    qualifier: str
    definition: str | None
    granularity: str | None
    operator_iri: str | None
    content_concept_id: UUID | None
    review_status: str
    home_document_id: UUID | None
    merged_into_id: UUID | None
    merge_id: UUID | None
    updated_at: datetime

    @property
    def state(self) -> State:
        if self.merged_into_id is not None:
            return "merged"
        if self.home_document_id is None:
            return "confirmed"
        return "rejected" if self.review_status == REJECTED else "proposed"


async def standing(connection: psycopg.AsyncConnection, ids: Collection[UUID]) -> dict[UUID, Standing]:
    """The concepts in the order of ``ids``; NoConcept for the first that is none."""
    async with connection.cursor(row_factory=class_row(Standing)) as rows:
        await rows.execute(_STANDING, (list(ids),))
        found = {row.id: row for row in await rows.fetchall()}
    for each in ids:
        if each not in found:
            raise NoConcept(each)
    return {each: found[each] for each in ids}


async def standing_at(
    connection: psycopg.AsyncConnection, revisions: Mapping[UUID, int], *allowed: State
) -> list[Standing]:
    """The concepts named, in that order, each at its revision and in a state ``allowed``, in any where none
    is named; NoConcept, StaleConcept or ConceptDecided for the first that is not."""
    rows = list((await standing(connection, revisions)).values())
    for row in rows:
        if row.revision != revisions[row.id]:
            raise StaleConcept(row.id, row.revision)
        allow(row, *allowed)
    return rows


def allow(row: Standing, *allowed: State) -> None:
    if allowed and row.state not in allowed:
        raise ConceptDecided(row.id, row.state)


async def identities(connection: psycopg.AsyncConnection, rows: Iterable[Standing]) -> dict[UUID, Identity]:
    """What makes each concept one with another."""
    rows = list(rows)
    ends = await canonical(connection, {row.content_concept_id for row in rows if row.content_concept_id})
    return {
        row.id: (row.concept_class, row.operator_iri, ends[row.content_concept_id])
        if row.content_concept_id is not None
        else (row.concept_class, row.language, row.label_key, row.qualifier)
        for row in rows
    }


async def confirmed_as(
    connection: psycopg.AsyncConnection, wanted: Collection[Identity], *, but: UUID | None = None
) -> dict[Identity, UUID]:
    """The confirmed concept of each identity that has one, itself merged into none, and another than
    ``but``."""
    found: dict[Identity, UUID] = {}
    if labelled := [each for each in wanted if each[0] != "competency"]:
        cursor = await connection.execute(
            _LABELLED, [*(list(column) for column in zip(*labelled, strict=True)), but]
        )
        found = {tuple(identity): concept for *identity, concept in await cursor.fetchall()}
    if operators := [each[1] for each in wanted if each[0] == "competency"]:
        cursor = await connection.execute(_COMPETENCIES, (operators,))
        rows = await cursor.fetchall()
        ends = await canonical(connection, {each for row, _, content in rows for each in (row, content)})
        for row, operator, content in rows:
            identity = ("competency", operator, ends[content])
            if identity in wanted and ends[row] != but:
                found.setdefault(identity, ends[row])
    return found


def named(label: str, qualifier: str) -> tuple[str, str, str]:
    """The label, its key and the qualifier as they are kept; FieldError where one is not."""
    label, qualifier = label.strip(), qualifier.strip()
    for key, text, limit in (("label", label, LABEL_LIMIT), ("qualifier", qualifier, QUALIFIER_LIMIT)):
        kept_text(key, text, limit)
    if qualifier and not any(sign.isalnum() for sign in qualifier):
        raise FieldError("qualifier", "required")  # one nobody sees tells no homonyms apart
    return label, key_of("label", label), qualifier


async def keep_former(connection: psycopg.AsyncConnection, row: Standing, key: str) -> None:
    """The label the concept had, ``row``, kept to find it by (skos:hiddenLabel) now that its key is ``key``:
    a document that says it would propose the concept anew. Not where another confirmed concept carries it,
    itself or by what was merged into it: that is the one it names."""
    if key == row.label_key:
        return
    values = {
        "concept": row.id, "class": row.concept_class, "language": row.language, "label": row.label,
        "former": row.label_key, "key": key,
    }  # fmt: skip
    await connection.execute(_NO_SECOND_NAME, values)
    cursor = await connection.execute(_CARRYING, values)
    ends = await canonical(connection, [each for (each,) in await cursor.fetchall()])
    if not set(ends.values()) - {row.id}:
        await connection.execute(_KEEP_FORMER, values)


def key_of(field: str, label: str) -> str:
    """The label's key (app/domain/concepts.py); FieldError where it has none, or one the table has no room
    for."""
    try:
        key = label_key(label)
    except ValueError as error:
        raise FieldError(field, "required") from error
    if len(key.encode()) > KEY_LIMIT:
        raise FieldError(field, "too_long")
    return key


def kept_text(field: str, text: str, limit: int) -> None:
    try:
        storable(text)
    except ValueError as error:
        raise FieldError(field, "not_storable") from error
    if len(text) > limit:
        raise FieldError(field, "too_long")


async def check_granularity(
    connection: psycopg.AsyncConnection, concept_class: ConceptClass, granularity: str | None
) -> None:
    """FieldError where a concept of the class has no granularity, or the list no such value (any more)."""
    if granularity is None:
        return
    kept_text("granularity", granularity, 2000)
    cursor = await connection.execute(_GRANULARITY, (granularity, CV + "ContentGranularities"))
    if concept_class != "content" or await cursor.fetchone() is None:
        raise FieldError("granularity", "not_offered")
