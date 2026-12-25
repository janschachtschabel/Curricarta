"""The alignments of confirmed concepts to authority data (plan M3c C1; migration alignment; cur:Alignment):
proposed by rule or model (``add_alignments``) in runs of their own (``start_alignment_run``), and read with
what was merged into the concept (``alignments_of``).

What a person decided on stays, whatever the concept is called since: a rejected target is not proposed
again. A merged concept's alignments are never rewritten, so a merge taken back gives them back.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, LiteralString
from uuid import UUID

import psycopg
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

from app.core.ids import new_id
from app.db.anchors import CV, new_entity
from app.db.concepts import canonical, lock_concepts
from app.db.decompositions import HUMAN, PROPOSED
from app.db.link_choice import RULE
from app.db.runs import RunOutcome
from app.domain.alignment import System
from app.jobs.queue import Job

_SCHEMES: Final = {
    "relations": CV + "AlignmentRelations", "origins": CV + "Origins", "methods": CV + "Methods",
    "statuses": CV + "ReviewStatuses", "proposed": PROPOSED,
}  # fmt: skip
# An alignment a person decided on, by hand or in a review
_DECIDED: Final[LiteralString] = "(a.origin_iri = %(human)s OR a.review_status_iri <> %(proposed)s)"
# Each source asked for, and with it all that was merged into it
_MERGED: Final[LiteralString] = """
    UNION
    SELECT same.asked, c.id FROM concept c JOIN same ON c.merged_into_id = same.id
"""
_SAME: Final[LiteralString] = f"""
WITH RECURSIVE same (asked, id) AS (
    SELECT id, id FROM unnest(%(sources)s::uuid[]) AS asked (id) {_MERGED}
)
"""  # noqa: S608 - fixed parts
# Of those the row that tells of a target: as a person decided on it before as it was proposed, then the
# source's own, then the latest
_TOLD_ONCE: Final[LiteralString] = "SELECT DISTINCT ON (same.asked, a.system, a.target_iri)"
_TOLD_FIRST: Final[LiteralString] = f"""
FROM same JOIN alignment a ON a.source_id = same.id
ORDER BY same.asked, a.system, a.target_iri, {_DECIDED} DESC, a.source_id = same.asked DESC,
    a.updated_at DESC, a.id
"""
# Whether any row ``alignments_of`` tells of the concept c in %(system)s is confirmed
SETTLED: Final[LiteralString] = f"""EXISTS (
    SELECT FROM (
        WITH RECURSIVE same (asked, id) AS (SELECT c.id, c.id {_MERGED})
        {_TOLD_ONCE} a.system, a.review_status_iri {_TOLD_FIRST}
    ) AS told
    WHERE told.system = %(system)s AND told.review_status_iri = %(confirmed)s
)"""
# Nobody has seen these: a decision taken back leaves its row proposed, but at a later revision
_DROP_OUTDATED = """
DELETE FROM alignment a USING unnest(%(sources)s::uuid[], %(systems)s::text[], %(hashes)s::text[])
    AS read (source_id, system, source_hash)
WHERE a.source_id = read.source_id AND a.system = read.system AND a.source_hash <> read.source_hash
    AND a.revision = 1 AND a.review_status_iri = %(proposed)s AND a.origin_iri <> %(human)s
"""
# What was proposed by a rule, or by the model, and nobody has seen, but for the target wanted - in
# the relation wanted, where one is named
_DROP_UNWANTED = """
DELETE FROM alignment a USING unnest(%(sources)s::uuid[], %(targets)s::text[], %(relations)s::text[])
    AS wanted (source_id, target_iri, relation_iri)
WHERE a.source_id = wanted.source_id AND a.system = %(system)s
    AND (a.target_iri IS DISTINCT FROM wanted.target_iri OR a.relation_iri <> wanted.relation_iri)
    AND a.revision = 1 AND a.review_status_iri = %(proposed)s AND a.origin_iri = %(origin)s
