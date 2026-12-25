"""A frozen document published to every account, and taken back (plan M4v A4; app/db/publications.py): the
first by the editors (Redaktion, Admin) alone, the second by them and by the owner of the document's entry.

Published, it is every account's to read from the next answer on; what they are told of its wording follows
the rights of its entry, then and later (app/db/access.py). Refused with 409: a draft (``not_frozen``), an
import from MEM-Schule (``mem_not_published``), and a document of another account's entry
(``private_entry``), which that account alone publishes, where it is an editor's; and where the request
names the rights status the editor was shown, one of an entry that has another by now (``rights_changed``).
To take back is any editor's, and the owner's of its entry, editor or not and whoever made the document: it
is their file that is shown. Both may be asked again and change nothing then; to who read the document only
as it was published, it is none after that (404). A later revision is published for itself; the
one before stays so until it is taken back. Audited as ``document.publish`` and ``document.withdraw`` with
the audience and the rights status then.
"""

from typing import Annotated, Literal, assert_never
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_account
from app.api.document_access import NOT_YOURS_TO_EDIT, editable_document, reader, visible_document
from app.api.documents import DocumentOut, document_out
from app.api.edit_answers import Responses, audit
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.db.publications import NotTheirs, PrivateEntry, RightsChanged, Unfit, publish, withdraw
from app.sources.register import RightsStatus

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]


def _refused(not_editor: str) -> Responses:
    return {
        403: {"model": ErrorBody, "description": f"not_editor: {not_editor}; {NOT_YOURS_TO_EDIT}"},
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
    }


class PublicationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audience: Literal["accounts"]  # to whom: every account, no visitor
    rights_status: Annotated[
        RightsStatus | None,
        Field(
            description="the entry's rights status the editor was shown, by which others read the wording:"
            " refused where it is another by now; left out, it is not asked"
        ),
    ] = None


@router.put(
    "/documents/{document_id}/publication",
    summary="Publish the frozen document to every account - the editors alone",
    responses=_refused("the editors alone publish")
    | {
        409: {
            "model": ErrorBody,
            "description": "not_frozen; mem_not_published: an import from MEM-Schule never is;"
            " private_entry: its entry is another account's, which alone may publish it;"
            " rights_changed: the entry's rights status is no more the one given",
        }
    },
)
async def publish_a_document(
    document_id: UUID, body: PublicationIn, request: Request, who: Account
) -> DocumentOut:
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        async with connection.transaction():
            await editable_document(connection, who, settings, document_id)
            if not who.roles & EDITORS:
                raise Refusal(403, "not_editor", "Only the editors publish a document.")
            try:
                rights = await publish(connection, reader(who, settings), document_id, body.rights_status)
            except PrivateEntry:
                raise Refusal(
                    409, "private_entry", "The document's entry is another account's: that one publishes it."
                ) from None
            except RightsChanged:
                raise Refusal(
                    409,
                    "rights_changed",
                    "The rights of the document's entry have changed: look at them again.",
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
    summary="Take the document's publication back - the editors, and the owner of its entry",
    responses=_refused("to take back is the editors' and its entry's owner's"),
)
async def withdraw_a_document(document_id: UUID, request: Request, who: Account) -> Response:
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await visible_document(connection, who, settings, document_id)
        try:
            rights = await withdraw(connection, reader(who, settings), document_id)
        except NotTheirs:
            await editable_document(connection, who, settings, document_id)  # to a mere reader, as everywhere
            raise Refusal(
                403, "not_editor", "Only the editors and the owner of its entry take a publication back."
            ) from None
        if rights is not None:
            await _audit(connection, who, "document.withdraw", document_id, "accounts", rights)
    return Response(status_code=204)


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
