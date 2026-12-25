"""What the editors change of a concept (plan M3b F1; migration concept): how it is called, its other names,
what is broader than it, how fine it is and its definition. A confirmed concept keeps its IRI, whatever it is
called, and stays confirmed; the label it had goes on finding it; a proposal stays one. A change makes the
concept the editors' - its origin theirs, its rule's name gone, no confidence -, as a node's does
(app/db/editing.py), and one that changes nothing leaves it as it was. Under the concepts' lock, as every
decision (app/db/concept_standing.py).
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, TypedDict, get_args
from uuid import UUID

import psycopg
from psycopg import errors

from app.db.anchors import CV
from app.db.concept_names import keep_former, take_name
from app.db.concept_standing import (
    MANUAL,
    ConceptExists,
    Standing,
    check_granularity,
    confirmed_as,
    kept_text,
    key_of,
    named,
    standing,
    standing_at,
)
from app.db.concepts import LABEL_LIMIT, lock_concepts
from app.db.decompositions import HUMAN
from app.vocab.form_values import FieldError

LabelRole = Literal["alt", "hidden", "ambiguous", "context", "counter"]
DEFINITION_LIMIT: Final = 5000  # signs, as the migration's check has them

# A document's other concept of the label, decided on or not
_PROPOSED_AS = """
SELECT id FROM concept WHERE home_document_id = %s AND concept_class = %s AND language = %s AND label_key = %s
    AND qualifier = %s AND id <> %s
"""
_EDIT = """
UPDATE concept SET pref_label = %(label)s, label_key = %(key)s, qualifier = %(qualifier)s,
    definition = %(definition)s,
    granularity_scheme = CASE WHEN %(granularity)s::text IS NOT NULL THEN %(granularities)s END,
    granularity_iri = %(granularity)s, origin_iri = %(human)s, rule_id = NULL, method_iri = %(manual)s,
    confidence = NULL, revision = revision + 1, updated_at = clock_timestamp()
WHERE id = %(id)s
"""
_LABELS = "SELECT label, role, language FROM concept_label WHERE concept_id = %s"
_ADD_LABEL = """
INSERT INTO concept_label (concept_id, label, role, language, label_key) VALUES (%s, %s, %s, %s, %s)
"""
_BROADER = "SELECT broader_id FROM concept_broader WHERE concept_id = %s"


@dataclass(frozen=True)
class ConceptLabel:
    """Another name of a concept (migration concept, concept_label)."""

    label: str
    role: LabelRole
    language: str = "de"


class ConceptChange(TypedDict, total=False):
    """The fields to change, each as it is to be after; one not named stays. ``labels`` and ``broader`` are
    all there are to be - but the label a concept had, kept when it is renamed (app/db/concept_names.py)."""

    label: str
    qualifier: str
    labels: Sequence[ConceptLabel]
    broader: Collection[UUID]
    granularity: str | None
    definition: str | None


class BroaderRing(Exception):
    """The concept would be broader than itself."""


class BroaderUnfit(Exception):
    """A proposal does not lie under another document's."""


async def edit_concept(
    connection: psycopg.AsyncConnection, concept_id: UUID, revision: int, change: ConceptChange
) -> int:
    """Change the concept, seen at ``revision``; its revision after. NoConcept - for one named as broader too
    -, StaleConcept, ConceptDecided (rejected or merged: taken out again first), FieldError, ConceptExists
    (for a proposal its document's other one of the label, decided on or not), BroaderRing or BroaderUnfit,
    and then nothing is changed."""
    async with connection.transaction():
        await lock_concepts(connection)
        (row,) = await standing_at(connection, {concept_id: revision}, "proposed", "confirmed")
        values = await _checked(connection, row, change)
        edited = values != {
            "label": row.label, "key": row.label_key, "qualifier": row.qualifier,
            "granularity": row.granularity, "definition": row.definition,
        }  # fmt: skip
        if "labels" in change:
            edited |= await _set_labels(connection, concept_id, change["labels"])
        if "broader" in change:
            edited |= await _set_broader(connection, concept_id, set(change["broader"]))
        if not edited:
            return revision
        fixed = {"granularities": CV + "ContentGranularities", "human": HUMAN, "manual": MANUAL}
        await connection.execute(_EDIT, values | fixed | {"id": concept_id})
        if row.home_document_id is None and values["key"] != row.label_key:
            await take_name(connection, row, values["key"], concept_id, qualifier=values["qualifier"])
        await keep_former(connection, row, values["key"])
        return revision + 1


