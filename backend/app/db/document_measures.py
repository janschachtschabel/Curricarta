"""The numbers a document is counted by on the map (plan M4 A3, V2; table document_measure): its nodes and how
deep they lie, its statements, how many are of each kind, how many carry each cross-cutting marker.

Counted is what others are shown (app/db/access.py): no rejected row, nor what lies under a rejected node,
though the editors' own page shows them; no wording is asked for. "0" is counted and none found, a document
without rows is not counted. Written under the tree's lock, which the caller holds, all rows anew with the
state of the rules (app/domain/map_rules.py).

A marker's key is the document's wording ("L BNE"), whoever may read the count: it goes into no log line, no
error, no audit entry, and to no reader who is not told the wording whole.
"""

from typing import Final
from uuid import UUID

import psycopg

from app.db.access import SHOWN_NODES, content_shown
from app.domain.map_rules import MAP_RULES

# of a marker its first signs are its key: nothing holds a model to a short one, and one longer than an index
# takes would refuse the freeze
MARKER_SIGNS: Final = 200
# a marker counts the statements that carry it, not how often one of them does
_COUNT = f"""
WITH RECURSIVE {SHOWN_NODES}, said AS (
    SELECT s.id, s.statement_kind_iri, s.details -> 'crossCuttingMarkers' AS markers
    FROM shown_node n JOIN statement s ON s.node_id = n.id
    WHERE s.document_id = %(document)s AND {content_shown("s")}
)
INSERT INTO document_measure (document_id, measure, key, value, rule_version)
SELECT %(document)s, c.measure, c.key, c.value, %(rules)s FROM (
    SELECT 'nodes', '', count(*) FROM shown_node
    UNION ALL SELECT 'depth', '', coalesce(max(depth), 0) FROM shown_node
    UNION ALL SELECT 'statements', '', count(*) FROM said
    UNION ALL SELECT 'kind', statement_kind_iri, count(*) FROM said GROUP BY statement_kind_iri
    UNION ALL SELECT 'marker', left(btrim(m.marker), %(signs)s), count(DISTINCT said.id)
        FROM said CROSS JOIN LATERAL jsonb_array_elements_text(
            CASE WHEN jsonb_typeof(said.markers) = 'array' THEN said.markers ELSE '[]' END
        ) AS m (marker)
        WHERE btrim(m.marker) <> '' GROUP BY 2
) AS c (measure, key, value)
"""  # noqa: S608 - fixed parts


async def write_measures(connection: psycopg.AsyncConnection, document_id: UUID) -> None:
    """Count the document and store its numbers in place of those it had."""
    await connection.execute("DELETE FROM document_measure WHERE document_id = %s", (document_id,))
    await connection.execute(_COUNT, {"document": document_id, "rules": MAP_RULES, "signs": MARKER_SIGNS})