"""
# What stands of a concept itself, and what was decided of any that is the same since they were merged
_STANDING = f"""
{_SAME}
SELECT same.asked, a.source_id, a.system, a.target_iri, {_DECIDED}
FROM same JOIN alignment a ON a.source_id = same.id
"""  # noqa: S608 - fixed parts
_INSERT = """
INSERT INTO alignment (id, source_id, system, target_iri, target_label, target_version, relation_scheme,
    relation_iri, origin_scheme, origin_iri, rule_id, method_scheme, method_iri, review_status_scheme,
    review_status_iri, confidence, candidate_rank, source_hash, run_id)
VALUES (%(id)s, %(source_id)s, %(system)s, %(target_iri)s, %(target_label)s, %(target_version)s,
    %(relations)s, %(relation)s, %(origins)s, %(origin)s, %(rule_id)s, %(methods)s, %(method)s, %(statuses)s,
    %(proposed)s, %(confidence)s, %(candidate_rank)s, %(source_hash)s, %(run_id)s)
"""
_OF = f"""
{_SAME}
{_TOLD_ONCE} same.asked AS read_at, a.id, a.source_id, a.system,
    a.target_iri, a.target_label, a.target_version, a.relation_iri AS relation, a.origin_iri AS origin,
    a.rule_id, a.method_iri AS method, a.review_status_iri AS review_status, a.confidence, a.candidate_rank,
    a.rationale, a.reviewed_by_role, a.source_hash, a.revision
{_TOLD_FIRST}"""
_START = """
INSERT INTO alignment_run (id, job_id, attempt, model, prompt_version, raw_response_key)
VALUES (%(id)s, %(job)s, %(attempt)s, %(model)s, %(prompt)s, %(raw)s)
"""
_END = """
UPDATE alignment_run SET outcome = %s, result = %s, finished_at = now() WHERE id = %s AND outcome IS NULL
"""


@dataclass(frozen=True)
class NewAlignment:
    """An alignment as it is proposed, the values of lists by their IRIs. The target's label and version are
    copied: a later release may not know it any more. ``rule_id`` names the rule where the origin is one,
    ``candidate_rank`` the target's place among the candidates offered; ``source_hash`` is the SHA-256 of the
    concept's label and qualifier as they were read."""

    source_id: UUID
    system: System
    target_iri: str
    target_label: str
    target_version: str
    relation: str
    origin: str
    method: str
    rule_id: str | None
    confidence: Decimal | None
    candidate_rank: int | None
    source_hash: str
    run_id: UUID | None


@dataclass(frozen=True)
class AlignmentRow:
    """An alignment as it stands: of ``source_id``, read at ``read_at``, the same or what that was merged
    into."""

    read_at: UUID
    id: UUID
    source_id: UUID
    system: System
    target_iri: str
    target_label: str
    target_version: str
    relation: str
    origin: str
    rule_id: str | None
    method: str
    review_status: str
    confidence: Decimal | None
    candidate_rank: int | None
    rationale: str | None
    reviewed_by_role: str | None
    source_hash: str
    revision: int


async def add_alignments(connection: psycopg.AsyncConnection, rows: Sequence[NewAlignment]) -> list[UUID]:
    """Propose ``rows``; the ids of those written, in their order. Left out is a target the source has
    already, rejected or not, and one a person decided on for a concept that is the same since they were
    merged. First go the proposals read from another label than a row here (``drop_outdated``); where the new
    label found nothing there is no row to say so: that is for the look-up by rule to see to. No hash says
    which of two labels is the older one: the caller gives one hash a source and system, and has compared it
    with the concept as it is under ``lock_concepts``, in this transaction.
    CheckViolation for a source that is not aligned to the row's system: a caller's mistake, and nothing is
    changed. Holds ``lock_concepts``, as whoever decides on an alignment does: take a job's row and a tree's
    lock before, never after."""
    if not rows:
        return []
    async with connection.transaction():
        await lock_concepts(connection)
        await drop_outdated(connection, [(row.source_id, row.system, row.source_hash) for row in rows])
        sources = {row.source_id for row in rows}
        ends = {source: source for source in sources} | await canonical(connection, sources)
        cursor = await connection.execute(
            _STANDING, {"sources": list(set(ends.values())), "human": HUMAN, "proposed": PROPOSED}
        )
        own, decided = set(), set()
        for end, source, system, target, by_a_person in await cursor.fetchall():
            own.add((source, system, target))
            if by_a_person:
                decided.add((end, system, target))
        made = []
        for row in rows:
            key = (row.source_id, row.system, row.target_iri)
            if key in own or (ends[row.source_id], row.system, row.target_iri) in decided:
                continue
            own.add(key)
            made.append(_SCHEMES | vars(row) | {"id": new_id()})
        async with connection.cursor() as writing:
            await writing.executemany("INSERT INTO entity (id, kind) VALUES (%(id)s, 'alignment')", made)
            await writing.executemany(_INSERT, made)
        return [row["id"] for row in made]


