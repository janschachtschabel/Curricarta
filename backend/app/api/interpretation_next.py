"""The way through a document's interpretation (plan M3b H3; app/db/interpretation_next.py): the next
statement or title to review, outdated or held back. Read by who reads the interpretation."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.api.deps import require_account
from app.api.document_access import readable_document
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.core.auth import Principal
from app.db.interpretation_next import NextKind, RowKind, next_row

router = APIRouter(prefix="/api/v1", tags=["interpretation"], responses=AUTH_RESPONSES)


class NextRowOut(BaseModel):
    # none where none is left in the direction asked for: it does not start over
    kind: RowKind | None
    id: UUID | None
    position: int | None  # among those of the kind there are now, from 1
    total: int  # as the status counts them, statements and titles; 0 once all are seen to


@router.get(
    "/documents/{document_id}/interpretation/next",
    summary="The next statement or title to review, outdated or held back, in the tree's order",
    responses={
        403: {
            "model": ErrorBody,
            "description": "file_hidden: the entry's content is no longer yours to read",
        },
        404: {
            "model": ErrorBody,
            "description": "no_document: none the caller may read; no_statement: `after` is no statement or "
            "node of the document",
        },
    },
)
async def read_next(
    document_id: UUID,
    request: Request,
    who: Annotated[Principal, Depends(require_account)],
    kind: NextKind,
    after: UUID | None = None,
    direction: Literal["forward", "back"] = "forward",
) -> NextRowOut:
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        await readable_document(connection, who, request.app.state.settings, document_id)
        found = await next_row(connection, document_id, kind, after=after, back=direction == "back")
    if found is None:
        raise Refusal(404, "no_statement", "The document has no such statement or node.")
    return NextRowOut.model_validate(found.__dict__)
