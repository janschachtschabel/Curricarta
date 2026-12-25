"""The alignment of the confirmed concepts to authority data - Wikidata, the GND, ESCO - as the editors run it
(plan M3c D2; app/pipeline/alignment.py): its start, how far it has come and what there is to do, and the
entries they look up. What they decide is in app/api/alignment_decisions.py.

By the editors (Redaktion, Admin) alone: the role is asked before anything is read. A run is of the whole
service, one at a time, by rule or by the model: a start while one waits or runs gives that back (200),
whoever's it is. Of two starts at once the second waits on the first's job (its unique key) and gives way to
it. It starts where INTERPRETATION_ENABLED is set (409 ``interpretation_locked``) and a release of one of the
three systems is loaded (``authority_not_loaded``), in one transaction with its entry in the audit log. The
rules ask no model, so their run takes no admission as a model job. The model's is charged to who starts it
and admitted as every such job; it needs Wikidata or ESCO, and a case the workers' model was not asked about
(409 ``nothing_to_ask``; app/db/alignment_open.py), as ``to_ask`` of the counts has them.

A run's job is followed and cancelled at /api/v1/jobs by who started it and the admins: only to them it is
named, while every editor sees in the status how far it has come. The status is asked again and again while a
run goes on, so it reads no alignment; what there is to do is counted by a route of its own. The entries
are read in the database alone, no net is asked, and neither the words asked nor an entry's go into a log.
"""

from collections.abc import Collection
from datetime import date, datetime
from typing import Annotated, Literal, get_args
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict

from app.api.alignment_answers import IntroductionOut, introductions_told
from app.api.concept_answers import NOT_EDITOR, editors_only
from app.api.concept_decisions import INVALID
from app.api.deps import require_account
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.jobs import Progress
from app.api.limits import admit_beside
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.alignment_lookup import count_due
from app.db.alignment_open import any_open, count_open
from app.db.alignment_proposals import review_counts
from app.db.authority import KINDS, Release, Searched, SearchedKind, Source, active_release
from app.db.authority_search import entries_like
from app.db.candidates import SEARCHED_SIGNS
from app.db.decompose_notes import Asker
from app.domain.alignment import System
from app.domain.text import storable
from app.jobs.queue import JobStatus, OpenJob, account_lane, enqueue, last_jobs, open_job
from app.jobs.state import job_state
from app.pipeline.alignment import ALIGN_KIND, ALIGNMENT_KEY, CHOOSE_KIND, SYSTEMS
from app.pipeline.n2_batches import CHOSEN_IN
from app.pipeline.prompts import n2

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
    # cases a run by the model would take up, as its estimate counts them: open, no entry confirmed, and this
    # model not asked yet; one with a proposal that waits too. Those without a candidate stay among them
    to_ask: int


class RunOut(BaseModel):
    enabled: bool  # the interpretation's switch: off, nothing is started
    closed: Closed | None  # why nobody may start a run now, the code a start is refused with
    job: RunJobOut | None  # none before the first start
    sources: list[SourceOut]  # each there may be, loaded or not


class EntryOut(BaseModel):
    id: str  # what an alignment set by hand names
    kind: str  # of ESCO a competency is aligned to a skill, an occupation to an occupation
    label: str
    description: str | None
    code: str | None
    ambiguous: bool  # a disambiguation page
    version: str  # of the release it is of
    introduction: IntroductionOut | None  # of an item of Wikidata, where its article is loaded


@router.post(
    "/alignments/run",
    summary="Start a run that aligns the concepts, or follow the one waiting or running - the editors alone",
    status_code=202,
    responses={
        200: {
            "model": RunJobOut,
            "description": "The run waiting or running, by rule or model; none is new",
        },
        403: {"model": ErrorBody, "description": "not_editor; with the model no_budget: no tokens left"},
        409: {
            "model": ErrorBody,
            "description": "interpretation_locked: switched off (INTERPRETATION_ENABLED); "
            "authority_not_loaded: no release of Wikidata, the GND or ESCO - with the model, of Wikidata or "
            "ESCO; with the model nothing_to_ask: the rules left no case it was not asked about",
        },
        429: {
            "model": ErrorBody,
            "description": "with the model too_many_jobs, too_many_starts: wait and try again",
        },
    },
)
async def start_run(body: RunIn, request: Request, response: Response, who: Account) -> RunJobOut:
    editors_only(who)
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    settings = request.app.state.settings
    kind, systems = (CHOOSE_KIND, CHOSEN_IN) if body.model else (ALIGN_KIND, SYSTEMS)
    payload: dict[str, str] = {}
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                closed = _closed(settings, await _releases(connection), systems)
                if closed == "interpretation_locked":
                    raise Refusal(409, "interpretation_locked", "The interpretation is switched off here.")
                await _follow(connection)
                if closed == "authority_not_loaded":
                    raise Refusal(409, "authority_not_loaded", "No authority data are loaded here.")
                if body.model:
                    asker = _asker(request)
                    if not any([await any_open(connection, system, asker) for system in systems]):
                        raise Refusal(409, "nothing_to_ask", "There is no case to ask the model about.")
                    await admit_beside(connection, who.account_id, settings, lambda: _follow(connection))
                    payload = {"model": asker.model}  # a worker of another model asks nothing
                job_id = await enqueue(
                    connection, kind, account_lane(who.account_id), payload, unique_key=ALIGNMENT_KEY
                )
                details = {"job": str(job_id), "kind": kind}
                await audit(connection, who, "alignment.start", "alignments", details)
        except OpenJob as open_one:
            response.status_code = 200
            job_id = open_one.job_id
        return await _job(connection, who, job_id)


