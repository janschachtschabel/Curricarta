"""The editions of a draft's work that would count as current beside it (plan M4): another one that is frozen,
or a draft of the same list, where neither supersedes the other. Once both are published, the map counts two
curricula where there may be one and its predecessor. A doubt for the editors' list (app/db/settling.py),
never a refusal: two may be in force at once.

The revisions of one IRI are one edition, told by the last of them. One whose place another of them has taken
is no doubt any more, whichever revision was named. Only what the editors are told of anyway is looked at: the
list's own rows, what it may tell of, and what is published.
"""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.publications import LISTS_DOCUMENT
from app.db.source_queries import Reader

# the last revision of each edition; a draft that never had an IRI is one of its own
_EDITIONS = f"""
SELECT DISTINCT ON (d.work_id, coalesce(d.iri, d.id::text)) d.work_id, coalesce(d.iri, d.id::text) AS key,
    d.id, d.title, d.edition, d.frozen_at IS NOT NULL AS frozen, before.iri AS replaces
FROM document d JOIN source s ON s.id = d.source_id LEFT JOIN document before ON before.id = d.supersedes_id
WHERE d.work_id = ANY(%(works)s) AND (d.id = ANY(%(listed)s) OR d.frozen_at IS NOT NULL
    AND ({LISTS_DOCUMENT} OR d.id IN (SELECT p.document_id FROM publication p)))
ORDER BY d.work_id, coalesce(d.iri, d.id::text), d.revision DESC
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class OtherEdition:
    id: UUID
    title: str | None
    edition: str | None
    frozen: bool


async def other_editions(
    connection: psycopg.AsyncConnection, reader: Reader, works: Collection[UUID], listed: Collection[UUID]
) -> dict[UUID, list[OtherEdition]]:
    """For each draft of ``works`` that has any, the others that would count beside it, by their title;
    ``listed``: the rows of the list."""
    binds = reader.binds() | {"works": list(works), "listed": list(listed)}
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_EDITIONS, binds)
        rows = await cursor.fetchall()
    of_work: dict[UUID, list[dict[str, Any]]] = defaultdict(list)
    replaced = {(row["work_id"], row["replaces"]) for row in rows}
    for row in rows:
        if (row["work_id"], row["key"]) not in replaced:
            of_work[row["work_id"]].append(row)
    return {
        row["id"]: sorted(
            (
                OtherEdition(one["id"], one["title"], one["edition"], one["frozen"])
                for one in current
                if one is not row
            ),
            key=lambda one: (one.title or "", one.edition or "", one.id),
        )
        for current in of_work.values()
        for row in current
        if not row["frozen"] and len(current) > 1
    }
