"""The file of a listed entry fetched on an editor's word (plan M4v, B1): POST /sources/{id}/fetch starts
the job source.fetch_listed (app/sources/fetch_start.py, fetch_job.py), which asks the entry's host only as
it allows.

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
from app.api.limits import too_many
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.db.rate_limits import RateLimited
from app.db.source_fetches import fetch_state
from app.jobs.queue import OpenJob
from app.jobs.state import job_state
from app.sources.fetch_start import FetchRefused, begin_fetch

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
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                job_id = await begin_fetch(connection, settings, who, source_id)
        except FetchRefused as refused:
            if refused.code == "no_entry":
                raise HTTPException(404, refused.message) from None
            raise Refusal(409, refused.code, refused.message) from None
        except RateLimited as limited:
            raise too_many("too_many_imports", limited) from None
        except OpenJob as open_one:  # rolled back, the count with it
            response.status_code = 200
            job_id = open_one.job_id
        state = await job_state(connection, job_id, None)
    assert state is not None  # noqa: S101 - made or found just now
    return job_out(state)


async def fetch_of(
    connection: psycopg.AsyncConnection, row: dict[str, Any], who: Principal
) -> dict[str, Any] | None:
    """What ``who`` is told of the entry's fetch: None for no editor, and where none can be started."""
    if not who.roles & EDITORS or row["owner_id"] or row["file_id"] or row["url"] is None:
        return None
    return (await fetch_state(connection, row["id"], row["url"])).__dict__
