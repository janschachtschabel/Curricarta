"""The editors' decisions on alignments (plan M3c D1; migration alignment): one confirmed, rejected or taken
back (``review_alignment``), and one set by hand (``set_alignment``). What there is to decide on is told by
app/db/alignment_proposals.py. Who may decide is the caller's to ask; the row keeps the role alone.

A verdict is of the row it was read from, whose source may have been merged into the concept shown: it goes
with that source where the merge is taken back, and the other concept may be offered the target anew. But a
concept is the same as one entry of a system at most, and of that all that was merged into it is one concept:
a second exact match is refused wherever in it the first one is. Two that a merge brought together stay until
one of them is decided on otherwise.

Every decision holds the concepts' lock, as the runs that propose do (app/db/alignments.py): a job's row and a
tree's lock are taken before it, never after. It is all or nothing, in a transaction of its own or within its
caller's.
"""

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any, Final, Literal, LiteralString
from uuid import UUID

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from app.db.anchors import CV, new_entity
from app.db.concept_standing import CONFIRMED, MANUAL, allow, kept_text, standing
from app.db.concepts import canonical, lock_concepts
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.editing import StaleRevision
from app.domain.alignment import System, target_iri
from app.domain.text import UNSTORABLE
from app.vocab.form_values import FieldError

Verdict = Literal["confirmed", "rejected", "proposed"]  # proposed: a decision taken back

EXACT: Final = CV + "rel_exactMatch"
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
_RELATION = """
SELECT FROM vocab_concept WHERE iri = %s AND scheme_iri = %s AND retired_in IS NULL
    AND starts_with(properties -> 'https://w3id.org/wlo/curriculum/core#shortcut' -> 0 ->> 'iri',
        'http://www.w3.org/2004/02/skos/core#')
"""
_GROUP = """
WITH RECURSIVE same (id) AS (
    SELECT %s::uuid UNION SELECT c.id FROM concept c JOIN same ON c.merged_into_id = same.id
)
SELECT id FROM same
"""
_OTHER_EXACT = """
SELECT id FROM alignment
WHERE source_id = ANY(%s) AND system = %s AND target_iri <> %s
    AND review_status_iri = %s AND relation_iri = %s
ORDER BY id LIMIT 1
"""
_DECIDE = """
UPDATE alignment SET review_status_iri = %(status)s, relation_iri = %(relation)s,
    target_label = %(target_label)s, target_version = %(target_version)s, reviewed_by_role = %(role)s,
    origin_iri = CASE WHEN relation_iri = %(relation)s THEN origin_iri ELSE %(human)s END,
    rule_id = CASE WHEN relation_iri = %(relation)s THEN rule_id END,
    method_iri = CASE WHEN relation_iri = %(relation)s THEN method_iri ELSE %(manual)s END,
    confidence = CASE WHEN relation_iri = %(relation)s THEN confidence END,
    revision = revision + 1, updated_at = clock_timestamp()
WHERE id = %(id)s RETURNING revision
"""
# ESCO's release has occupations and ISCO groups, too: a competency is none of them
_TARGET = """
SELECT e.label, r.version FROM authority_source s
    JOIN authority_release r ON r.id = s.active_release_id
    JOIN authority_entry e ON e.release_id = r.id
WHERE s.source = %s AND e.id = %s AND (s.source <> 'esco' OR e.kind = 'skill')
"""
_SET = """
INSERT INTO alignment (id, source_id, system, target_iri, target_label, target_version, relation_scheme,
    relation_iri, origin_scheme, origin_iri, method_scheme, method_iri, review_status_scheme,
    review_status_iri, reviewed_by_role, source_hash)
VALUES (%(id)s, %(source)s, %(system)s, %(target)s, %(target_label)s, %(target_version)s,
    %(relations)s, %(relation)s, %(origins)s, %(human)s, %(methods)s, %(manual)s, %(statuses)s,
    %(confirmed)s, %(role)s, %(hash)s)
"""
# What was looked up in the GND by another item, or by none
_GND_DUE = "DELETE FROM alignment_lookup WHERE source_id = ANY(%s) AND system = 'gnd'"
_GND_OF_ITEM = """
DELETE FROM alignment WHERE source_id = ANY(%s) AND system = 'gnd' AND rule_id = 'n2.item' AND revision = 1
    AND review_status_iri = %s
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
    own, or one of a concept that is the same since they were merged."""

    def __init__(self, alignment_id: UUID) -> None:
        super().__init__(f"the alignment {alignment_id} is the exact match")
        self.alignment_id = alignment_id


class UnknownTarget(Exception):
    """The system's active release has no such entry to align to, or the system none."""


async def review_alignment(
    connection: psycopg.AsyncConnection, alignment_id: UUID, verdict: Verdict, *, revision: int,
    relation: str | None, role: str,
) -> int:  # fmt: skip
    """Decide on the alignment as it stood at ``revision``, or take the decision back; its revision after.
    With a confirmation goes the ``relation`` (an IRI of cv:AlignmentRelations), None for the one it has:
    another makes the alignment a person's, for good, and its rule and confidence go. One that stands so
    already stays as it is. A decision on a Wikidata item makes the GND due for its concept, whose records are
    found by the item: the untouched proposals found so go, one confirmed stays. NoAlignment, StaleAlignment,
    ExactMatchExists or FieldError, and then nothing is changed."""
    if relation is not None:
        if verdict != "confirmed":
            raise FieldError("relation", "not_offered")
        await _check_relation(connection, relation)
    async with connection.transaction():
        await lock_concepts(connection)
        row = await _one(connection, _BY_ID, (alignment_id,))
        if row is None:
            raise NoAlignment(alignment_id)
        if row["revision"] != revision:
            raise StaleAlignment(alignment_id, row["revision"])
        return await _decide(connection, row, verdict, relation or row["relation"], role)


