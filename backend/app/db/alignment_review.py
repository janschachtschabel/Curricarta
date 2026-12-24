"""The editors' decisions on alignments (plan M3c D1; migration alignment): one confirmed, rejected or taken
back (``review_alignment``), and one set by hand (``set_alignment``). What there is to decide on is told by
app/db/alignment_proposals.py; a case no entry fits is closed in app/db/alignment_cases.py. Who may decide is
the caller's to ask; the row keeps the role alone.

A verdict is of the row it was read from, whose source may have been merged into the concept shown: it goes
with that source where the merge is taken back, and the other concept may be offered the target anew. But a
concept is the same as one entry of a system at most, and of that all that was merged into it is one concept:
a second exact match is refused wherever in it the first one is, as it is read (app/db/alignments.py,
alignments_of). Two that a merge brought together stay until one of them is decided on otherwise.

An occupation with its IRI goes the same way (app/db/alignment_source.py): "concept" says either here.

Whoever aligns a concept to an entry does it for the name they saw: they say at which revision of the concept,
and a concept renamed since is told as stale. A rejection asks for none: it is easily taken back.

Every decision holds the concepts' lock, as the runs that propose do (app/db/alignments.py): a job's row and a
tree's lock are taken before it, never after. It is all or nothing, in a transaction of its own or within its
caller's.
"""

from collections.abc import Collection, Mapping, Sequence
from typing import Any, Final, Literal, LiteralString, NamedTuple
from uuid import UUID

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from app.db.alignment_again import EXACT, alignments_in, look_up_again
from app.db.alignment_source import AlignedSource, source_at, source_of
from app.db.alignments import AlignmentRow
from app.db.anchors import CV, new_entity
from app.db.concept_standing import (
    CONFIRMED,
    MANUAL,
    StaleConcept,
    kept_text,
)
from app.db.concepts import lock_concepts
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.editing import StaleRevision
from app.domain.alignment import System, source_hash, target_iri
from app.domain.text import UNSTORABLE
from app.vocab.form_values import FieldError

Verdict = Literal["confirmed", "rejected", "proposed"]  # proposed: a decision taken back

_STATUS: Final[dict[Verdict, str]] = {"confirmed": CONFIRMED, "rejected": REJECTED, "proposed": PROPOSED}

_ROW = """
SELECT id, source_id, system, target_iri, target_label, target_version, relation_iri AS relation,
    review_status_iri AS review_status, revision
FROM alignment
"""
_BY_ID = _ROW + "WHERE id = %s"
_BY_TARGET = _ROW + "WHERE source_id = %s AND system = %s AND target_iri = %s"
# How a concept matches an entry: the relations that are SKOS's own. The others of the list tell how one
# requirement stands to another, or are for an official list alone to say
_RELATIONS = """
SELECT iri FROM vocab_concept WHERE scheme_iri = %s AND retired_in IS NULL
    AND starts_with(properties -> 'https://w3id.org/wlo/curriculum/core#shortcut' -> 0 ->> 'iri',
        'http://www.w3.org/2004/02/skos/core#')
ORDER BY iri COLLATE "C"
"""
# Of the row's own source, as the index alignment_one_confirmed has it
_OWN_EXACT = """
SELECT id FROM alignment
WHERE source_id = %s AND system = %s AND target_iri <> %s AND review_status_iri = %s AND relation_iri = %s
"""
_DECIDE = """
UPDATE alignment SET review_status_iri = %(review_status)s, relation_iri = %(relation)s,
    target_label = %(target_label)s, target_version = %(target_version)s, reviewed_by_role = %(role)s,
    origin_iri = CASE WHEN relation_iri = %(relation)s THEN origin_iri ELSE %(human)s END,
    rule_id = CASE WHEN relation_iri = %(relation)s THEN rule_id END,
    method_iri = CASE WHEN relation_iri = %(relation)s THEN method_iri ELSE %(manual)s END,
    confidence = CASE WHEN relation_iri = %(relation)s THEN confidence END,
    revision = revision + 1, updated_at = clock_timestamp()
WHERE id = %(id)s RETURNING revision
"""
# ESCO's release has skills, occupations and ISCO groups: a competency is a skill, an occupation one of those
_TARGET = """
SELECT e.label AS target_label, r.version AS target_version FROM authority_source s
    JOIN authority_release r ON r.id = s.active_release_id
    JOIN authority_entry e ON e.release_id = r.id
WHERE s.source = %s AND e.id = %s AND (s.source <> 'esco' OR e.kind = %s)
"""
_SET = """
INSERT INTO alignment (id, source_id, system, target_iri, target_label, target_version, relation_scheme,
    relation_iri, origin_scheme, origin_iri, method_scheme, method_iri, review_status_scheme,
    review_status_iri, reviewed_by_role, source_hash)
VALUES (%(id)s, %(source)s, %(system)s, %(target)s, %(target_label)s, %(target_version)s,
    %(relations)s, %(relation)s, %(origins)s, %(human)s, %(methods)s, %(manual)s, %(statuses)s,
    %(confirmed)s, %(role)s, %(hash)s)
"""


