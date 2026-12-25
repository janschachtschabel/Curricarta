"""What Wikipedia says of Wikidata's items (plan M3d B3; app/authority/wikipedia.py): the introductions of its
articles, read by the item and shown beside a link to that, always with their source and licence
(app/api/alignment_answers.py, IntroductionOut). N2's question shows the model
their beginning (app/pipeline/n2_batches.py). No search offers them, and no export or log has them.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Final

import psycopg
from psycopg.rows import dict_row

# By the pointer to the active release in the same statement, as app/db/authority_search.py reads. Each item
# is looked up by itself (LATERAL, OFFSET 0): joined freely, the whole release was read for twenty items until
# the server had counted a new one's rows
_OF_ITEMS: Final = """
SELECT e.id, e.label AS title, e.description AS text, r.released_on
FROM authority_source s
    JOIN authority_release r ON r.id = s.active_release_id
    CROSS JOIN unnest(%(items)s::text[]) AS i (id)
    CROSS JOIN LATERAL (
        SELECT a.id, a.label, a.description FROM authority_entry a
        WHERE a.release_id = r.id AND a.id = i.id OFFSET 0
    ) AS e
WHERE s.source = 'wikipedia' AND e.description IS NOT NULL
"""


@dataclass(frozen=True)
class Introduction:
    title: str  # the article's
    text: str
    released_on: date  # the day of the dump


async def introductions_of(
    connection: psycopg.AsyncConnection, items: Collection[str]
) -> dict[str, Introduction]:
    """The introduction of the article about each of these items, by QID, in one statement; without those that
    have none, and empty where no release is loaded. No statement where no item is asked for."""
    if not items:
        return {}
    async with connection.cursor(row_factory=dict_row) as rows:
        # never prepared: the server would keep one plan for any number of items
        await rows.execute(_OF_ITEMS, {"items": sorted(set(items))}, prepare=False)
        return {row.pop("id"): Introduction(**row) for row in await rows.fetchall()}
