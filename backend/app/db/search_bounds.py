"""What bounds one search in the wording of curricula (plan M4 A5; app/db/wording_search.py): the time of all
its queries together, and how many of the reader's own drafts it reads, whose words are told each time."""

import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Final, Protocol
from uuid import UUID

import psycopg

DRAFTS: Final = 10  # own drafts searched at once, the ones changed last
DRAFT_SIGNS = 3_000_000  # of their text together, in bytes: more than one large curriculum
SECONDS = 10.0

_CONFIGURED = "SELECT setting::integer FROM pg_settings WHERE name = 'statement_timeout'"
# sizes as they are stored: no text is read for it
_SIZES = """
SELECT d.id, (SELECT coalesce(sum(coalesce(octet_length(s.verbatim), 0) + coalesce(octet_length(s.lead_in), 0)
        + pg_column_size(s.details)), 0) FROM statement s WHERE s.document_id = d.id)
    + (SELECT coalesce(sum(octet_length(n.original_title)), 0) FROM node n WHERE n.document_id = d.id)
FROM unnest(%(drafts)s::uuid[]) d (id)
"""


class Draft(Protocol):
    @property
    def id(self) -> UUID: ...


class SearchTooLong(Exception):
    """The search took longer than one may."""


class Bound:
    """The time of one search, from its making on. ``hold`` leaves the transaction's next query what is
    left of it, or the operators' own statement timeout where that is shorter."""

    def __init__(self) -> None:
        self._ends = time.monotonic() + SECONDS
        self._configured: int | None = None

    async def hold(self, connection: psycopg.AsyncConnection) -> None:
        left = int((self._ends - time.monotonic()) * 1000)
        if left <= 0:
            raise SearchTooLong
        async with connection.cursor() as cursor:
            if self._configured is None:
                await cursor.execute(_CONFIGURED)
                row = await cursor.fetchone()
                self._configured = row[0] if row else 0
            most = min(left, self._configured or left)
            await cursor.execute(f"SET LOCAL statement_timeout = {most:d}")


@asynccontextmanager
async def bounded() -> AsyncIterator[Bound]:
    """A search's bound; SearchTooLong where the server ended a query of it."""
    try:
        yield Bound()
    except psycopg.errors.QueryCanceled:
        raise SearchTooLong from None


async def drafts_within[D: Draft](connection: psycopg.AsyncConnection, drafts: Sequence[D]) -> list[D]:
    """Of the ``drafts``, the one changed last first, those that are searched. One too large for what is
    left is passed over, the smaller after it are not."""
    if not drafts:
        return []
    cursor = await connection.execute(_SIZES, {"drafts": [each.id for each in drafts[:DRAFTS]]})
    sizes: dict[UUID, int] = {draft: int(size) for draft, size in await cursor.fetchall()}
    left, within = DRAFT_SIGNS, list[D]()
    for draft in drafts[:DRAFTS]:
        if sizes[draft.id] <= left:
            left -= sizes[draft.id]
            within.append(draft)
    return within
