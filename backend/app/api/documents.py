"""Documents and their extraction (plan M1 7.5, 7a): made of an entry's finished conversion, with
their extraction started at once; started again where it ended; read with their runs.

One extraction of a document waits or runs at a time (job.unique_key): a start while one does gives
that one back (200), as a conversion asked again does; the database holds to it beside a start
in another request. So does an account's document asked of an entry's conversion one of its
documents of that entry is being extracted from: the form sent twice, a request sent again, is
led to that document (200, ``made`` false); once that extraction has ended another document of it
may be made (another sector, other Länder). A deliberate start of another of its documents is no
second sending, and goes. Both are looked for once the admission's lock is held, and also where it
refuses: what started beside the request is followed whatever the admission says. Only the
document's owner starts its extraction - the owner is charged for it (plan M1 5.6) and follows its
job in their own lane - and only while the entry's content is still theirs to read (403
``file_hidden``); following the one waiting or running reads none. Another who sees the document
is told 403 - an editor ``not_owner``, who reads a published one ``not_yours_to_edit`` -, one who does not
the 404 of no document. A start is admitted as a model job (budget, jobs in flight, starts a minute) in
the transaction that makes it, so a refusal takes the document back too. Its runs and work packages are its
working state: who edits it reads them (app/api/document_access.py), and they alone are told in the answer how
its extraction stands, once it is published; its job is followed and cancelled at
/api/v1/jobs (app/api/jobs.py).

A repair (plan M1 8b, app/pipeline/x6_repair.py) is started alike, by the owner, admitted alike, and
shares the extraction's key: a start of either while one of them waits or runs gives that one back.
It goes once X5 has checked the document (409 ``not_checked``) and a work package's findings ask for
one (409 ``nothing_to_repair``, app/pipeline/x6_units.py), and not beside a step of the document's
interpretation (409 ``job_open``), whose answers for the statements it replaces would be paid for and dropped;
nor does an interpretation start beside a repair (app/api/interpretation.py). The document names its
latest job of either kind.

A document imported from MEM-Schule (app/api/mem.py) holds its plan's tree: it is neither extracted nor
repaired (409 ``not_extractable``), as a draft copy is not.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import require_account
from app.api.document_access import (
    CONTENT_EDITED,
    EDITED,
    NOT_YOURS_TO_EDIT,
    editable_content,
    editable_document,
    readable_content,
    reader,
    visible_document,
)
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.jobs import JobOut, job_out
from app.api.limits import admit_beside
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.core.logging import current_request_id
from app.db.access import DOCUMENT_READABLE, Level
from app.db.accounts import record_audit
from app.db.documents import (
    Document,
    DocumentError,
    create_document,
    documents_made_of,
    documents_of,
)
from app.db.editing import frozen
from app.db.nodes import lock_tree
from app.db.runs import RunState, done_stages, runs_of
from app.db.source_queries import Reader
from app.jobs.queue import JobStatus, OpenJob, account_lane, enqueue, last_jobs, open_job, open_jobs
from app.jobs.state import job_state
from app.pipeline.extraction import KIND, REPAIR_KIND, unique_key
from app.pipeline.interpretation import open_interpretation
from app.pipeline.units import UnitState, document_units
from app.pipeline.x6_units import repairable_units
from app.vocab.lookup import notations_by_iri

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
# a notation of the vocabulary ("school", "DE-NW"): its signs alone, as it is looked up as it came
Notation = Annotated[str, StringConstraints(max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
MOST_LISTED = 100

START_REFUSALS: dict[int | str, dict[str, object]] = {
    403: {"model": ErrorBody, "description": "no_budget: no tokens left"},
    429: {"model": ErrorBody, "description": "too_many_jobs, too_many_starts: wait and try again"},
}
# a frozen document, a draft copy or an import from MEM-Schule is extracted no more (_extractable)
NOT_EXTRACTED_AGAIN = (
    "frozen: the document is frozen, its draft copy takes changes; "
    "not_extractable: a draft copy holds what the extraction read, an import its plan's tree"
)


class DocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    conversion_id: UUID
    sector: Notation  # a notation of cv:EducationSectors, "school"
    regions: list[Notation] = Field(default_factory=list, max_length=17)  # "DE-NW"; "DE" for all


class ExtractionRef(BaseModel):
    # the job, for those who may follow it (GET /api/v1/jobs/{id}): the document's owner, in whose lane
    # every job of the document runs, an admin; else null
    job_id: UUID | None
    # extract.run, extract.repair (X6, then X5 again), extract.check (X5 again) or extract.mem_import
    kind: str
    status: JobStatus
    # why it failed, to every reader: a code says nothing kept from them (the page words it)
    error_code: str | None


class WorkOut(BaseModel):
    id: UUID
    title: str
    region: str | None  # ISO 3166: DE, DE-NW
    short_title: str | None  # a slug
    iri: str | None  # given when a document of it was first frozen


class SupersededOut(BaseModel):
    """The edition a document supersedes: frozen, so it has its IRI."""

    id: UUID
    iri: str
    edition: str | None


class MemOrigin(BaseModel):
    """The MEM-Schule plan an import was made of (plan M2, E1/E14): its attribution and the data's licence
    as recorded at the import - none where no licence was checked yet."""

    plan_iri: str
    attribution: str | None
    licence: str | None


class DocumentOut(BaseModel):
    id: UUID
    wording: Level  # how much of its wording the caller is told, wherever they read of it
    # false to an owner whose entry was closed, though they may still change its metadata and read its runs
    may_edit: bool  # the caller may change the document and its content, and is told its working state
    source_id: UUID
    conversion_id: UUID
    own: bool  # the caller's: who may start its extraction
    title: str | None
    document_type_iri: str | None
    sector: str  # the notation, "school"
    regions: list[str]
    issuer: str | None
    edition: str | None
    work: WorkOut | None  # the work it is a version of, the editors set it (PATCH …/work)
    iri: str | None  # given when it was first frozen; a draft copy carries its revision's
    revision: int  # of its edition: a draft copy is the next one
    frozen_at: datetime | None
    published_at: datetime | None  # since when every account reads it (PUT …/publication); none: they do not
    may_withdraw: bool  # it is published, and the caller's to take back (DELETE …/publication)
    copy_of: UUID | None  # the frozen revision a draft copy copies, where the caller reads that too
    # the edition of its work it supersedes (PATCH, plan M3a B2), where the caller reads that too
    supersedes: SupersededOut | None
    # where its file was fetched: null too where it is another account's own entry
    origin_url: str | None
    created_at: datetime
    # the latest extraction job, whatever became of it; of a published document to who edits it alone
    extraction: ExtractionRef | None
    mem: MemOrigin | None  # an import's plan; none for an extracted document


class StartedOut(BaseModel):
    document: DocumentOut
    job: JobOut
    # false where the account's document of the entry being extracted came back instead (200)
    made: bool


class RunOut(BaseModel):
    stage: str
    attempt: int | None
    state: RunState
    started_at: datetime
    finished_at: datetime | None
    failure: str | None


class UnitOut(BaseModel):
    key: str  # "E0", "E1" … in the document's order (X2's)
    path: list[str]  # the titles from the top down to its section
    pages: list[int]  # its first and last page
    state: UnitState
    statements: int | None  # what X4 wrote of it, once done


@router.post(
    "/documents",
    summary="Make a document of an entry's finished conversion and start its extraction",
    status_code=202,
    responses={
        200: {
            "model": StartedOut,
            "description": "The caller's document of it being extracted: none is made",
        },
        **START_REFUSALS,
        404: {"model": ErrorBody, "description": "no_conversion: no finished conversion the caller may read"},
        422: {"model": ErrorBody, "description": "unknown_sector, unknown_region"},
    },
)
async def make_document(
    body: DocumentRequest, request: Request, response: Response, who: Account
) -> StartedOut:
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    owner, settings = who.account_id, request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                try:
                    document = await create_document(
                        connection,
                        reader(who, settings),
                        source_id=body.source_id,
                        conversion_id=body.conversion_id,
                        sector=body.sector,
                        regions=body.regions,
                    )
                except DocumentError as refused:
                    raise _refusal(refused) from None
                await admit_beside(
                    connection,
                    owner,
                    settings,
                    lambda: _being_extracted(
                        connection, reader(who, settings), body.source_id, body.conversion_id
                    ),
                )
                job_id = await _enqueue(connection, owner, document.id, KIND)
                await record_audit(
                    connection,
                    owner,
                    who.name,
                    "document.create",
                    f"document:{document.id}",
                    {
                        "source": str(body.source_id),
                        "conversion": str(body.conversion_id),
                        "job": str(job_id),
                    },
                    current_request_id(),
                )
        except _BeingExtracted as found:  # rolled back, the document asked and its admission with it
            response.status_code = 200
            document, job_id = found.document, found.job_id
        [out] = await documents_out(connection, [document], who)
        made = response.status_code != 200
        return StartedOut(document=out, job=await _job(connection, job_id, who), made=made)


@router.post(
    "/documents/{document_id}/extraction",
    summary="Start the document's extraction again, or follow the one waiting or running",
    status_code=202,
    responses={
        200: {"model": JobOut, "description": "The extraction waiting or running: no new one is made"},
        **START_REFUSALS,
        403: {
            "model": ErrorBody,
            "description": f"no_budget: no tokens left; not_owner: another's document; {NOT_YOURS_TO_EDIT}; "
            "file_hidden: the entry's content is no longer the owner's to read",
        },
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
        409: {"model": ErrorBody, "description": NOT_EXTRACTED_AGAIN},
    },
)
async def start_extraction(document_id: UUID, request: Request, response: Response, who: Account) -> JobOut:
    """A new extraction job goes on where the last one stopped (plan M1 6.6: the stages done on the
    document are passed over)."""
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                settings = request.app.state.settings
                document = await editable_document(connection, who, settings, document_id)
                if document.owner_id != who.account_id:
                    raise Refusal(403, "not_owner", "Only the document's owner starts its extraction.")
                key = unique_key(document.id)
                await lock_tree(connection, document.id)  # an edit's look and write see no job begun between
                await _open(connection, key)  # following the one waiting or running reads no content
                await _extractable(connection, document)
                await readable_content(connection, who, settings, document)
                await admit_beside(connection, who.account_id, settings, lambda: _open(connection, key))
                job_id = await _enqueue(connection, who.account_id, document.id, KIND)
                await record_audit(
                    connection,
                    who.account_id,
                    who.name,
                    "extraction.start",
                    f"document:{document.id}",
                    {"job": str(job_id)},
                    current_request_id(),
                )
        except OpenJob as open_one:  # rolled back, the admission with it
            response.status_code = 200
            job_id = open_one.job_id
        return await _job(connection, job_id, who)


@router.post(
    "/documents/{document_id}/repair",
    summary="Ask the work packages the findings name again, then check the document anew",
    status_code=202,
    responses={
        200: {"model": JobOut, "description": "The extraction or repair waiting or running: none is made"},
        **START_REFUSALS,
        403: {
            "model": ErrorBody,
            "description": f"no_budget: no tokens left; not_owner: another's document; {NOT_YOURS_TO_EDIT}; "
            "file_hidden: the entry's content is no longer the owner's to read",
        },
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
        409: {
            "model": ErrorBody,
            "description": "not_checked: X5 has not checked the document yet; "
            "nothing_to_repair: no work package's findings ask for a repair; "
            "job_open: the document is being interpreted (details.job_id); " + NOT_EXTRACTED_AGAIN,
        },
    },
)
async def start_repair(document_id: UUID, request: Request, response: Response, who: Account) -> JobOut:
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                settings = request.app.state.settings
                document = await editable_document(connection, who, settings, document_id)
                if document.owner_id != who.account_id:
                    raise Refusal(403, "not_owner", "Only the document's owner starts its repair.")
                key = unique_key(document.id)
                await lock_tree(connection, document.id)  # as the extraction's start
                await _open(connection, key)
                await _extractable(connection, document)
                await readable_content(connection, who, settings, document)
                if "X5" not in await done_stages(connection, document.id):
                    raise Refusal(409, "not_checked", "The document's extraction has not come to its check.")
                if not await repairable_units(connection, document.id, request.app.state.output_cap):
                    raise Refusal(409, "nothing_to_repair", "No work package's findings ask for a repair.")
                if (step := await open_interpretation(connection, document.id)) is not None:
                    raise Refusal(
                        409,
                        "job_open",
                        "The document is being interpreted: repair it once that has ended.",
                        details={"job_id": str(step.job_id)},  # its owner's
                    )
                await admit_beside(connection, who.account_id, settings, lambda: _open(connection, key))
                job_id = await _enqueue(connection, who.account_id, document.id, REPAIR_KIND)
                await record_audit(
                    connection,
                    who.account_id,
                    who.name,
                    "repair.start",
                    f"document:{document.id}",
                    {"job": str(job_id)},
                    current_request_id(),
                )
        except OpenJob as open_one:  # rolled back, the admission with it
            response.status_code = 200
            job_id = open_one.job_id
        return await _job(connection, job_id, who)


@router.get(
    "/documents",
    summary="The documents of an entry or of a work the caller may read, the newest first",
    description="Asked without a filter, for the newest 100, it is deprecated: GET /api/v1/documents/page"
    " gives all of them, page by page. By `source_id` or `work_id` it stays, and is whole.",
    deprecated=True,
)
async def list_documents(
    request: Request,
    who: Account,
    source_id: Annotated[
        UUID | None, Query(description="Those of this register entry only, all of them")
    ] = None,
    work_id: Annotated[UUID | None, Query(description="Those of this work only, all of them")] = None,
) -> list[DocumentOut]:
    # an entry's documents and a work's editions are few: listed whole, so that none is missing unsaid - an
    # edition to supersede, a revision
    limit = MOST_LISTED if source_id is None and work_id is None else None
    async with request.app.state.pool.connection() as connection:
        found = await documents_of(
            connection,
            reader(who, request.app.state.settings),
            source_id=source_id,
            work_id=work_id,
            limit=limit,
        )
        return await documents_out(connection, found, who)


@router.get(
    "/documents/{document_id}",
    summary="A document",
    responses={404: {"model": ErrorBody, "description": "no_document: none the caller may read"}},
)
async def read_document(document_id: UUID, request: Request, who: Account) -> DocumentOut:
    async with request.app.state.pool.connection() as connection:
        return await document_out(
            connection, await visible_document(connection, who, request.app.state.settings, document_id), who
        )


@router.get(
    "/documents/{document_id}/runs",
    summary="The runs of the document's extraction stages, in the order they began",
    responses={**EDITED, 404: {"model": ErrorBody, "description": "no_document: none the caller may read"}},
)
async def read_runs(document_id: UUID, request: Request, who: Account) -> list[RunOut]:
    async with request.app.state.pool.connection() as connection:
        await editable_document(connection, who, request.app.state.settings, document_id)
        return [RunOut.model_validate(run.__dict__) for run in await runs_of(connection, document_id)]


@router.get(
    "/documents/{document_id}/units",
    summary="The document's units, each with how far the extraction has come with it",
    responses={
        **CONTENT_EDITED,
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
    },
)
async def read_units(document_id: UUID, request: Request, who: Account) -> list[UnitOut]:
    async with request.app.state.pool.connection() as connection:
        # a unit's path is the titles above it: the entry's content
        await editable_content(connection, who, request.app.state.settings, document_id)
        units = await document_units(connection, document_id)
    return [
        UnitOut(
            key=unit.key,
            path=list(unit.path),
            pages=list(unit.pages),
            state=unit.state,
            statements=unit.statements,
        )
        for unit in units
    ]


def _refusal(refused: DocumentError) -> Refusal:
    if refused.code == "unknown_sector":
        return Refusal(422, "unknown_sector", "No such education sector.")
    if refused.code == "unknown_region":
        return Refusal(422, "unknown_region", "No such region.")
    return Refusal(404, "no_conversion", "No finished conversion of this entry the account may read.")


class _BeingExtracted(Exception):
    """The caller's document of the conversion asked whose extraction waits or runs."""

    def __init__(self, document: Document, job_id: UUID) -> None:
        super().__init__(f"document {document.id} is being extracted")
        self.document = document
        self.job_id = job_id


