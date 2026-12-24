"""How far a document's interpretation has come (plan M3b F2): its statements counted by how they stand
(``statement_counts``), and what the last run of each part of N1 made and left (``last_runs``).

Read from what the runs wrote and noted, no model asked. A run done tells its counts itself; one that was
stopped, or still goes on, only what it noted on its way (app/db/decompose_notes.py).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, LiteralString, get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.concept_links import LEARNERS
from app.db.decompose_notes import Part
from app.db.decompositions import asking, count_due
from app.db.interpretations import in_batches
from app.db.runs import RunOutcome, stage_iri
from app.domain.wording import text_hash

NOTED: Final = ("empty", "cut", "unformed")  # the lists a run keeps as it goes

# Of the concepts the links proposed in {links} name, those that led to a rejected one. How each stands is
# carried along, not joined at the end: with statistics older than the document, each rejected concept of the
# service was compared there with each concept named
_REFUSED: Final[LiteralString] = """named (id, next, rejected) AS (
    SELECT c.id, c.merged_into_id, c.review_status_iri = %(rejected)s
    FROM (SELECT DISTINCT concept_id FROM {links} AND review_status_iri = %(proposed)s) AS l
        JOIN concept c ON c.id = l.concept_id
    UNION ALL
    SELECT named.id, c.merged_into_id, c.review_status_iri = %(rejected)s
    FROM named JOIN concept c ON c.id = named.next
), refused AS (
    SELECT id FROM named WHERE next IS NULL AND rejected
)"""
# A link l to review. NOT IN: the refused are hashed once, not looked through for each link
_TO_REVIEW: Final[LiteralString] = (
    "l.review_status_iri = %(proposed)s AND l.concept_id NOT IN (SELECT id FROM refused)"
)
# Of the statements not rejected, and as app/db/interpretations.py has it what applies: of a kind decomposed,
# and a competency where learners are addressed. To review is what is proposed and reads as the text does now;
# what an outdated or a rejected decomposition is linked to is not. Outdated is what was read of another
# wording and not turned down: a decomposition, whose links were read of the same as it was, or a link of the
# statement's own.
# Nor is a link to a concept the editors rejected to review, itself or what it was merged into (``_REFUSED``):
# confirmed, it would say nothing; another concept is to be chosen
STANDING: Final = f"""{_REFUSED.format(links="concept_link WHERE document_id = %(document)s")}, said AS (
    SELECT s.id, s.text_hash, s.statement_kind_iri IN (
        SELECT iri FROM vocab_concept WHERE notation = ANY(%(kinds)s)
    ) AS decomposed, EXISTS (
        SELECT FROM statement_addressee a WHERE a.statement_id = s.id AND a.addressee_iri = %(learners)s
    ) AS learners
    FROM statement s
    WHERE s.document_id = %(document)s AND s.review_status_iri <> %(rejected)s
), made AS (
    SELECT d.id, d.statement_id, d.text_hash <> said.text_hash AS stale, d.review_status_iri AS status,
        said.learners
    FROM decomposition d JOIN said ON said.id = d.statement_id WHERE said.decomposed
), open AS (
    SELECT statement_id FROM made WHERE NOT stale AND status = %(proposed)s
    UNION
    SELECT made.statement_id FROM made JOIN concept_link l ON l.decomposition_id = made.id
    WHERE NOT stale AND status <> %(rejected)s AND {_TO_REVIEW}
        AND (l.relation <> 'expresses' OR learners)
    UNION
    SELECT said.id FROM said JOIN concept_link l ON l.statement_id = said.id AND l.text_hash = said.text_hash
    WHERE {_TO_REVIEW}
), outdated AS (
    SELECT statement_id FROM made WHERE stale AND status <> %(rejected)s
    UNION
    SELECT said.id FROM said JOIN concept_link l ON l.statement_id = said.id AND l.text_hash <> said.text_hash
    WHERE l.review_status_iri <> %(rejected)s
)"""  # noqa: S608 - fixed parts
_COUNTS = f"""
WITH RECURSIVE {STANDING}
SELECT (SELECT count(DISTINCT statement_id) FROM made WHERE NOT stale) AS decomposed,
    (SELECT count(*) FROM outdated) AS stale, (SELECT count(*) FROM open) AS unreviewed
