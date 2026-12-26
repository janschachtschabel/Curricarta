"""The list the editors check, freeze and publish many curricula by (plan M4 A2; app/db/settling.py): how far
each is from its freeze, what it lacks and what is proposed for that. It changes nothing: the page sends each
row on by the routes a single document has (…/work, …/facets, …/check, …/freeze, …/publication). Included
before the documents' routes (app/api/app.py): ``settling`` is no document's id."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.deps import require_account
from app.api.document_access import reader
from app.api.documents import Notation, WorkOut
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.facets import FacetsOut, facets_out
from app.api.source_content import EDITORS
from app.api.source_register import MAX_OFFSET
from app.core.auth import Principal
from app.db.settling import SettlingPage, SettlingRow, settling_page
from app.domain.facets import Fact
from app.domain.settling import KnownWork, Proposal, Unsure
from app.domain.standing import AtOdds, Listed, Missing

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
USUAL, MOST = 50, 200  # rows of an answer


class ProposedWorkOut(BaseModel):
    id: UUID | None  # null: a work to be made of the rest
    title: str
    region: str | None
    short_title: str | None


class UnfinishedWorkOut(BaseModel):
    """The name a work of the draft's own would have but for what its titles say beyond it."""

    title: str
    short_title: str


class OtherDraftOut(BaseModel):
    id: UUID
    title: str | None


class ProposedOut(BaseModel):
    """What is proposed for what the draft lacks; null where nothing is sure."""

    work: ProposedWorkOut | None
    issuer: str | None
    edition: str | None
    unsure: list[Unsure]  # why no work is proposed
    # beside "variant": a name to begin with, which lacks what tells the draft apart. No proposal, never to be
    # sent as it is
    unfinished_work: UnfinishedWorkOut | None
    similar_works: list[ProposedWorkOut]  # that may be the draft's: to be looked at
    # drafts of the whole list that get the same new work, or may be of one: once it is made for one of them,
    # the list proposes it to the others
    same_work: list[OtherDraftOut]


class OtherEditionOut(BaseModel):
    id: UUID
    title: str | None
    edition: str | None
    frozen: bool  # else a draft of the list


class LookedAtOut(BaseModel):
    """The statements a person has decided on, of all: said, and in the way of nothing."""

    looked_at: int
    all: int


class ToSettleOut(BaseModel):
    id: UUID
    source_id: UUID
    title: str | None
    sector: str  # the notation, "school"
    regions: list[str]
    state: Listed
    missing: list[Missing]  # what a freeze would refuse it for
    violations: int
    rights_status: str  # its entry's: sent with the publication as it was shown
    checked_run: UUID | None  # its last check: sent with the freeze, which takes no other
    # why the check started last failed, or "cancelled", where no other has ended well since
    check_failed: str | None
    statements: LookedAtOut
    later_revision: int | None  # a revision frozen after it: what is published of the IRI is that one's to be
    withdrawn_at: datetime | None  # when somebody took its publication back
    named: bool  # it carries its IRI already: its work, issuer and edition stand
    revision: int  # of its edition, no token of a change
    work: WorkOut | None
    issuer: str | None
    edition: str | None
    valid_from: str | None
    issued: str | None
    facets: list[FacetsOut]  # one for each of its curricula, each with the token of its change
    # the facts of its curricula that what is known tells differently: to be looked at before it is chosen
    disagrees: list[Fact]
    # "work_region": it is for countries its work's is none of, which its IRI would name for good. To be
    # looked at too; nothing is refused for it, and a work is proposed as if it had none
    at_odds: list[AtOdds]
    # of a draft the other editions of its work that would count as current beside it, as neither supersedes
    # the other: to be looked at as well, and refused for nothing. Null with ``proposals=false``
    other_editions: list[OtherEditionOut] | None
    # null where nothing is lacking or at odds, it is named, or none is asked for
    proposal: ProposedOut | None


class CountsOut(BaseModel):
    """How many there are of each state."""

    gaps: int
    check_owed: int
    checking: int
    violations: int
    ready: int
    frozen: int


class SettlingOut(BaseModel):
    entries: list[ToSettleOut]
    total: int  # of those that fit
    # of the region and sector asked, whatever the state asked; null with ``document`` or ``proposals=false``
    counts: CountsOut | None
    limit: int
    offset: int
    iri_base: bool  # whether the service has a base for its IRIs: without one it freezes nothing


