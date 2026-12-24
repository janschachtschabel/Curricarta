"""A document's interpretation (plan M3b F2; app/pipeline/interpretation.py): its start, and how far it has
come.

Its owner starts it - the owner is charged for it - as the extraction (app/api/documents.py): admitted as a
model job, in one transaction with its entry in the audit log, and only while the entry's content is theirs
to read. One chain of steps at a time: a start while any step waits or runs gives that one back (200). Looked
for under the tree's lock, which every start and the document's taking away hold (app/api/deleting.py), so of
two starts the second finds the first's; the admission's lock and the job come after it.

It starts where INTERPRETATION_ENABLED is set (409 ``interpretation_locked``), of a document X5 has checked as
it stands (``not_checked``), frozen or not, and never of an import from MEM-Schule, whose wording is not ours
to hand to a provider (``not_interpretable``). Its status says so before a start does (``closed``). Nor does
it start beside a repair (409 ``job_open``), which writes statements anew, as no repair starts beside it
(app/api/documents.py); a start alone says so, as it passes with the job.

The status is for who reads the document and its entry's content, as is all that was read of it
(app/api/interpretation_rows.py); reading and reviewing go on while the switch is off. A step's job is
followed and cancelled at /api/v1/jobs by the owner and the admins: only to them it is named.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from app.api.deps import require_account
from app.api.document_access import readable_content, readable_document, visible_document
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.jobs import JobOut, job_out
from app.api.limits import admit_model_start
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.decompose_notes import Part
from app.db.documents import Document
from app.db.interpretation_status import last_runs, linked_titles, statement_counts
from app.db.nodes import lock_tree
from app.db.runs import RunOutcome, done_stages, x5_owed
from app.jobs.queue import JobStatus, OpenJob, account_lane, enqueue, last_jobs
from app.jobs.state import job_state
from app.pipeline.extraction import REPAIR_KIND, unique_key
from app.pipeline.interpretation import RUN_KIND, interpretation_key, last_step, open_interpretation

router = APIRouter(prefix="/api/v1", tags=["interpretation"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
Closed = Literal["interpretation_locked", "not_interpretable", "not_checked"]


class StepOut(BaseModel):
    """The step waiting or running, else the one that ended last."""

    kind: str  # in the order of the chain: interpret.run, embed.run, interpret.link, embed.run once more
    status: JobStatus
    error_code: str | None  # why it failed, to every reader
    # to who may follow and cancel it (/api/v1/jobs/{id}, …/cancel): the document's owner, an admin; else null
    job_id: UUID | None
    created_at: datetime


class StatementCountsOut(BaseModel):
    decomposed: int  # as they read now
    due: int  # to be decomposed: what a start asks for
    # what the model failed on as it reads now, whichever run: its answer cut at the cap, or never in form. A
    # start leaves it out, but for another model or a higher cap, which the API does not know
    cut: int
    unformed: int
    too_long: int  # the model's window did not hold them in the last run, which left them out
    stale: int  # with a decomposition or a link of another wording, not rejected
    unreviewed: int  # with a decomposition or a link nobody decided on, its concept not rejected


class TitleCountsOut(BaseModel):
    """The nodes by the links of their titles, as the statements by theirs."""

    stale: int
    unreviewed: int


class PartRunOut(BaseModel):
    """The last run of a part of the interpretation."""

    part: Part
    outcome: RunOutcome | None  # none while it goes on, or where its job was stopped
    started_at: datetime
    finished_at: datetime | None
    # by what became of the statements, of the texts to link: cut, unformed, unanswered, too_long, …; of a
    # run not done only empty, cut and unformed
    counts: dict[str, int]


class InterpretationOut(BaseModel):
    enabled: bool  # the service's switch: off, nothing is started
    closed: Closed | None  # why nobody may start it now, the code a start is refused with
    step: StepOut | None  # none before the first start
    statements: StatementCountsOut
    titles: TitleCountsOut
    runs: list[PartRunOut]  # in the chain's order; a part that never ran is not there


@router.post(
    "/documents/{document_id}/interpretation",
    summary="Start the document's interpretation, or follow the step waiting or running",
    status_code=202,
    responses={
        200: {"model": JobOut, "description": "The step waiting or running: no new one is made"},
        403: {
            "model": ErrorBody,
            "description": "no_budget: no tokens left; not_owner: another's document; "
            "file_hidden: the entry's content is no longer the owner's to read",
        },
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
        409: {
            "model": ErrorBody,
            "description": "interpretation_locked: switched off (INTERPRETATION_ENABLED); not_checked: X5 "
            "has not checked the document as it stands; not_interpretable: an import from MEM-Schule; "
            "job_open: a repair of the document waits or runs (details.job_id)",
        },
        429: {"model": ErrorBody, "description": "too_many_jobs, too_many_starts: wait and try again"},
    },
)
async def start_interpretation(
    document_id: UUID, request: Request, response: Response, who: Account
) -> JobOut:
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    settings, lane = request.app.state.settings, account_lane(who.account_id)
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                document = await visible_document(connection, who, document_id)
                if document.owner_id != who.account_id:
                    raise Refusal(403, "not_owner", "Only the document's owner starts its interpretation.")
                await lock_tree(connection, document.id)
                closed = await _closed(connection, settings, document)
                step = await open_interpretation(connection, document.id)
                if step is not None and closed != "interpretation_locked":
                    raise OpenJob(step.job_id)
                if closed is not None:
                    raise _refusal(closed)
                await _no_repair(connection, document.id)
                await readable_content(connection, who, settings, document)
                await admit_model_start(connection, who.account_id, settings)
                job_id = await enqueue(
                    connection, RUN_KIND, lane, {"document_id": str(document.id)},
                    unique_key=interpretation_key(document.id, RUN_KIND),
                )  # fmt: skip
                details = {"job": str(job_id)}
                await audit(connection, who, "interpretation.start", f"document:{document.id}", details)
        except OpenJob as open_one:
            response.status_code = 200
            job_id = open_one.job_id
        state = await job_state(connection, job_id, lane)
    assert state is not None  # noqa: S101 - every step of the chain runs in its owner's lane
    return job_out(state)


@router.get(
    "/documents/{document_id}/interpretation",
    summary="How far the document's interpretation has come",
    responses={
        403: {
            "model": ErrorBody,
            "description": "file_hidden: the entry's content is no longer yours to read",
        },
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
    },
)
async def read_interpretation(document_id: UUID, request: Request, who: Account) -> InterpretationOut:
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        document = await readable_document(connection, who, settings, document_id)
        step = await last_step(connection, document.id)
        counts = await statement_counts(connection, document.id)
        titles = await linked_titles(connection, document.id)
        runs = await last_runs(connection, document.id)
        closed = await _closed(connection, settings, document)
    follows = "admin" in who.roles or document.owner_id == who.account_id
    return InterpretationOut(
        enabled=settings.interpretation_enabled,
        closed=closed,
        step=None
        if step is None
        else StepOut(
            kind=step.kind,
            status=step.status,
            error_code=step.error_code,
            job_id=step.id if follows else None,
            created_at=step.created_at,
        ),
        statements=StatementCountsOut.model_validate(counts.__dict__),
        titles=TitleCountsOut(stale=len(titles.stale), unreviewed=len(titles.unreviewed)),
        runs=[PartRunOut.model_validate(run.__dict__) for run in runs],
    )


async def _closed(
    connection: psycopg.AsyncConnection, settings: Settings, document: Document
) -> Closed | None:
    """Why the document is not interpreted now, whoever asks; the first step asks the same once more
    (app/pipeline/n1_decompose.py)."""
    if not settings.interpretation_enabled:
        return "interpretation_locked"
    if document.mem_iri is not None:
        return "not_interpretable"
    if "X5" not in await done_stages(connection, document.id) or await x5_owed(connection, document.id):
        return "not_checked"
    return None


async def _no_repair(connection: psycopg.AsyncConnection, document_id: UUID) -> None:
    key = unique_key(document_id)
    job = (await last_jobs(connection, [key])).get(key)
    if job is not None and job.kind == REPAIR_KIND and job.status in ("queued", "running"):
        raise Refusal(
            409,
            "job_open",
            "A repair of the document waits or runs: interpret it once that has ended.",
            details={"job_id": str(job.id)},  # its owner's
        )


def _refusal(closed: Closed) -> Refusal:
    match closed:
        case "interpretation_locked":
            return Refusal(409, "interpretation_locked", "The interpretation is switched off here.")
        case "not_interpretable":
            return Refusal(409, "not_interpretable", "An import from MEM-Schule is not interpreted.")
        case "not_checked":
            return Refusal(409, "not_checked", "X5 has not checked the document as it stands.")