"""  # noqa: S608 - fixed parts
# The titles linked, with what each link was read from and whether it is to review; a rejected node or a link
# turned down says nothing. The link's document is its node's (0042) and not asked for: found by it, where the
# statistics are older than the document, all its links were gone through for each of its nodes
_TITLES = f"""
WITH RECURSIVE titled AS (
    SELECT n.id, n.original_title, l.text_hash, l.concept_id, l.review_status_iri
    FROM node n JOIN concept_link l ON l.node_id = n.id
    WHERE n.document_id = %(document)s
        AND n.review_status_iri <> %(rejected)s AND l.review_status_iri <> %(rejected)s
), {_REFUSED.format(links="titled WHERE true")}
SELECT id, original_title, array_agg(text_hash) AS read_from, array_agg({_TO_REVIEW}) AS proposed
FROM titled l GROUP BY id, original_title
"""  # noqa: S608 - fixed parts
_RUNS = """
SELECT DISTINCT ON (result ->> 'part') result ->> 'part' AS part, outcome, started_at, finished_at, result
FROM extraction_run
WHERE document_id = %s AND stage_iri = %s AND result ->> 'part' = ANY(%s)
ORDER BY result ->> 'part', started_at DESC, id DESC
"""


@dataclass(frozen=True)
class StatementCounts:
    """Statements of the document: ``decomposed`` as they read now, ``due`` to be; ``cut`` and ``unformed``,
    which the model failed on as they read now, whichever run it was, and ``too_long``, which its window did
    not hold in the last run, are not due; ``stale`` with something read in another wording and not rejected,
    ``unreviewed`` with something nobody decided on, but for links to a concept the editors rejected."""

    decomposed: int
    due: int
    cut: int
    unformed: int
    too_long: int
    stale: int
    unreviewed: int


@dataclass(frozen=True)
class LinkedTitles:
    """The nodes whose title is linked: ``unreviewed`` and ``stale`` as statements are."""

    unreviewed: list[UUID]
    stale: list[UUID]


@dataclass(frozen=True)
class PartRun:
    """The last run of a part: ``counts`` by the names it gives them itself."""

    part: Part
    outcome: RunOutcome | None  # none while it goes on, or where it was left with its job
    started_at: datetime
    finished_at: datetime | None
    counts: dict[str, int]


async def statement_counts(connection: psycopg.AsyncConnection, document_id: UUID) -> StatementCounts:
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_COUNTS, asking(document_id) | {"learners": LEARNERS})
        found = await rows.fetchone()
    assert found is not None  # noqa: S101 - one row of counts
    return StatementCounts(**found, **await count_due(connection, document_id))


async def linked_titles(connection: psycopg.AsyncConnection, document_id: UUID) -> LinkedTitles:
    """Told apart here and not in SQL: a title's hash is kept nowhere (app/domain/wording.py)."""
    found = LinkedTitles([], [])
    async with connection.cursor() as rows:
        await rows.execute(_TITLES, asking(document_id))
        async for batch in in_batches(rows):
            for node, title, read_from, proposed in batch:
                now = None if title is None else text_hash(title)
                if any(
                    to_review and read == now for read, to_review in zip(read_from, proposed, strict=True)
                ):
                    found.unreviewed.append(node)
                if any(read != now for read in read_from):
                    found.stale.append(node)
    return found


async def last_runs(connection: psycopg.AsyncConnection, document_id: UUID) -> list[PartRun]:
    """The last run of each part, in the chain's order; a part before its first run is not there."""
    parts: tuple[Part, ...] = get_args(Part)
    cursor = await connection.execute(_RUNS, (document_id, stage_iri("N1"), list(parts)))
    found = {part: (*run, _counts(result)) for part, *run, result in await cursor.fetchall()}
    return [PartRun(part, *found[part]) for part in parts if part in found]


def _counts(result: dict[str, Any]) -> dict[str, int]:
    return dict(result.get("counts") or {name: len(result.get(name, ())) for name in NOTED})
