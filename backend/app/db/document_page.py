"""A page of the documents an account reads, searched and filtered (plan M4v A4).

What the reader reads is found first, by the rule of app/db/access.py, and held (MATERIALIZED); the search,
the filters, the count and the order see nothing else. So neither the total nor the time a search takes tells
of a document that is not theirs. The rows of the page and the count are of one moment.

The list behind a cell of the map (plan M4 A4) is such a page too: of what the cell counts, by the condition
it counts by (app/db/coverage.py).
"""

from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.access import DOCUMENT_READABLE
from app.db.countries import countries_of
from app.db.coverage import Cell, cell
from app.db.documents import TOLD, Document, document_of
from app.db.searched import holds
from app.db.source_queries import Reader, like_pattern
from app.sources.register import EDUCATION_SECTORS


def _page(place: str) -> str:
    """The page of what ``place`` lets through beside the other filters."""
    return f"""
WITH readable AS MATERIALIZED (
    SELECT d.id, d.title, d.issuer, d.work_id, d.regions, d.sector_iri, d.created_at,
        d.id IN (SELECT p.document_id FROM publication p) AS published
    FROM document d WHERE {DOCUMENT_READABLE}
), found AS MATERIALIZED (
    SELECT r.id, r.created_at FROM readable r LEFT JOIN work w ON w.id = r.work_id
    WHERE (%(pattern)s::text IS NULL OR {holds("r.title")} OR {holds("r.issuer")} OR {holds("w.title")})
        AND {place}
        AND (%(sector)s::text IS NULL OR r.sector_iri IN (
            SELECT c.iri FROM vocab_concept c WHERE c.scheme_iri = %(sectors)s AND c.notation = %(sector)s))
        AND (%(published)s::boolean IS NULL OR r.published = %(published)s)
), listed AS MATERIALIZED (
    SELECT f.id FROM found f ORDER BY f.created_at DESC, f.id DESC LIMIT %(limit)s OFFSET %(offset)s
)
SELECT counted.total, page.* FROM (SELECT count(*) AS total FROM found) counted
LEFT JOIN (SELECT {TOLD} FROM document d WHERE d.id IN (SELECT l.id FROM listed l)) page ON true
ORDER BY page.created_at DESC, page.id DESC
"""  # noqa: S608 - fixed parts


_PAGE = _page(f"(%(region)s::text IS NULL OR %(region)s = ANY ({countries_of('r', 'w')}))")
_CELL = _page(cell("r.id"))


@dataclass(frozen=True)
class PageFilters:
    text: str | None = None  # in the title, the issuer or the work's title (app/db/searched.py)
    region: str | None = None  # a notation, "DE-NW": of the document, else of its work (app/db/countries.py)
    sector: str | None = None  # a notation, "school"
    published: bool | None = None
    cell: Cell | None = None  # of the map: its list, its sector and country then instead of those above


async def documents_page(
    connection: psycopg.AsyncConnection, reader: Reader, filters: PageFilters, *, limit: int, offset: int
) -> tuple[list[Document], int]:
    """The documents ``reader`` reads that fit the filters, the newest first, and how many there are."""
    params = reader.binds() | {
        "pattern": None if filters.text is None else like_pattern(filters.text),
        "region": filters.region, "sector": filters.sector, "sectors": EDUCATION_SECTORS,
        "published": filters.published, "limit": limit, "offset": offset,
    }  # fmt: skip
    async with connection.cursor(row_factory=dict_row) as cursor:
        if filters.cell is None:
            await cursor.execute(_PAGE, params)
        else:
            await cursor.execute(_CELL, params | filters.cell.binds())
        rows = await cursor.fetchall()
    total: int = rows[0]["total"]  # a row without a document where the page is empty
    documents = [{name: value for name, value in row.items() if name != "total"} for row in rows]
    return [document_of(row) for row in documents if isinstance(row["id"], UUID)], total
