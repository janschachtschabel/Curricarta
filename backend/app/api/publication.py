"""A frozen document published to every account, and taken back (plan M4v A4; app/db/publications.py), by the
editors (Redaktion, Admin) alone.

Published, it is every account's to read from the next answer on; what they are told of its wording follows
the rights of its entry, then and later (app/db/access.py). Refused with 409: a draft (``not_frozen``), an
import from MEM-Schule (``mem_not_published``), and a document of another account's entry (``private_entry``),
which that account alone publishes, where it is an editor's. To take back is any editor's. Both may be asked
again and change nothing then. A later revision is published for itself; the one before stays so
until it is taken back. Audited as ``document.publish`` and ``document.withdraw`` with the audience and the
entry's rights status then.
"""

from typing import Annotated, Literal, assert_never
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from app.api.deps import require_account
from app.api.document_access import NOT_YOURS_TO_EDIT, editable_document, reader, visible_document
from app.api.documents import DocumentOut, document_out
from app.api.edit_answers import Responses, audit
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.publications import PrivateEntry, Unfit, publish, withdraw

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
_REFUSED: Responses = {
    403: {
        "model": ErrorBody,
        "description": f"not_editor: the editors alone publish or take back; {NOT_YOURS_TO_EDIT}",
    },
    404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
}


class PublicationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audience: Literal["accounts"]  # to whom: every account, no visitor


@router.put(
    "/documents/{document_id}/publication",
    summary="Publish the frozen document to every account - the editors alone",
    responses=_REFUSED
    | {
        409: {
            "model": ErrorBody,
            "description": "not_frozen; mem_not_published: an import from MEM-Schule never is;"
            " private_entry: its entry is another account's, which alone may publish it",
        }
    },
)
async def publish_a_document(
    document_id: UUID, body: PublicationIn, request: Request, who: Account
) -> DocumentOut:
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        async with connection.transaction():
            await _for_the_editors(connection, who, settings, document_id)
            try:
                rights = await publish(connection, reader(who, settings), document_id)
            except PrivateEntry:
                raise Refusal(
                    409, "private_entry", "The document's entry is another account's: that one publishes it."
                ) from None
            except Unfit as error:
                raise _refusal(error) from error
            if rights is not None:
                await _audit(connection, who, "document.publish", document_id, body.audience, rights)
        return await document_out(
            connection, await visible_document(connection, who, settings, document_id), who
        )


@router.delete(
    "/documents/{document_id}/publication",
    status_code=204,
    summary="Take the document's publication back - the editors alone",
    responses=_REFUSED,
)
async def withdraw_a_document(document_id: UUID, request: Request, who: Account) -> Response:
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await _for_the_editors(connection, who, request.app.state.settings, document_id)
        rights = await withdraw(connection, document_id)
        if rights is not None:
            await _audit(connection, who, "document.withdraw", document_id, "accounts", rights)
    return Response(status_code=204)


async def _for_the_editors(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, document_id: UUID
) -> None:
    await editable_document(connection, who, settings, document_id)
    if not who.roles & EDITORS:
        raise Refusal(403, "not_editor", "Only the editors publish a document or take it back.")


async def _audit(
    connection: psycopg.AsyncConnection,
    who: Principal,
    action: str,
    document_id: UUID,
    audience: str,
    rights: str,
) -> None:
    details = {"audience": audience, "rights_status": rights}
    await audit(connection, who, action, f"document:{document_id}", details)


def _refusal(unfit: Unfit) -> Refusal:
    match unfit.code:
        case "not_frozen":
            return Refusal(409, "not_frozen", "A draft is not published: freeze it first.")
        case "mem_import":
            return Refusal(409, "mem_not_published", "An import from MEM-Schule is not published.")
        case _:
            assert_never(unfit.code)