async def _extractable(connection: psycopg.AsyncConnection, document: Document) -> None:
    """Neither a frozen document - read under the tree's lock, which a freeze takes - nor a draft copy,
    which holds what the extraction read of the frozen one, nor an import, which holds its MEM plan's
    tree (app/api/mem.py), is extracted or repaired (plan M1 9.6, M2 E1)."""
    if await frozen(connection, document.id):
        raise Refusal(409, "frozen", "The document is frozen: its draft copy takes changes.")
    if document.copy_of is not None:
        raise Refusal(
            409, "not_extractable", "A draft copy holds what the extraction read: edit and check it."
        )
    if document.mem_iri is not None:
        raise Refusal(
            409, "not_extractable", "An imported document holds its plan's tree: edit and check it."
        )


async def _open(connection: psycopg.AsyncConnection, key: str) -> None:
    if (open_id := await open_job(connection, key)) is not None:
        raise OpenJob(open_id)


async def _being_extracted(
    connection: psycopg.AsyncConnection, maker: Reader, source_id: UUID, conversion_id: UUID
) -> None:
    # an import from MEM-Schule is no extraction, whatever its job (app/api/mem.py)
    made = [
        document
        for document in await documents_made_of(connection, maker, source_id, conversion_id)
        if document.mem_iri is None
    ]
    found = await open_jobs(connection, [unique_key(document.id) for document in made])
    for document in made:
        if (job_id := found.get(unique_key(document.id))) is not None:
            raise _BeingExtracted(document, job_id)


