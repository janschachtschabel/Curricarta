"""Who reads a document through the API, and who edits it (plan M1 7a, M4v A1), as app/db/access.py rules.

Its owner and the editors (Redaktion, Admin) read and edit it. Any other account reads it once it is
published; before, it is none to them - 404, the same answer as to a document that does not exist. What
changes a document or shows its working state - its runs, findings and work packages, the interpretation's
progress, its proposals - is for who edits it (``editable_document``), and tells a mere reader so: 403
``not_yours_to_edit``, which gives away nothing, as they read the document.

What a route shows of a document's rows and words, its queries decide (app/db/access.py):
``readable_document`` gives the document, ``Document.wording`` how much of its wording the caller is told, for
the answer to say so. Where the wording is all there is to show, ``require_wording`` refuses it as a whole
(403 ``wording_hidden``). A route that changes a document and answers with its words asks ``editable_content``
- an owner whose entry was closed to them does not read on through what their changes answer.
"""

from typing import Any
from uuid import UUID

import psycopg
from fastapi import HTTPException

from app.api.errors import ErrorBody, Refusal
from app.api.source_content import content_row, reader
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.documents import Document, get_document, get_editable_document

__all__ = ["reader"]  # the caller as the queries ask them, for the routes of a document

# the 403s of the routes that edit a document or show its working state, and of those among them that ask for
# its content too
NOT_YOURS_TO_EDIT = "not_yours_to_edit: a published document the caller reads, but does not edit"
EDITED: dict[int | str, dict[str, Any]] = {403: {"model": ErrorBody, "description": NOT_YOURS_TO_EDIT}}
CONTENT_EDITED: dict[int | str, dict[str, Any]] = {
    403: {
        "model": ErrorBody,
        "description": f"{NOT_YOURS_TO_EDIT}; file_hidden: the entry's content is no longer yours to read",
    }
}


async def visible_document(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, document_id: UUID
) -> Document:
    """The document, if the caller may read it; else 404 ``no_document``. For what is read alone, and for the
    answer to a change made."""
    document = await get_document(connection, reader(who, settings), document_id)
    if document is None:
        raise Refusal(404, "no_document", "No such document.")
    return document


async def editable_document(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, document_id: UUID
) -> Document:
    """The document, if the caller may edit it; else 403 ``not_yours_to_edit`` where they may read it, and 404
    ``no_document`` where not. For what changes it, and for its working state."""
    document = await get_editable_document(connection, reader(who, settings), document_id)
    if document is None:
        await visible_document(connection, who, settings, document_id)
        raise Refusal(
            403, "not_yours_to_edit", "The document is yours to read: its owner and the editors edit it."
        )
    return document


async def readable_document(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, document_id: UUID
) -> Document:
    """The document, where the caller may read it (else 404 ``no_document``) and what stands in it: who edits
    it while its entry's content is theirs to read, and once it is published every account, whether they see
    the entry or not - what each is told of it, the queries say. An owner whose entry was closed to them reads
    one not published no more: 403 ``file_hidden``."""
    document = await visible_document(connection, who, settings, document_id)
    if not document.may_edit and not document.published:
        raise _closed()
    return document


def require_wording(document: Document) -> None:
    """403 ``wording_hidden`` where the caller is not told the document's wording whole."""
    if document.wording != "full":
        raise Refusal(403, "wording_hidden", "The rights of its entry do not let others read its wording.")


async def editable_content(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, document_id: UUID
) -> Document:
    """The document, where the caller may edit it (``editable_document``) and read its entry's content (else
    403 ``file_hidden``): for a change that answers with the document's words, and for working state that
    holds them."""
    document = await editable_document(connection, who, settings, document_id)
    await readable_content(connection, who, settings, document)
    return document


async def readable_content(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, document: Document
) -> None:
    """The entry's content still the caller's to read, as when the document was made - an owner's own,
    every entry while an editor, one of no account while THIRD_PARTY_MARKDOWN and THIRD_PARTY_VERBATIM open
    it."""
    try:
        await content_row(connection, who, settings, document.source_id)
    except HTTPException as hidden:  # an entry no longer the caller's to see at all: hidden as well
        if hidden.status_code != 404:
            raise
        raise _closed() from None


def _closed() -> Refusal:
    return Refusal(403, "file_hidden", "The content of this entry is no longer yours to read.")
