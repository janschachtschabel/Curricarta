"""The curricula the caller may read, page by page (plan M4v A4; app/db/document_page.py): their own, the
published ones, every one for the editors; searched and filtered among these alone. A row is the document
as GET /api/v1/documents/{id} gives it. Included before that route (app/api/app.py): ``page`` is no
document's id.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.deps import require_account
from app.api.document_access import reader
from app.api.documents import DocumentOut, Notation, documents_out
from app.api.errors import AUTH_RESPONSES
from app.api.source_register import MAX_OFFSET, SearchText
from app.core.auth import Principal
from app.db.document_page import PageFilters, documents_page

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]


class DocumentsPage(BaseModel):
    entries: list[DocumentOut]
    total: int  # of those the caller may read that fit
    limit: int
    offset: int


@router.get("/documents/page", summary="The curricula the caller may read, page by page, the newest first")
async def read_a_page(
    request: Request,
    who: Account,
    q: Annotated[SearchText | None, Query(description="in the title, the issuer or the work's title")] = None,
    region: Annotated[Notation | None, Query(description="DE-NW: one the document names itself")] = None,
    sector: Annotated[Notation | None, Query(description="a notation of cv:EducationSectors")] = None,
    published: Annotated[
        bool | None, Query(description="only published ones, or only those that are not")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> DocumentsPage:
    filters = PageFilters(text=(q or "").strip() or None, region=region, sector=sector, published=published)
    async with request.app.state.pool.connection() as connection:
        found, total = await documents_page(
            connection, reader(who, request.app.state.settings), filters, limit=limit, offset=offset
        )
        entries = await documents_out(connection, found, who)
    return DocumentsPage(entries=entries, total=total, limit=limit, offset=offset)
