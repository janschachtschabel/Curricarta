"""The works documents are editions of, looked up by title (plan M4v A4; app/db/works.py): for an editor who
sets a document's (PATCH /api/v1/documents/{id}/work), or an account that looks for a curriculum. An account
is told those it reads a document of, the editors every one."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.deps import require_account
from app.api.document_access import reader
from app.api.documents import WorkOut
from app.api.errors import AUTH_RESPONSES
from app.api.source_register import SearchText
from app.core.auth import Principal
from app.db.works import works_of

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
MOST_WORKS = 50


class WorksOut(BaseModel):
    works: list[WorkOut]
    truncated: bool  # there are more the caller may know of: ask with more of the title


@router.get("/works", summary="The works of the documents the caller may read, every one for the editors")
async def list_works(
    request: Request,
    who: Account,
    q: Annotated[SearchText | None, Query(description="in the title")] = None,
    limit: Annotated[int, Query(ge=1, le=MOST_WORKS)] = MOST_WORKS,
) -> WorksOut:
    async with request.app.state.pool.connection() as connection:
        found, more = await works_of(
            connection, reader(who, request.app.state.settings), (q or "").strip() or None, limit=limit
        )
    return WorksOut(works=[WorkOut.model_validate(work.__dict__) for work in found], truncated=more)