async def _enqueue(connection: psycopg.AsyncConnection, owner: UUID, document_id: UUID, kind: str) -> UUID:
    return await enqueue(
        connection,
        kind,
        account_lane(owner),
        {"document_id": str(document_id)},
        unique_key=unique_key(document_id),
    )


async def _job(connection: psycopg.AsyncConnection, job_id: UUID, who: Principal) -> JobOut:
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    lane = None if "admin" in who.roles else account_lane(who.account_id)
    state = await job_state(connection, job_id, lane)
    # the owner's own job, just made or found: every job of a document runs in its owner's lane
    assert state is not None  # noqa: S101
    return job_out(state)


async def document_out(
    connection: psycopg.AsyncConnection, document: Document, who: Principal
) -> DocumentOut:
    """The document as the API gives it (app/api/document_meta.py, as here)."""
    [out] = await documents_out(connection, [document], who)
    return out


async def documents_out(
    connection: psycopg.AsyncConnection, documents: list[Document], who: Principal
) -> list[DocumentOut]:
    """The documents, read for the caller, as the API gives them, in four queries however many they are."""
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    sectors = await notations_by_iri(connection, {document.sector_iri for document in documents})
    # a job is working state: of a published document nobody else is told of it
    watched = [document for document in documents if document.may_edit or not document.published]
    found = await last_jobs(connection, [unique_key(document.id) for document in watched])
    cursor = await connection.execute(
        "SELECT id, title, region, short_title, iri FROM work WHERE id = ANY(%s)",
        ([document.work_id for document in documents if document.work_id is not None],),
    )
    works = {row[0]: WorkOut(id=row[0], title=row[1], region=row[2], short_title=row[3], iri=row[4])
             for row in await cursor.fetchall()}  # fmt: skip
    # what they supersede or copy, where the caller reads it: frozen, so named by its IRI
    named = {row for each in documents for row in (each.supersedes_id, each.copy_of) if row is not None}
    cursor = await connection.execute(
        f"SELECT d.id, d.iri, d.edition FROM document d WHERE d.id = ANY(%(named)s) AND {DOCUMENT_READABLE}",  # noqa: S608 - fixed parts
        Reader(who.account_id, bool(who.roles & EDITORS)).binds() | {"named": list(named)},
    )
    others = {row[0]: (row[1], row[2]) for row in await cursor.fetchall()}

    def superseded(document: Document) -> SupersededOut | None:
        if document.supersedes_id is None or (other := others.get(document.supersedes_id)) is None:
            return None
        iri, edition = other
        return None if iri is None else SupersededOut(id=document.supersedes_id, iri=iri, edition=edition)

    def extraction(document: Document) -> ExtractionRef | None:
        if (latest := found.get(unique_key(document.id))) is None:
            return None
        follows = "admin" in who.roles or document.owner_id == who.account_id
        return ExtractionRef(
            job_id=latest.id if follows else None,
            kind=latest.kind,
            status=latest.status,
            error_code=latest.error_code,
        )

    return [
        DocumentOut(
            id=document.id,
            wording=document.wording,
            may_edit=document.may_edit,
            source_id=document.source_id,
            conversion_id=document.conversion_id,
            own=document.owner_id == who.account_id,
            title=document.title,
            document_type_iri=document.document_type_iri,
            sector=sectors.get(document.sector_iri, document.sector_iri),
            regions=list(document.regions),
            issuer=document.issuer,
            edition=document.edition,
            work=None if document.work_id is None else works.get(document.work_id),
            iri=document.iri,
            revision=document.revision,
            frozen_at=document.frozen_at,
            published_at=document.published_at,
            may_withdraw=document.may_withdraw,
            copy_of=document.copy_of if document.copy_of in others else None,
            supersedes=superseded(document),
            origin_url=document.origin_url,
            mem=None
            if document.mem_iri is None
            else MemOrigin(
                plan_iri=document.mem_iri, attribution=document.mem_attribution, licence=document.mem_licence
            ),
            created_at=document.created_at,
            extraction=extraction(document),
        )
        for document in documents
    ]