async def set_alignment(
    connection: psycopg.AsyncConnection, concept_id: UUID, system: System, entry_id: str, relation: str, *,
    role: str,
) -> UUID:  # fmt: skip
    """Align the confirmed concept to the entry a person chose from the system's active release, confirmed;
    the alignment's id. One the concept has already, rejected or not, is confirmed with ``relation`` as in a
    review, its label and version as they are now; one of a concept merged into it is that one's, and stays
    beside. GND as in ``review_alignment``. NoConcept, ConceptDecided (it is not confirmed, or merged),
    UnknownTarget, ExactMatchExists or FieldError - a concept of its class is not aligned to the system -, and
    then nothing is changed."""
    await _check_relation(connection, relation)
    async with connection.transaction():
        await lock_concepts(connection)
        concept = (await standing(connection, [concept_id]))[concept_id]
        allow(concept, "confirmed")
        # its texts are copied as they are read here: a release that takes over meanwhile changes neither
        entry = None if UNSTORABLE.search(entry_id) else await _one(connection, _TARGET, (system, entry_id))
        if entry is None:
            raise UnknownTarget(f"no such entry of {system}")
        target = target_iri(system, entry_id)
        copied = {"target_label": entry["label"], "target_version": entry["version"]}
        row = await _one(connection, _BY_TARGET, (concept_id, system, target))
        if row is not None:
            await _decide(connection, row | copied, "confirmed", relation, role)
            return UUID(str(row["id"]))
        group = await _group(connection, concept_id)
        await _check_exact(connection, group, system, target, relation)
        made = await new_entity(connection, "alignment")
        values = copied | {
            "id": made, "source": concept_id, "system": system, "target": target,
            "relations": CV + "AlignmentRelations", "relation": relation, "origins": CV + "Origins",
            "human": HUMAN, "methods": CV + "Methods", "manual": MANUAL, "statuses": CV + "ReviewStatuses",
            "confirmed": CONFIRMED, "role": role,
            "hash": hashlib.sha256(f"{concept.label}\0{concept.qualifier}".encode()).hexdigest(),
        }  # fmt: skip
        try:
            await connection.execute(_SET, values)
        except errors.CheckViolation as error:
            if error.diag.constraint_name != "alignment_fits":
                raise
            raise FieldError("system", "not_offered") from error
        await _follow(connection, group, system)
        return made


async def _decide(
    connection: psycopg.AsyncConnection, row: dict[str, Any], verdict: Verdict, relation: str, role: str
) -> int:
    """Write the verdict to the alignment ``row``; its revision after."""
    status = _STATUS[verdict]
    if (row["review_status"], row["relation"]) == (status, relation):
        return int(row["revision"])
    group = await _group(connection, row["source_id"])
    if verdict == "confirmed":
        await _check_exact(connection, group, row["system"], row["target_iri"], relation)
    decided = {
        "status": status, "relation": relation, "human": HUMAN, "manual": MANUAL,
        "role": None if verdict == "proposed" else role,  # taken back, nobody has decided
    }  # fmt: skip
    after = await _one(connection, _DECIDE, row | decided)
    assert after is not None  # noqa: S101 - read above, under the lock its deletion takes
    await _follow(connection, group, row["system"])
    return int(after["revision"])


async def _follow(connection: psycopg.AsyncConnection, group: list[UUID], system: System) -> None:
    """The GND after a decision on an item: due for the concept, and what was found by an item undone."""
    if system == "wikidata":
        await connection.execute(_GND_DUE, (group,))
        await connection.execute(_GND_OF_ITEM, (group, PROPOSED))


async def _group(connection: psycopg.AsyncConnection, source: UUID) -> list[UUID]:
    """What the source was merged into at last, with all that was merged into that."""
    end = (await canonical(connection, [source])).get(source, source)
    cursor = await connection.execute(_GROUP, (end,))
    return [each for (each,) in await cursor.fetchall()]


async def _check_exact(
    connection: psycopg.AsyncConnection, group: list[UUID], system: System, target: str, relation: str
) -> None:
    """ExactMatchExists where ``relation`` would make a second one; the same target at two of the group is
    one."""
    if relation == EXACT and (
        other := await _one(connection, _OTHER_EXACT, (group, system, target, CONFIRMED, EXACT))
    ):
        raise ExactMatchExists(other["id"])


async def _check_relation(connection: psycopg.AsyncConnection, relation: str) -> None:
    kept_text("relation", relation, 2000)
    if await _one(connection, _RELATION, (relation, CV + "AlignmentRelations")) is None:
        raise FieldError("relation", "not_offered")


async def _one(
    connection: psycopg.AsyncConnection, query: LiteralString, values: Sequence[object] | Mapping[str, object]
) -> dict[str, Any] | None:
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(query, values)
        return await rows.fetchone()
