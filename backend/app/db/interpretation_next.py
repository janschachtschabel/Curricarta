"""The next statement or title of a document's interpretation to see to (plan M3b H3), in the tree's order:
a node, its statements, then its children. What counts is what the status counts
(app/db/interpretation_status.py, app/db/decompositions.py), whose numbers ``total`` comes to:

- ``unreviewed``, with something nobody decided on, a link to a concept the editors rejected not among it;
- ``stale``, with something read in another wording and not rejected;
- ``held``, statements the model failed on, or whose length kept them from being asked.
"""

from dataclasses import dataclass
from typing import Final, Literal
from uuid import UUID

import psycopg

from app.db.concept_links import LEARNERS
from app.db.decompositions import DUE, PLACE, asking
from app.db.interpretation_status import STANDING, linked_titles
from app.db.runs import stage_iri

NextKind = Literal["unreviewed", "stale", "held"]
RowKind = Literal["statement", "node"]

_WANTED: Final[dict[NextKind, str]] = {
    "unreviewed": STANDING + ", wanted (id) AS (SELECT statement_id FROM open",  # noqa: S608 - fixed parts
    "stale": STANDING + ", wanted (id) AS (SELECT statement_id FROM outdated",  # noqa: S608 - fixed parts
    "held": DUE + ", wanted (id) AS (SELECT statement_id FROM due WHERE how IS NOT NULL",  # noqa: S608 - fixed parts
}
# Compiled, the query takes longer to prepare than to run: on 6,000 statements half its time
_NO_JIT = "SET LOCAL jit = off"
# Positions start at 1: the 0 sorts a node's statements before its children. A statement's document is its
# node's (a foreign key) and not asked for: with statistics older than the document, its statements were all
# gone through for each of its nodes
_NEXT = """
WITH RECURSIVE {place}, {wanted} UNION SELECT unnest(%(titles)s::uuid[])), line AS (
    SELECT 'node' AS kind, id, positions AS spot FROM place
    UNION ALL
    SELECT 'statement', s.id, p.positions || 0 || s.position FROM statement s JOIN place p ON p.id = s.node_id
), found AS (
    SELECT line.*, row_number() OVER (ORDER BY spot) AS position FROM line JOIN wanted USING (id)
)
SELECT %(after)s::uuid IS NULL OR EXISTS (SELECT FROM line WHERE id = %(after)s),
    (SELECT count(*) FROM found), next.*
FROM (VALUES (1)) AS once LEFT JOIN LATERAL (
    SELECT kind, id, position FROM found
    WHERE %(after)s::uuid IS NULL OR spot {past} (SELECT spot FROM line WHERE id = %(after)s)
    ORDER BY spot {direction} LIMIT 1
) AS next ON true
"""


@dataclass(frozen=True)
class NextRow:
    """The row and its place among the ``total`` of its kind there are now, from 1; none where none is left in
    the direction asked for."""

    kind: RowKind | None
    id: UUID | None
    position: int | None
    total: int


def next_query(kind: NextKind, *, back: bool) -> str:
    past, direction = ("<", "DESC") if back else (">", "ASC")
    return _NEXT.format(place=PLACE, wanted=_WANTED[kind], past=past, direction=direction)


async def next_row(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    kind: NextKind,
    *,
    after: UUID | None = None,
    back: bool = False,
) -> NextRow | None:
    """The first row of the kind past ``after``, a statement or node of the document, of the kind or not -
    before it where it goes ``back`` -; without it the first, or the last. None where the document has no such
    ``after``. In a transaction that reads one moment, as titles are read apart; jit stays off to its end."""
    await connection.execute(_NO_JIT)
    titles: list[UUID] = []
    if kind != "held":
        linked = await linked_titles(connection, document_id)
        titles = linked.stale if kind == "stale" else linked.unreviewed
    given = {"after": after, "titles": titles, "learners": LEARNERS, "stage": stage_iri("N1")}
    cursor = await connection.execute(next_query(kind, back=back), asking(document_id) | given)
    row = await cursor.fetchone()
    assert row is not None  # noqa: S101 - one row, whatever was found
    there, total, found, row_id, position = row
    return NextRow(found, row_id, position, total) if there else None
