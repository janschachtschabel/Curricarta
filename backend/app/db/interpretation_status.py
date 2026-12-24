"""How far a document's interpretation has come (plan M3b F2): its statements counted by how they stand
(``statement_counts``), and what the last run of each part of N1 made and left (``last_runs``).

Read from what the runs wrote and noted, no model asked. A run done tells its counts itself; one that was
stopped, or still goes on, only what it noted on its way (app/db/decompose_notes.py).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.concept_links import LEARNERS
from app.db.decompose_notes import Part
from app.db.decompositions import PROPOSED, REJECTED, due_statements
from app.db.runs import RunOutcome, stage_iri
from app.domain.interpretation import DECOMPOSED_KINDS

NOTED: Final = ("empty", "cut", "unformed")  # the lists a run keeps as it goes

# Of the statements not rejected, and as app/db/interpretations.py has it what applies: of a kind decomposed,
# and a competency where learners are addressed. To review is what is proposed and reads as the text does now;
# what an outdated or a rejected decomposition is linked to is not
_COUNTS = """
WITH said AS (
    SELECT s.id, s.text_hash, k.notation = ANY(%(kinds)s) AS decomposed, EXISTS (
        SELECT FROM statement_addressee a WHERE a.statement_id = s.id AND a.addressee_iri = %(learners)s
    ) AS learners
    FROM statement s JOIN vocab_concept k ON k.iri = s.statement_kind_iri
    WHERE s.document_id = %(document)s AND s.review_status_iri <> %(rejected)s
), made AS (
    SELECT d.id, d.statement_id, d.text_hash <> said.text_hash AS stale, d.review_status_iri AS status,
        said.learners
    FROM decomposition d JOIN said ON said.id = d.statement_id WHERE said.decomposed
), open AS (
    SELECT statement_id FROM made WHERE NOT stale AND status = %(proposed)s
    UNION
    SELECT made.statement_id FROM made JOIN concept_link l ON l.decomposition_id = made.id
    WHERE NOT stale AND status <> %(rejected)s AND l.review_status_iri = %(proposed)s
        AND (l.relation <> 'expresses' OR learners)
    UNION
    SELECT said.id FROM said JOIN concept_link l ON l.statement_id = said.id AND l.text_hash = said.text_hash
    WHERE l.review_status_iri = %(proposed)s
)
SELECT (SELECT count(DISTINCT statement_id) FROM made WHERE NOT stale) AS decomposed,
    (SELECT count(DISTINCT statement_id) FROM made WHERE stale) AS stale,
    (SELECT count(*) FROM open) AS unreviewed
"""
_RUNS = """
SELECT DISTINCT ON (result ->> 'part') result ->> 'part' AS part, outcome, started_at, finished_at, result
FROM extraction_run
WHERE document_id = %s AND stage_iri = %s AND result ->> 'part' = ANY(%s)
ORDER BY result ->> 'part', started_at DESC, id DESC
"""


@dataclass(frozen=True)
class StatementCounts:
    """Statements of the document: ``decomposed`` as they read now, ``due`` to be, ``stale`` where they were
    read in another wording, ``unreviewed`` with something nobody decided on."""

    decomposed: int
    due: int
    stale: int
    unreviewed: int


@dataclass(frozen=True)
class PartRun:
    """The last run of a part: ``counts`` by the names it gives them itself."""

    part: Part
    outcome: RunOutcome | None  # none while it goes on, or where it was left with its job
    started_at: datetime
    finished_at: datetime | None
    counts: dict[str, int]


async def statement_counts(connection: psycopg.AsyncConnection, document_id: UUID) -> StatementCounts:
    """``due`` counts those too a run would hold back because the model failed on them alone: with which model
    it would ask, the API does not know."""
    asked = {
        "document": document_id, "kinds": list(DECOMPOSED_KINDS), "learners": LEARNERS,
        "proposed": PROPOSED, "rejected": REJECTED,
    }  # fmt: skip
    due = len(await due_statements(connection, document_id))
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_COUNTS, asked)
        found = await rows.fetchone()
    assert found is not None  # noqa: S101 - one row of counts
    return StatementCounts(due=due, **found)


async def last_runs(connection: psycopg.AsyncConnection, document_id: UUID) -> list[PartRun]:
    """The last run of each part, in the chain's order; a part before its first run is not there."""
    parts: tuple[Part, ...] = get_args(Part)
    cursor = await connection.execute(_RUNS, (document_id, stage_iri("N1"), list(parts)))
    found = {part: (*run, _counts(result)) for part, *run, result in await cursor.fetchall()}
    return [PartRun(part, *found[part]) for part in parts if part in found]


def _counts(result: dict[str, Any]) -> dict[str, int]:
    return dict(result.get("counts") or {name: len(result.get(name, ())) for name in NOTED})