class NoAlignment(Exception):
    """There is no such alignment (any more): a proposal nobody decided on goes where its concept has another
    label, or its item was decided on."""

    def __init__(self, alignment_id: UUID) -> None:
        super().__init__(f"no alignment {alignment_id}")
        self.alignment_id = alignment_id


class StaleAlignment(StaleRevision):
    """The alignment stands at another revision than the decision was made on."""

    def __init__(self, alignment_id: UUID, current: int) -> None:
        super().__init__(current)
        self.alignment_id = alignment_id


class ExactMatchExists(Exception):
    """The concept is the same as another entry of the system already, by the alignment ``alignment_id``: its
    own, or one of a concept that is the same since they were merged. That may be one that is not read, as the
    concept it was merged into has decided on that entry otherwise: then the entry wanted can still be set by
    hand (``set_alignment``) at the concept shown."""

    def __init__(self, alignment_id: UUID) -> None:
        super().__init__(f"the alignment {alignment_id} is the exact match")
        self.alignment_id = alignment_id


class UnknownTarget(Exception):
    """The system's active release has no such entry to align to, or the system none."""


class AlignmentSet(NamedTuple):
    id: UUID
    new: bool  # not where the concept had the entry already, whatever had been decided on it
    revision: int  # as it stands now


async def offered_relations(connection: psycopg.AsyncConnection) -> list[str]:
    """The relations (IRIs of cv:AlignmentRelations) an alignment may be given."""
    cursor = await connection.execute(_RELATIONS, (CV + "AlignmentRelations",))
    return [str(iri) for (iri,) in await cursor.fetchall()]


async def review_alignment(
    connection: psycopg.AsyncConnection, alignment_id: UUID, verdict: Verdict, *, revision: int,
    concept: tuple[UUID, int] | None, relation: str | None, role: str,
) -> int:  # fmt: skip
    """Decide on the alignment as it stood at ``revision``, or take the decision back; its revision after.
    With a confirmation go the ``concept`` it was shown at with that one's revision, which nothing else asks
    for, and the ``relation`` (an IRI of cv:AlignmentRelations), None for the one it has: another makes the
    alignment a person's, for good, and its rule and confidence go. One that stands so already stays as it is.
    Taken back, a decision hides no more what a concept merged into this one had: two exact matches may then
    stand at it, as after a merge.
    What is to be looked up again after it is said in app/db/alignment_again.py. NoAlignment, StaleAlignment,
    StaleConcept - merged since, too -, ExactMatchExists or FieldError, and then nothing is changed."""
    if verdict != "confirmed" and relation is not None:
        raise FieldError("relation", "not_offered")
    if verdict == "confirmed" and concept is None:
        raise FieldError("concept", "required")
    if relation is not None:
        await _check_relation(connection, relation)
    async with connection.transaction():
        await lock_concepts(connection)
        row = await _one(connection, _BY_ID, (alignment_id,))
        if row is None:
            raise NoAlignment(alignment_id)
        if row["revision"] != revision:
            raise StaleAlignment(alignment_id, row["revision"])
        shown = await source_of(connection, row["source_id"])
        # by its id, too: what it was merged into since may have the same revision
        if verdict == "confirmed" and concept != (shown.id, shown.revision):
            raise StaleConcept(shown.id, shown.revision)
        return await _decide(connection, shown, row, verdict, relation or row["relation"], role)


