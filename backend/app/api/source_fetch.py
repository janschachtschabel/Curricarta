"""The file of a listed entry fetched on an editor's word (plan M4v, B1): POST /sources/{id}/fetch starts
the job source.fetch_listed (app/sources/fetch_job.py), which asks the entry's host only as it allows.

For entries of no account alone - the seeds' candidates -, with an address and without their file: an
account's own entry was fetched when it was made, and is its owner's (409 ``private_entry``). One
fetch of an entry at a time: a second start answers 200 with the one waiting or running, whoever
started it, and counts for nothing; a new one counts as an import by address (URL_IMPORTS_PER_MINUTE).
Editors see at the entry how its fetch stands (``fetch``), another editor's too, whose job they may not
follow.
"""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.api.deps import require_role
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.jobs import JobOut, job_out
from app.api.limits import within_limit
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.core.logging import current_request_id
from app.db.accounts import record_audit
from app.db.source_fetches import fetch_key, fetch_state
from app.db.source_queries import Reader, get_source
from app.jobs.queue import OpenJob, account_lane, enqueue, open_job
from app.jobs.state import job_state
from app.sources.fetch_job import LISTED_KIND

router = APIRouter(prefix="/api/v1", tags=["sources"], responses=AUTH_RESPONSES)
Editor = Annotated[Principal, Depends(require_role(*EDITORS))]


class FetchOut(BaseModel):
    """How the fetch of a listed entry stands."""

    job_id: UUID | None  # of the one waiting or running
    error_code: str | None  # why the last one failed (a job's code), where none waits or runs
    rests_until: datetime | None  # from when on the host may be asked again, where it asked to wait


@router.post(
    "/sources/{source_id}/fetch",
    summary="Have the file of a listed entry fetched, as its host allows (editors)",
    status_code=202,
    responses={
        200: {"model": JobOut, "description": "The entry's fetch waiting or running: none is made"},
        404: {"model": ErrorBody, "description": "No such entry"},
        409: {
            "model": ErrorBody,
            "description": "private_entry: the entry is an account's; has_file: it has its file;"
            " no_address: it has no address to fetch",
        },
        429: {
            "model": ErrorBody,
            "description": "too_many_imports: the account's fetches by address of the minute are used up"
            " (Retry-After); too_many_requests: too many failed sign-ins from this address",
        },
    },
)
async def start_fetch(source_id: UUID, request: Request, response: Response, who: Editor) -> JobOut:
    assert who.account_id is not None  # noqa: S101 - require_role refuses visitors
    key = fetch_key(source_id)
    limit = request.app.state.settings.url_imports_per_minute
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                found = await get_source(connection, Reader(who.account_id, sees_all=True), source_id)
                if found is None:
                    raise HTTPException(404, "No such register entry.")
                _fetchable(found[0])
                if (waiting := await open_job(connection, key)) is not None:
                    raise OpenJob(waiting)
                try:
                    await within_limit(connection, who.account_id, "source.import", limit, "too_many_imports")
                except Refusal:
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
                    {"job": str(job_id)},
                    current_request_id(),
                )
        except OpenJob as open_one:  # rolled back, the count with it
            response.status_code = 200
            job_id = open_one.job_id
        state = await job_state(connection, job_id, None)
    assert state is not None  # noqa: S101 - made or found just now
    return job_out(state)


def _fetchable(row: dict[str, Any]) -> None:
    if row["owner_id"] is not None:
        raise Refusal(409, "private_entry", "The entry is an account's: its owner has it fetched.")
    if row["file_id"] is not None:
        raise Refusal(409, "has_file", "The entry has its file.")
    if row["url"] is None:
        raise Refusal(409, "no_address", "The entry has no address to fetch.")


async def fetch_of(
    connection: psycopg.AsyncConnection, row: dict[str, Any], who: Principal
) -> dict[str, Any] | None:
    """What ``who`` is told of the entry's fetch: None for no editor, and where none can be started."""
    if not who.roles & EDITORS or row["owner_id"] or row["file_id"] or row["url"] is None:
        return None
    return (await fetch_state(connection, row["id"], row["url"])).__dict__
