"""Whether another took a document's place, and which one to go to (plan M4): one rule for the documents
(app/api/documents.py) and the search (app/db/wording_search.py), by what is on the map (the view
mapped_document): of each edition its last published revision. So nothing here tells of a document that is
not published, whoever asks, and all that is told every account reads.

An edition is superseded once one on the map says it supersedes it, whichever revision either names or is
asked of. A revision is behind once a later one of its IRI is published. The one to go to is the end of that
way: over the editions between to the one nothing supersedes, in its last published revision; of several the
one published last.
"""

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

# with the IRI of the edition each supersedes
ON_MAP = """on_map (id, iri, revision, edition, replaces) AS MATERIALIZED (
    SELECT m.id, m.iri, held.revision, held.edition, before.iri
    FROM mapped_document m JOIN document held ON held.id = m.id
        LEFT JOIN document before ON before.id = held.supersedes_id
)"""
# of the document ``d``, in a query that has ``ON_MAP``
SUPERSEDED = "coalesce(d.iri IN (SELECT o.replaces FROM on_map o WHERE o.replaces IS NOT NULL), false)"
# joined, not asked at each row: ``later.revision``, or NULL
LATER = "LEFT JOIN on_map later ON later.iri = d.iri AND later.revision > d.revision"
_OF_DOCUMENTS = f"""
WITH RECURSIVE {ON_MAP}, asked AS MATERIALIZED (
    SELECT d.id, d.iri, {SUPERSEDED} AS superseded, later.revision AS newer_revision
    FROM document d {LATER} WHERE d.id = ANY(%(documents)s) AND d.iri IS NOT NULL
), way (asked, iri) AS (
    SELECT a.id, a.iri FROM asked a WHERE a.superseded OR a.newer_revision IS NOT NULL
    UNION
    SELECT w.asked, o.iri FROM way w JOIN on_map o ON o.replaces = w.iri
), ends AS (
    SELECT DISTINCT ON (w.asked) w.asked, o.id, o.iri, o.edition, o.revision
    FROM way w JOIN on_map o ON o.iri = w.iri JOIN publication p ON p.document_id = o.id
    WHERE o.iri NOT IN (SELECT r.replaces FROM on_map r WHERE r.replaces IS NOT NULL)
    ORDER BY w.asked, p.published_at DESC, o.id DESC
)
SELECT a.id AS asked, a.superseded, a.newer_revision, e.id, e.iri, e.edition, e.revision
FROM asked a LEFT JOIN ends e ON e.asked = a.id WHERE a.superseded OR a.newer_revision IS NOT NULL
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Current:
    id: UUID
    iri: str
    edition: str | None
    revision: int


@dataclass(frozen=True)
class Outdated:
    superseded: bool = False  # by another edition
    newer_revision: int | None = None  # the last one published of its IRI, where that is a later one
    current: Current | None = None


async def outdated(connection: psycopg.AsyncConnection, documents: Collection[UUID]) -> dict[UUID, Outdated]:
    """Those of ``documents`` another took the place of, in one query."""
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(_OF_DOCUMENTS, {"documents": list(documents)})
        rows = await cursor.fetchall()
    return {
        row["asked"]: Outdated(
            row["superseded"], row["newer_revision"],
            None if row["id"] is None
            else Current(row["id"], row["iri"], row["edition"], row["revision"]),
        )
        for row in rows
    }  # fmt: skip
