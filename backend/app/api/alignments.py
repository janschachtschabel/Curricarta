"""The alignment of the confirmed concepts to authority data - Wikidata, the GND, ESCO - as the editors run it
(plan M3c D2; app/pipeline/alignment.py): its start, how far it has come and what there is to do, and the
entries they look up. What they decide is in app/api/alignment_decisions.py.

By the editors (Redaktion, Admin) alone: the role is asked before anything is read. A run is of the whole
service, one at a time, by rule or by the model: a start while one waits or runs gives that back (200),
whoever's it is. Of two starts at once the second waits on the first's job (its unique key) and gives way to
it. It starts where INTERPRETATION_ENABLED is set (409 ``interpretation_locked``) and a release of one of the
three systems is loaded (``authority_not_loaded``), in one transaction with its entry in the audit log. The
rules ask no model, so their run takes no admission as a model job; the model's is charged to who starts it.

A run's job is followed and cancelled at /api/v1/jobs by who started it and the admins: in the status it is
named only to them, while every editor sees how far it has come. The entries are read in the database alone,
no net is asked, and neither the words asked nor an entry's go into a log.
"""

from datetime import date, datetime
from typing import Annotated, Literal, get_args
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict

from app.api.concept_answers import NOT_EDITOR, editors_only
from app.api.deps import require_account
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.jobs import JobOut, Progress, job_out
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.alignment_lookup import count_due
from app.db.alignment_proposals import review_counts
from app.db.authority import Release, Source, active_release
from app.db.authority_search import entries_like
from app.db.candidates import SEARCHED_SIGNS
from app.domain.alignment import System
from app.domain.text import storable
from app.jobs.queue import JobStatus, OpenJob, account_lane, enqueue, last_jobs, open_job
from app.jobs.state import job_state
from app.pipeline.alignment import ALIGN_KIND, ALIGNMENT_KEY, SYSTEMS