async def set_alignment(
    connection: psycopg.AsyncConnection, concept_id: UUID, system: System, entry_id: str, relation: str, *,
    concept_revision: int, role: str,
) -> AlignmentSet:  # fmt: skip
    """Align the confirmed concept, or the occupation, seen at ``concept_revision``, to the entry a person
    chose from the system's active release, confirmed; its alignment, whether that is a new one, and its
    revision. One the concept has already is confirmed with ``relation`` as in a review, its label and version
    as they are now, also where it was rejected: this overrides that, unasked. One of a concept merged
    into it is that one's, and stays beside; two exact matches may stand at the concept once the
    decision that hides that one's is taken back, as after a merge. NoConcept, StaleConcept, ConceptDecided
    (it is not confirmed, or merged), UnknownTarget, ExactMatchExists or FieldError - a concept of its
    class is not aligned to the system -, and then nothing is changed."""
    await _check_relation(connection, relation)
    async with connection.transaction():
        await lock_concepts(connection)
        concept = await source_at(connection, concept_id, concept_revision)
        kind = "occupation" if concept.concept_class == "occupation" else "skill"
        # its texts are of one release, read in one statement: one that takes over meanwhile changes neither
        wanted = (system, entry_id, kind)
        entry = None if UNSTORABLE.search(entry_id) else await _one(connection, _TARGET, wanted)
        if entry is None:
            raise UnknownTarget(f"no such entry of {system}")
        target = target_iri(system, entry_id)
        row = await _one(connection, _BY_TARGET, (concept_id, system, target))
        if row is not None:
            revision = await _decide(connection, concept, row, "confirmed", relation, role, entry)
            return AlignmentSet(row["id"], False, revision)
        before = await alignments_in(connection, concept_id, system)
        await _check_exact(connection, before, concept_id, system, target, relation)
        made = await new_entity(connection, "alignment")
        values = entry | {
            "id": made, "source": concept_id, "system": system, "target": target,
            "relations": CV + "AlignmentRelations", "relation": relation, "origins": CV + "Origins",
            "human": HUMAN, "methods": CV + "Methods", "manual": MANUAL, "statuses": CV + "ReviewStatuses",
            "confirmed": CONFIRMED, "role": role, "hash": source_hash(concept.label, concept.qualifier),
        }  # fmt: skip
        try:
            await connection.execute(_SET, values)
        except errors.CheckViolation as error:
            if error.diag.constraint_name != "alignment_fits":
                raise
            raise FieldError("system", "not_offered") from error
        await look_up_again(connection, concept, system, before)
        return AlignmentSet(made, True, 1)


async def _decide(
    connection: psycopg.AsyncConnection, concept: AlignedSource, row: dict[str, Any], verdict: Verdict,
    relation: str, role: str, entry: dict[str, Any] | None = None,
) -> int:  # fmt: skip
    """Write the verdict to the alignment ``row``, shown at ``concept``, and the texts of its ``entry`` where
    they were read anew; its revision after."""
    decided = row | (entry or {}) | {"review_status": _STATUS[verdict], "relation": relation}
    if decided == row:
        return int(row["revision"])
    system: System = row["system"]
    before = await alignments_in(connection, concept.id, system)
    if verdict == "confirmed":
        await _check_exact(connection, before, row["source_id"], system, row["target_iri"], relation)
    decided |= {
        "human": HUMAN, "manual": MANUAL,
        "role": None if verdict == "proposed" else role,  # taken back, nobody has decided
    }  # fmt: skip
    after = await _one(connection, _DECIDE, decided)
    assert after is not None  # noqa: S101 - read above, under the lock its deletion takes
    await look_up_again(connection, concept, system, before)
    return int(after["revision"])


async def _check_exact(
    connection: psycopg.AsyncConnection, read: Collection[AlignmentRow], source: UUID, system: System,
    target: str, relation: str,
) -> None:  # fmt: skip
    """ExactMatchExists where ``relation`` would make a second one, among those ``read`` at the concept or of
    the ``source`` itself."""
    if relation != EXACT:
        return
    for row in read:
        if row.target_iri != target and (row.review_status, row.relation) == (CONFIRMED, EXACT):
            raise ExactMatchExists(row.id)
    if own := await _one(connection, _OWN_EXACT, (source, system, target, CONFIRMED, EXACT)):
        raise ExactMatchExists(own["id"])


async def _check_relation(connection: psycopg.AsyncConnection, relation: str) -> None:
    kept_text("relation", relation, 2000)
    if relation not in await offered_relations(connection):
        raise FieldError("relation", "not_offered")


async def _one(
    connection: psycopg.AsyncConnection, query: LiteralString, values: Sequence[object] | Mapping[str, object]
) -> dict[str, Any] | None:
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(query, values)
        return await rows.fetchone()
