"""To whom a frozen document's Kern exports are given, and what of it (plan M4v A3; app/api/kern_export.py,
app/api/concepts_export.py).

Who edits the document and reads its entry's content gets all of it. Any other account gets, once it is
published, what the pages show them - and only while the rights of its entry let its wording be told whole
(403 ``wording_hidden``): a file is made of wordings, and cannot be called back. An owner whose entry was
closed to them is another account here as on the pages (app/api/document_access.py).

All of that is asked three times, so that a publication taken back or a status changed meanwhile counts:
before the request is counted (``admitted``), in the snapshot the rows are read in (``rows_to_export``), and
once the file is made, which may take a minute, before any of it is sent (``still_told``). The others' rows
are read for a reader of no rights (``any_other``), never for the caller: what a file holds is what every
other account is told.
"""

from collections.abc import Awaitable, Callable
from uuid import UUID

import psycopg
from fastapi import Request

from app.api.document_access import readable_document, reader, require_wording
from app.api.errors import Refusal
from app.api.limits import within_limit
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.documents import Document
from app.db.source_queries import Reader, any_other
from app.exports.kern_rows import in_one_snapshot

RETRY_AFTER_S = 30
EXPORT_REFUSED = (
    "wording_hidden: the rights of its entry do not let others read its wording; "
    "file_hidden: the entry's content is no longer its owner's to read, and the document is not published"
)


async def admitted(request: Request, who: Principal, document_id: UUID) -> UUID | None:
    """That the caller may export the document, the request counted (429 ``too_many_exports``): their account
    where they do not edit it, None where they do - for whom a place is asked (app/exports/kern_export.py,
    ``KernExporter.place``). 404 ``no_document``, 403 as the module says, 409 ``export_not_frozen``."""
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    settings: Settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        document = await _exported(connection, who, settings, document_id)
        await within_limit(
            connection, who.account_id, "export", settings.exports_per_minute, "too_many_exports"
        )
    return None if document.may_edit else who.account_id


async def rows_to_export[T](
    request: Request,
    who: Principal,
    document_id: UUID,
    read: Callable[[psycopg.AsyncConnection, UUID, Reader], Awaitable[T]],
) -> T:
    """What ``read`` gives of the document as the caller is told it. Refused as ``admitted``."""
    settings: Settings = request.app.state.settings

    async def told(connection: psycopg.AsyncConnection) -> T:
        document = await _exported(connection, who, settings, document_id)
        others = any_other(settings.third_party_verbatim)
        return await read(connection, document.id, reader(who, settings) if document.may_edit else others)

    async with request.app.state.pool.connection() as connection:  # idle: the rows in one snapshot
        return await in_one_snapshot(connection, told)


async def still_told(request: Request, who: Principal, document_id: UUID, *, for_others: bool) -> None:
    """That the caller is still told what the file made holds. Refused as ``admitted``; 503
    ``export_unavailable`` where the file is that of who edits the document and they do no more: asked again,
    they get the others'."""
    async with request.app.state.pool.connection() as connection:
        document = await _exported(connection, who, request.app.state.settings, document_id)
    if not (for_others or document.may_edit):
        raise unavailable("The rights to the document changed meanwhile: try again.")


def unavailable(why: str) -> Refusal:
    """No file this time, with when to try again."""
    return Refusal(503, "export_unavailable", why, {"Retry-After": str(RETRY_AFTER_S)})


async def _exported(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, document_id: UUID
) -> Document:
    document = await readable_document(connection, who, settings, document_id)
    require_wording(document)
    if document.frozen_at is None:
        raise Refusal(409, "export_not_frozen", "Only a frozen document is exported: freeze it first.")
    return document
