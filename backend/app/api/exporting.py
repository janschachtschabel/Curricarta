"""To whom a frozen document's Kern exports are given, and what of it (plan M4v A3; app/api/kern_export.py,
app/api/concepts_export.py).

Who edits the document and reads its entry's content gets all of it. Any other account gets, once it is
published, what the pages show them - and only while the rights of its entry let its wording be told whole
(403 ``wording_hidden``): a file is made of wordings, and cannot be called back. An owner whose entry was
closed to them is another account here as on the pages (app/api/document_access.py).

All of that is asked twice: before the request is counted, and once more in the snapshot the rows are read in,
so that a publication taken back or a status changed in between counts. The others' rows are read for a reader
of no rights (``any_other``), never for the caller: what a file holds is what every other account is told.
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

EXPORT_REFUSED = (
    "wording_hidden: the rights of its entry do not let others read its wording; "
    "file_hidden: the entry's content is no longer its owner's to read, and the document is not published"
)


async def rows_to_export[T](
    request: Request,
    who: Principal,
    document_id: UUID,
    read: Callable[[psycopg.AsyncConnection, UUID, Reader], Awaitable[T]],
) -> T:
    """What ``read`` gives of the document as the caller is told it, the request counted (429
    ``too_many_exports``). 404 ``no_document``, 403 as the module says, 409 ``export_not_frozen``."""
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    settings: Settings = request.app.state.settings

    async def exported(connection: psycopg.AsyncConnection) -> Document:
        document = await readable_document(connection, who, settings, document_id)
        require_wording(document)
        if document.frozen_at is None:
            raise Refusal(409, "export_not_frozen", "Only a frozen document is exported: freeze it first.")
        return document

    async def told(connection: psycopg.AsyncConnection) -> T:
        document = await exported(connection)
        others = any_other(settings.third_party_verbatim)
        return await read(connection, document.id, reader(who, settings) if document.may_edit else others)

    async with request.app.state.pool.connection() as connection:
        await exported(connection)
        await within_limit(
            connection, who.account_id, "export", settings.exports_per_minute, "too_many_exports"
        )
    async with request.app.state.pool.connection() as connection:  # idle: the rows in one snapshot
        return await in_one_snapshot(connection, told)
