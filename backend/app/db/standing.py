"""How far documents are from their freeze (plan M4 A2), read in one statement: of one, under its lock, by the
freeze (app/db/freezing.py), of all the editors settle in a row by their list (app/db/settling.py). What each
part means is said once, where its rows are written: app/db/runs.py, app/db/anchors.py, app/jobs/queue.py.
"""

from collections.abc import Mapping
from typing import Any, Final
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.anchors import UNCHECKED, UNCHECKED_ROWS
from app.db.runs import EXTRACTED, LAST_CHECK, OWED, run_binds
from app.domain.standing import Standing
from app.jobs.queue import IS_OPEN
from app.pipeline.extraction import KEY
from app.pipeline.x4_unit import UNIT_WITHOUT_NODE

_BINDS: Final = {"key": KEY, "rule_titles": [UNIT_WITHOUT_NODE]}
# a frozen document is asked no more: nothing of it is checked again. The anchors not looked for have an index
# of their own (migration 0052): without it each reading would go through every anchor of every draft
_STANDING = f"""
SELECT d.id, d.frozen_at IS NOT NULL AS frozen,
    (SELECT j.id FROM job j WHERE j.unique_key = %(key)s || d.id AND {IS_OPEN}) AS job,
    {EXTRACTED} AS extracted, d.work_id, w.iri AS work_iri, w.region, w.short_title, d.iri, d.revision,
    d.issuer, d.edition, last.started_at IS NOT NULL AS checked, {OWED} AS owed,
    CASE WHEN d.frozen_at IS NULL THEN (
        SELECT count(*) {UNCHECKED_ROWS} WHERE a.document_id = d.id AND {UNCHECKED}
            AND EXISTS (SELECT FROM anchor_block ab WHERE ab.anchor_id = a.id)) ELSE 0 END AS unchecked,
    (SELECT count(*) FROM validation_finding f
        WHERE f.document_id = d.id AND f.severity = 'violation') AS violations
FROM document d JOIN source s ON s.id = d.source_id LEFT JOIN work w ON w.id = d.work_id {LAST_CHECK}
WHERE """  # noqa: S608 - fixed parts


async def standing_of(connection: psycopg.AsyncConnection, document_id: UUID) -> Standing | None:
    """The document's; None for none."""
    found = await standings(connection, "d.id = %(document)s", {"document": document_id})
    return found.get(document_id)


async def standings(
    connection: psycopg.AsyncConnection, which: str, binds: Mapping[str, Any]
) -> dict[UUID, Standing]:
    """Those of the documents ``d``, with their entries ``s``, that the condition ``which`` - a fixed part of
    a query, with its ``binds`` - lets through."""
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_STANDING + which, {**run_binds(), **_BINDS, **binds})
        rows = await cursor.fetchall()
    return {row.pop("id"): Standing(**row) for row in rows}
