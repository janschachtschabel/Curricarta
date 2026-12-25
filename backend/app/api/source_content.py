"""Who may read the content of a register entry - its file, its conversion (plan M1, 1.10, 3.6).

Its owner and the editors. The content of an entry of no account (seed, research) goes, beside
them, to whom THIRD_PARTY_MARKDOWN names: ``hidden`` nobody, ``accounts`` every account,
``public`` visitors too - these only where PUBLIC_ACCESS lets them in at all: the stricter rule
holds. Whatever the setting, only an entry whose wording may be told whole goes to them - its rights allow it
(``amtlich``, ``offen_lizenziert``) and THIRD_PARTY_VERBATIM is ``full`` -: the queries ask it
(app/db/access.py, ``content_of_no_account``).
Another account's upload is the 404 of an entry that does not exist.
"""

from typing import Any
from uuid import UUID

import psycopg
from fastapi import HTTPException

from app.api.errors import Refusal
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.source_queries import Reader, get_source, ownerless_source

EDITORS = frozenset({"redaktion", "admin"})


def viewer(who: Principal) -> Reader:
    """The caller, an account, for a query that asks who sees an entry or a document and nothing of what is
    told of its content: that, it says, is closed to others."""
    assert who.account_id is not None  # noqa: S101 - a principal of no account is anonymous
    return Reader(account_id=who.account_id, sees_all=bool(who.roles & EDITORS))


def reader(who: Principal, settings: Settings) -> Reader:
    """The caller, an account, as the queries ask them; what others may be told as the service is set."""
    assert who.account_id is not None  # noqa: S101 - a principal of no account is anonymous
    return Reader(
        account_id=who.account_id,
        sees_all=bool(who.roles & EDITORS),
        verbatim=settings.third_party_verbatim,
        opened=settings.third_party_markdown != "hidden",
    )


def visitors_may_read(settings: Settings) -> bool:
    """Whether a visitor may read any entry's content; where not, the routes refuse one before
    they take a database connection."""
    return settings.third_party_markdown == "public" and settings.public_access != "off"


def refuse_visitor() -> HTTPException:
    return HTTPException(401, "A token is needed.", headers={"WWW-Authenticate": "Bearer"})


async def content_row(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, source_id: UUID
) -> dict[str, Any]:
    """The entry, where ``who`` may read its content; 401, 404 or 403 ``file_hidden`` otherwise."""
    if who.anonymous:
        row = None
        if visitors_may_read(settings):
            row = await ownerless_source(connection, source_id, verbatim=settings.third_party_verbatim)
        if row is None:
            raise refuse_visitor()
        return row
    found = await get_source(connection, reader(who, settings), source_id)
    if found is None:
        raise HTTPException(404, "No such register entry.")
    row = found[0]
    if not row["content_open"]:
        raise Refusal(403, "file_hidden", "The file of this entry is for its editors only.")
    return row