async def _checked(
    connection: psycopg.AsyncConnection, row: Standing, change: ConceptChange
) -> dict[str, Any]:
    label, key, qualifier = row.label, row.label_key, row.qualifier
    if "label" in change or "qualifier" in change:
        label, key, qualifier = named(change.get("label", label), change.get("qualifier", qualifier), row)
    if row.concept_class != "competency" and (key, qualifier) != (row.label_key, row.qualifier):
        identity = (row.concept_class, row.language, key, qualifier)
        if row.home_document_id is None:
            other = (await confirmed_as(connection, {identity})).get(identity)
        else:
            cursor = await connection.execute(_PROPOSED_AS, (row.home_document_id, *identity, row.id))
            other = found[0] if (found := await cursor.fetchone()) is not None else None
        if other is not None:
            raise ConceptExists(other, "name" if row.home_document_id is None else "proposal")
    granularity = change.get("granularity", row.granularity)
    if granularity != row.granularity:
        await check_granularity(connection, row.concept_class, granularity)
    definition = (change.get("definition", row.definition) or "").strip() or None
    kept_text("definition", definition or "", DEFINITION_LIMIT)
    return {
        "label": label, "key": key, "qualifier": qualifier, "granularity": granularity,
        "definition": definition,
    }  # fmt: skip


async def _set_labels(
    connection: psycopg.AsyncConnection, concept_id: UUID, labels: Sequence[ConceptLabel]
) -> bool:
    """Whether the concept's other names became others."""
    wanted: dict[tuple[str, str, str], str] = {}
    for each in labels:
        label = each.label.strip()
        kept_text("labels", label, LABEL_LIMIT)
        kept_text("labels", each.language, 35)
        if each.role not in get_args(LabelRole):
            raise FieldError("labels", "not_offered")
        wanted[(label, each.role, each.language)] = key_of("labels", label)
    cursor = await connection.execute(_LABELS, (concept_id,))
    if set(await cursor.fetchall()) == wanted.keys():
        return False
    await connection.execute("DELETE FROM concept_label WHERE concept_id = %s", (concept_id,))
    try:
        for name, key in wanted.items():
            await connection.execute(_ADD_LABEL, (concept_id, *name, key))
    except errors.CheckViolation as error:  # all else is checked above
        raise FieldError("labels", "not_offered") from error
    return True


async def _set_broader(connection: psycopg.AsyncConnection, concept_id: UUID, broader: set[UUID]) -> bool:
    """Whether other concepts came to be broader than this one."""
    cursor = await connection.execute(_BROADER, (concept_id,))
    there = {each for (each,) in await cursor.fetchall()}
    if there == broader:
        return False
    await standing(connection, broader - there)
    await connection.execute(
        "DELETE FROM concept_broader WHERE concept_id = %s AND broader_id <> ALL(%s)",
        (concept_id, list(broader)),
    )
    try:
        await connection.execute(
            "INSERT INTO concept_broader (concept_id, broader_id) SELECT %s, unnest(%s::uuid[])",
            (concept_id, list(broader - there)),
        )
    except errors.CheckViolation as error:
        if error.diag.constraint_name == "concept_broader_fits":
            raise BroaderUnfit("a proposal lies under no other document's") from error
        raise BroaderRing("the concept would be broader than itself") from error
    return True
