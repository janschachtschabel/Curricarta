"""The works an account may look for (plan M4v A4): those of a document it reads, by the rule of
app/db/access.py; the editors, who set a document's work, all there are. As with the documents' page
(app/db/document_page.py) what is not the reader's is out before the words are looked for.

And whether there is one of a name already (``refuse_second``, plan M4 A2): a work's IRI is made of its
country and short title, so of two of the same only one is ever frozen. No key of the table holds that:
doubles of before may be there.

A work is made for a document, and goes with the last that leaves it (``delete_left``): no page lists one
without a document but to the editors, and its name would refuse the work that puts a slip in its title right.
One with an IRI was published under it, and stays."""

from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.access import DOCUMENT_READABLE
from app.db.publications import LISTS_WORK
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
# with the hash of country and short title: the lock of making a work of them, taken after the tree's lock
_NAME_LOCK = 0x6B6B_6177
# of that name: the one with an IRI first, else the oldest, those the reader may not be told of at the end
_NAMED = f"""
SELECT w.id, w.title, w.region, w.short_title, {LISTS_WORK} FROM work w
WHERE w.region = %(region)s AND w.short_title = %(short_title)s
ORDER BY {LISTS_WORK} DESC, w.iri IS NULL, w.created_at, w.id LIMIT 1
"""  # noqa: S608 - fixed parts

# lets the document go of its work where nothing else holds that: until then the work is known by it
_RELEASE = """
UPDATE document own SET work_id = NULL FROM work w
WHERE own.id = %(document)s AND w.id = %(work)s AND own.work_id = w.id AND w.iri IS NULL
    AND NOT EXISTS (SELECT FROM document d WHERE d.work_id = w.id AND d.id <> own.id)
"""


class WorkExists(Exception):
    """There is a work of the country and short title: ``work``, or None where the reader knows of none."""

    def __init__(self, work: dict[str, str] | None) -> None:
        super().__init__("work_exists")
        self.work = work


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


async def refuse_second(
    connection: psycopg.AsyncConnection, reader: Reader, region: str, short_title: str
) -> None:
    """WorkExists where a work of the country and short title is there. Holds their lock until the
    transaction ends: of two that make it at once, the second waits and finds the first's."""
    named = {"region": region, "short_title": short_title}
    await connection.execute(
        "SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (_NAME_LOCK, f"{region} {short_title}")
    )
    found = await (await connection.execute(_NAMED, reader.binds() | named)).fetchone()
    if found is not None:
        raise WorkExists({"id": str(found[0]), "title": found[1]} | named if found[4] else None)


async def hold_works(connection: psycopg.AsyncConnection, left: UUID | None, taken: UUID | None) -> bool:
    """Hold until the transaction ends the work a document leaves, so none takes it meanwhile, and the one it
    takes, so none deletes it; whether that is there. By their ids, so of two documents changing places
    neither waits for the other for good; after the tree's lock and before a name's."""
    there = taken is None
    for work_id in sorted({left, taken} - {None}):  # type: ignore[type-var]
        lock = "FOR KEY SHARE" if work_id == taken else "FOR UPDATE"
        cursor = await connection.execute(f"SELECT FROM work WHERE id = %s {lock}", (work_id,))
        there |= await cursor.fetchone() is not None and work_id == taken
    return there


async def delete_left(connection: psycopg.AsyncConnection, work_id: UUID, document_id: UUID) -> bool:
    """Whether the document's work, held by ``hold_works``, was deleted, having no IRI and no other document;
    else it is the document's still. Its id stays an entity's, as a deleted document's does."""
    released = await connection.execute(_RELEASE, {"work": work_id, "document": document_id})
    if released.rowcount == 0:
        return False
    await connection.execute("DELETE FROM work WHERE id = %s", (work_id,))
    return True