@router.get(
    "/alignments/run",
    summary="How far the last run has come, and the releases it reads",
    responses=NOT_EDITOR,
)
async def read_run(request: Request, who: Account) -> RunOut:
    editors_only(who)
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        releases = await _releases(connection)
        last = (await last_jobs(connection, [ALIGNMENT_KEY])).get(ALIGNMENT_KEY)
        return RunOut(
            enabled=settings.interpretation_enabled,
            closed=_closed(settings, releases, SYSTEMS),
            job=None if last is None else await _job(connection, who, last.id),
            sources=[_source(source, release) for source, release in releases.items()],
        )


@router.get(
    "/alignments/counts",
    summary="What there is to do in each system concepts are aligned to - the editors alone",
    responses=NOT_EDITOR,
)
async def read_counts(request: Request, who: Account) -> list[CountsOut]:
    """Every alignment is read for it: to be asked once a run has ended, not while it goes on."""
    editors_only(who)
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        waiting = await review_counts(connection)
        counts = []
        for system in SYSTEMS:
            release = await active_release(connection, system)
            due = 0 if release is None else await count_due(connection, system, release.id)
            to_ask = await count_open(connection, system, _asker(request)) if system in CHOSEN_IN else 0
            counts.append(CountsOut(system=system, due=due, to_ask=to_ask, **vars(waiting[system])))
        return counts


@router.get(
    "/authority/{system}",
    summary="The entries of a source that fit the words asked - the editors alone",
    responses=NOT_EDITOR | INVALID,
)
async def find_entries(
    system: Searched,
    request: Request,
    who: Account,
    q: Annotated[
        str,
        Query(
            min_length=1,
            max_length=SEARCHED_SIGNS,
            description="Words of ESCO and the KldB; of Wikidata and the GND a name, its beginning from "
            "three signs on, or an id",
        ),
        AfterValidator(storable),
    ],
    kind: Annotated[
        SearchedKind | None, Query(description="Those of this kind only, one the source has")
    ] = None,
) -> list[EntryOut]:
    """None where the source is not loaded: the run's status says which are. That names Wikipedia's
    introductions too, which are no entries to look up."""
    editors_only(who)
    if kind is not None and kind not in KINDS[system]:
        details = {"field": "kind", "problem": "not_offered"}
        raise Refusal(422, "invalid_field", "The source has no entries of that kind.", details=details)
    async with request.app.state.pool.connection() as connection:
        found = await entries_like(connection, system, q, kind=kind, limit=MOST_ENTRIES)
        items = [entry.id for entry in found] if system == "wikidata" else []
        said = await introductions_told(connection, items)
    return [EntryOut.model_validate(vars(entry) | {"introduction": said.get(entry.id)}) for entry in found]


async def _releases(connection: psycopg.AsyncConnection) -> Releases:
    return {source: await active_release(connection, source) for source in get_args(Source)}


def _asker(request: Request) -> Asker:
    """What the workers ask with, as far as the API knows (app/api/app.py)."""
    return Asker(request.app.state.model, n2.PROMPT_VERSION, request.app.state.output_cap)


async def _follow(connection: psycopg.AsyncConnection) -> None:
    if (waiting := await open_job(connection, ALIGNMENT_KEY)) is not None:
        raise OpenJob(waiting)


def _closed(settings: Settings, releases: Releases, systems: Collection[System]) -> Closed | None:
    """Why no run is started now; the job asks the same once more."""
    if not settings.interpretation_enabled:
        return "interpretation_locked"
    if all(releases[system] is None for system in systems):
        return "authority_not_loaded"
    return None


async def _job(connection: psycopg.AsyncConnection, who: Principal, job_id: UUID) -> RunJobOut:
    """The run's job, maybe another editor's: named to who may follow it alone."""
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    state = await job_state(connection, job_id, None)
    assert state is not None  # noqa: S101 - jobs are not deleted
    follows = (
        "admin" in who.roles or await job_state(connection, job_id, account_lane(who.account_id)) is not None
    )
    return RunJobOut.model_validate(vars(state) | {"job_id": job_id if follows else None})


def _source(source: Source, release: Release | None) -> SourceOut:
    if release is None:
        return SourceOut(source=source, version=None, released_on=None, loaded_at=None)
    return SourceOut.model_validate(vars(release))