router = APIRouter(prefix="/api/v1", tags=["alignments"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
MOST_ENTRIES = 20
Closed = Literal["interpretation_locked", "authority_not_loaded"]
Releases = dict[Source, Release | None]


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: bool  # whether the model chooses among the cases the rules left open, at the starter's cost


class RunJobOut(BaseModel):
    """The run waiting or running, else the one that ended last."""

    kind: str  # align.run: by rule; align.choose: by the model
    status: JobStatus
    progress: Progress | None
    error_code: str | None
    # to who may follow and cancel it (/api/v1/jobs/{id}, …/cancel): who started it, an admin; else null
    job_id: UUID | None
    created_at: datetime
    finished_at: datetime | None


class SourceOut(BaseModel):
    source: Source
    version: str | None  # of the release that is read; none before the first load, as of the two dates
    released_on: date | None  # when its files were made
    loaded_at: datetime | None


class CountsOut(BaseModel):
    system: System
    due: int  # concepts a run by rule would look up; none where the system is not loaded
    # what the list (/alignments/review) has: cases left open, proposals, confirmed ones whose entry is gone
    open: int
    unreviewed: int
    target_gone: int


class RunOut(BaseModel):
    enabled: bool  # the interpretation's switch: off, nothing is started
    closed: Closed | None  # why nobody may start a run now, the code a start is refused with
    job: RunJobOut | None  # none before the first start
    sources: list[SourceOut]  # each there may be, loaded or not
    counts: list[CountsOut]  # of each system concepts are aligned to


class EntryOut(BaseModel):
    id: str  # what an alignment set by hand names
    kind: str  # ESCO's skills alone are aligned to, not its occupations and groups
    label: str
    description: str | None
    code: str | None
    ambiguous: bool  # a disambiguation page
    version: str  # of the release it is of


@router.post(
    "/alignments/run",
    summary="Start a run that aligns the concepts, or follow the one waiting or running - the editors alone",
    status_code=202,
    responses={
        200: {"model": JobOut, "description": "The run waiting or running, by rule or model: none is made"},
        403: {"model": ErrorBody, "description": "not_editor; with the model no_budget: no tokens left"},
        409: {
            "model": ErrorBody,
            "description": "interpretation_locked: switched off (INTERPRETATION_ENABLED); "
            "authority_not_loaded: no release of Wikidata, the GND or ESCO",
        },
        429: {
            "model": ErrorBody,
            "description": "with the model too_many_jobs, too_many_starts: wait and try again",
        },
    },
)
async def start_run(body: RunIn, request: Request, response: Response, who: Account) -> JobOut:
    editors_only(who)
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                closed = _closed(request.app.state.settings, await _releases(connection))
                if closed == "interpretation_locked":
                    raise Refusal(409, "interpretation_locked", "The interpretation is switched off here.")
                if (waiting := await open_job(connection, ALIGNMENT_KEY)) is not None:
                    raise OpenJob(waiting)
                if closed == "authority_not_loaded":
                    raise Refusal(409, "authority_not_loaded", "No authority data are loaded here.")
                if body.model:
                    # C4 JOINS HERE: admit_model_start, then its kind in place of ALIGN_KIND below
                    raise HTTPException(501, "The model's run cannot be started yet.")
                job_id = await enqueue(
                    connection, ALIGN_KIND, account_lane(who.account_id), unique_key=ALIGNMENT_KEY
                )
                details = {"job": str(job_id), "kind": ALIGN_KIND}
                await audit(connection, who, "alignment.start", "alignments", details)
        except OpenJob as open_one:
            response.status_code = 200
            job_id = open_one.job_id
        state = await job_state(connection, job_id, None)  # maybe another editor's
    assert state is not None  # noqa: S101 - jobs are not deleted
    return job_out(state)


@router.get(
    "/alignments/run",
    summary="How far the last run has come, the releases it reads, and what there is to do",
    responses=NOT_EDITOR,
)
async def read_run(request: Request, who: Account) -> RunOut:
    editors_only(who)
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        releases = await _releases(connection)
        waiting = await review_counts(connection)
        counts = []
        for system in SYSTEMS:
            release = releases[system]
            due = 0 if release is None else await count_due(connection, system, release.id)
            counts.append(CountsOut(system=system, due=due, **vars(waiting[system])))
        return RunOut(
            enabled=settings.interpretation_enabled,
            closed=_closed(settings, releases),
            job=await _last_job(connection, who),
            sources=[_source(source, release) for source, release in releases.items()],
            counts=counts,
        )


@router.get(
    "/authority/{system}",
    summary="The entries of a source that fit the words asked - the editors alone",
    responses=NOT_EDITOR,
)
async def find_entries(
    system: Source,
    request: Request,
    who: Account,
    q: Annotated[
        str,
        Query(
            min_length=1,
            max_length=SEARCHED_SIGNS,
            description="Words of ESCO and the KldB; a name or an id of Wikidata and the GND",
        ),
        AfterValidator(storable),
    ],
) -> list[EntryOut]:
    """None where the source is not loaded: the run's status says which are."""
    editors_only(who)
    async with request.app.state.pool.connection() as connection:
        found = await entries_like(connection, system, q, limit=MOST_ENTRIES)
    return [EntryOut.model_validate(vars(entry)) for entry in found]


async def _releases(connection: psycopg.AsyncConnection) -> Releases:
    return {source: await active_release(connection, source) for source in get_args(Source)}


def _closed(settings: Settings, releases: Releases) -> Closed | None:
    """Why no run is started now; the job asks the same once more."""
    if not settings.interpretation_enabled:
        return "interpretation_locked"
    if all(releases[system] is None for system in SYSTEMS):
        return "authority_not_loaded"
    return None


async def _last_job(connection: psycopg.AsyncConnection, who: Principal) -> RunJobOut | None:
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    last = (await last_jobs(connection, [ALIGNMENT_KEY])).get(ALIGNMENT_KEY)
    if last is None:
        return None
    state = await job_state(connection, last.id, None)
    assert state is not None  # noqa: S101 - jobs are not deleted
    follows = (
        "admin" in who.roles or await job_state(connection, last.id, account_lane(who.account_id)) is not None
    )
    return RunJobOut.model_validate(vars(state) | {"job_id": last.id if follows else None})


def _source(source: Source, release: Release | None) -> SourceOut:
    if release is None:
        return SourceOut(source=source, version=None, released_on=None, loaded_at=None)
    return SourceOut.model_validate(vars(release))
