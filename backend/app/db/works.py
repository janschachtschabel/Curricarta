"""The works an account may look for (plan M4v A4): those of a document it reads, by the rule of
app/db/access.py; the editors, who set a document's work, all there are. As with the documents' page
(app/db/document_page.py) what is not the reader's is out before the words are looked for."""

from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.access import DOCUMENT_READABLE
from app.db.searched import holds
from app.db.source_queries import Reader, like_pattern

_WORKS = f"""
WITH theirs AS MATERIALIZED (
    SELECT w.id, w.title, w.region, w.short_title, w.iri FROM work w
    WHERE %(all)s OR w.id IN (SELECT d.work_id FROM document d WHERE {DOCUMENT_READABLE})
)
SELECT * FROM theirs t WHERE %(pattern)s::text IS NULL OR {holds("t.title")}
ORDER BY t.title, t.id LIMIT %(limit)s
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Work:
    id: UUID
    title: str
    region: str | None
    short_title: str | None
    iri: str | None


async def works_of(
    connection: psycopg.AsyncConnection, reader: Reader, text: str | None, *, limit: int
) -> tuple[list[Work], bool]:
    """The works whose title holds ``text`` (app/db/searched.py), by title, ``limit`` at most, and whether
    there are more."""
    params = reader.binds() | {
        "pattern": None if text is None else like_pattern(text), "limit": limit + 1,
    }  # fmt: skip
    async with connection.cursor(row_factory=class_row(Work)) as cursor:
        await cursor.execute(_WORKS, params)
        found = await cursor.fetchall()
    return found[:limit], len(found) > limit