@router.get(
    "/documents/settling",
    summary="The curricula to check, freeze and publish in a row, the newest first - the editors alone",
    responses={403: {"model": ErrorBody, "description": "not_editor: the editors alone freeze and publish"}},
)
async def read_what_is_to_settle(
    request: Request,
    who: Account,
    region: Annotated[
        Notation | None, Query(description="DE-NW: one the document names, or its work's where it names none")
    ] = None,
    sector: Annotated[Notation | None, Query(description="a notation of cv:EducationSectors")] = None,
    state: Annotated[Listed | None, Query(description="how far it is from its freeze")] = None,
    proposals: Annotated[
        bool, Query(description="false: without what is proposed, for who only follows the states")
    ] = True,
    document: Annotated[
        list[UUID] | None,
        Query(max_length=MOST, description="these alone; one not on the list, or no more, is missing"),
    ] = None,
    limit: Annotated[
        int | None, Query(ge=1, le=MOST, description="50; with ``document`` all that are asked for")
    ] = None,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> SettlingOut:
    if not who.roles & EDITORS:
        raise Refusal(403, "not_editor", "Only the editors freeze and publish.")
    settings = request.app.state.settings
    if limit is None:
        limit = USUAL if document is None else MOST
    async with request.app.state.pool.connection() as connection:
        page = await settling_page(
            connection, reader(who, settings), region=region, sector=sector, state=state, limit=limit,
            offset=offset, proposals=proposals, documents=None if document is None else set(document),
        )  # fmt: skip
    return SettlingOut(
        entries=[_row(row, page) for row in page.rows], total=page.total,
        counts=None if page.counts is None else CountsOut(**page.counts),
        limit=limit, offset=offset, iri_base=settings.iri_base is not None,
    )  # fmt: skip


def _row(row: SettlingRow, page: SettlingPage) -> ToSettleOut:
    told, standing = row.told, row.standing
    work = None
    if standing.work_id is not None:
        work = WorkOut(
            id=standing.work_id, title=str(told.work_title), region=standing.region,
            short_title=standing.short_title, iri=standing.work_iri,
        )  # fmt: skip
    return ToSettleOut(
        id=told.id, source_id=told.source_id, title=told.title, sector=told.sector, regions=told.regions,
        state=row.state, missing=list(row.missing), violations=standing.violations,
        rights_status=told.rights_status, checked_run=standing.checked_run,
        check_failed=row.past.check_failed,
        statements=LookedAtOut(looked_at=row.past.looked_at, all=row.past.statements),
        later_revision=row.past.later_revision, withdrawn_at=row.past.withdrawn_at,
        named=standing.iri is not None, revision=standing.revision,
        work=work, issuer=standing.issuer, edition=standing.edition, valid_from=told.valid_from,
        issued=told.issued, facets=[facets_out(facet) for facet in row.facets],
        disagrees=sorted({fact for facet in row.facets for fact in facet.facets.disagrees}),
        at_odds=list(row.at_odds),
        other_editions=None if row.other_editions is None else [
            OtherEditionOut(**asdict(other)) for other in row.other_editions
        ],
        proposal=None if row.proposal is None else _proposal(row.proposal, page),
    )  # fmt: skip


def _proposal(proposal: Proposal, page: SettlingPage) -> ProposedOut:
    work, unfinished = proposal.work, proposal.unfinished
    return ProposedOut(
        work=None if work is None else ProposedWorkOut(
            id=work.work_id, title=work.title, region=work.region, short_title=work.short_title
        ),
        issuer=proposal.issuer, edition=proposal.edition, unsure=list(proposal.unsure),
        unfinished_work=None if unfinished is None else UnfinishedWorkOut(
            title=unfinished.title, short_title=unfinished.short_title
        ),
        similar_works=[_known(page.works[each]) for each in proposal.similar_works],
        same_work=[OtherDraftOut(id=each, title=page.titles[each]) for each in proposal.same_work],
    )  # fmt: skip


def _known(work: KnownWork) -> ProposedWorkOut:
    return ProposedWorkOut(id=work.id, title=work.title, region=work.region, short_title=work.short_title)
