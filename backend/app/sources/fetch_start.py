"""The start of a listed entry's fetch (the job source.fetch_listed, app/sources/fetch_job.py), one for the
route an editor asks (app/api/source_fetch.py) and for the beat of the batches (app/batches/beat.py).

It runs in the caller's transaction. What it refuses for good comes as ``FetchRefused`` with a code; a fetch
of the entry waiting or running as ``OpenJob``, the limit of a minute (URL_IMPORTS_PER_MINUTE) as
``RateLimited``: both pass.
"""

from typing import Any, Literal
from uuid import UUID

import psycopg

from app.api.source_content import reader
from app.core.auth import Principal
from app.core.logging import current_request_id
from app.core.settings import Settings
from app.db.accounts import record_audit
from app.db.rate_limits import RateLimited, take
from app.db.source_fetches import fetch_key
from app.db.source_queries import get_source
from app.jobs.queue import OpenJob, account_lane, enqueue, open_job
from app.sources.fetch_job import LISTED_KIND


class FetchRefused(Exception):
    """No fetch is begun: ``no_entry``, ``private_entry`` (an account's), ``has_file``, ``no_address``."""

    def __init__(
        self, code: Literal["no_entry", "private_entry", "has_file", "no_address"], message: str
    ) -> None:
        super().__init__(message)
        self.code, self.message = code, message


async def begin_fetch(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    who: Principal,
    source_id: UUID,
    *,
    batch: UUID | None = None,
) -> UUID:
    """The job that fetches the entry's file, for ``who``, an editor. It counts as an import by address; one
    open already counts for nothing. The audit names the ``batch`` it is started for."""
    assert who.account_id is not None  # noqa: S101 - an editor's account
    key = fetch_key(source_id)
    found = await get_source(connection, reader(who, settings), source_id)
    if found is None:
        raise FetchRefused("no_entry", "No such register entry.")
    _fetchable(found[0])
    if (waiting := await open_job(connection, key)) is not None:
        raise OpenJob(waiting)
    try:
        await take(connection, who.account_id, "source.import", per_minute=settings.url_imports_per_minute)
    except RateLimited:
        # one started at once took the last of the limit while this waited for the count: followed
        if (waiting := await open_job(connection, key)) is not None:
            raise OpenJob(waiting) from None
        raise
    lane, payload = account_lane(who.account_id), {"source_id": str(source_id)}
    job_id = await enqueue(connection, LISTED_KIND, lane, payload, unique_key=key)
    await record_audit(
        connection,
        who.account_id,
        who.name,
        "source.fetch",
        f"source:{source_id}",
        {"job": str(job_id)} | ({"batch": str(batch)} if batch else {}),
        current_request_id(),
    )
    return job_id


def _fetchable(row: dict[str, Any]) -> None:
    if row["owner_id"] is not None:
        raise FetchRefused("private_entry", "The entry is an account's: its owner has it fetched.")
    if row["file_id"] is not None:
        raise FetchRefused("has_file", "The entry has its file.")
    if row["url"] is None:
        raise FetchRefused("no_address", "The entry has no address to fetch.")