async def drop_outdated(
    connection: psycopg.AsyncConnection, read: Collection[tuple[UUID, System, str]]
) -> None:
    """Take away what rule or model proposed for each source in the system from another label than the one of
    the hash beside it, and nobody has seen. The caller holds ``lock_concepts``."""
    values = {
        "sources": [source for source, _, _ in read], "systems": [system for _, system, _ in read],
        "hashes": [hashed for _, _, hashed in read], "human": HUMAN, "proposed": PROPOSED,
    }  # fmt: skip
    await connection.execute(_DROP_OUTDATED, values)


async def drop_unwanted(
    connection: psycopg.AsyncConnection, system: System, wanted: Mapping[UUID, str | None], *,
    origin: str = RULE, relations: Mapping[UUID, str] | None = None,
) -> None:  # fmt: skip
    """Take away what a rule proposed for each source in ``system`` but the target ``wanted`` there, whatever
    label it was read from: all of it where that is None. What a person decided on or has touched stays, and
    so does what the model proposed - or that alone goes, where it is the ``origin``. The target wanted
    goes too where it stands in another relation than ``relations`` names for its source. The caller holds
    ``lock_concepts``."""
    values = {
        "sources": list(wanted), "targets": list(wanted.values()), "system": system, "proposed": PROPOSED,
        "origin": origin, "relations": [(relations or {}).get(source) for source in wanted],
    }  # fmt: skip
    await connection.execute(_DROP_UNWANTED, values)


async def alignments_of(
    connection: psycopg.AsyncConnection, source_ids: Collection[UUID]
) -> dict[UUID, list[AlignmentRow]]:
    """The alignments of each source, rejected ones too, by system and target: its own and those of all that
    was merged into it, a target once - as a person decided on it before as it was proposed, then the source's
    own row, then the latest. Two that were each the exact match of a concept merged here are both there. Of a
    concept merged itself it tells what that brought along: ask for its ``canonical`` one."""
    found: dict[UUID, list[AlignmentRow]] = {source: [] for source in source_ids}
    async with connection.cursor(row_factory=class_row(AlignmentRow)) as rows:
        await rows.execute(_OF, {"sources": list(found), "human": HUMAN, "proposed": PROPOSED})
        for row in await rows.fetchall():
            found[row.read_at].append(row)
    return found


async def start_alignment_run(
    connection: psycopg.AsyncConnection, job: Job, model: str | None, prompt_version: str | None
) -> UUID:
    """A new run of the job's attempt, not ended. One that asks a ``model`` keeps its raw answers under
    ``runs/<run>/n2`` (app/llm/raw.py), as its row says; one by rule has none."""
    async with connection.transaction():
        run_id = await new_entity(connection, "alignment_run")
        await connection.execute(
            _START,
            {
                "id": run_id, "job": job.id, "attempt": job.attempts, "model": model,
                "prompt": prompt_version, "raw": f"runs/{run_id}/n2" if model is not None else None,
            },
        )  # fmt: skip
    return run_id


async def end_alignment_run(
    connection: psycopg.AsyncConnection, run_id: UUID, outcome: RunOutcome, result: Mapping[str, Any]
) -> None:
    """End the run with ``outcome`` and what it counted; one that ended already stays as it is."""
    await connection.execute(_END, (outcome, Jsonb(dict(result)), run_id))
