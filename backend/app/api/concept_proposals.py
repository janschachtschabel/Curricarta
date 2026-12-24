"""The open proposals of all documents by what they propose, as the editors decide on them (plan M3b F2;
app/db/concept_proposals.py): each group is one concept to confirm, to merge or to turn down
(app/api/concept_decisions.py). For the editors (Redaktion, Admin) alone, who read every document; the role is
asked before anything is read."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.concept_answers import NOT_EDITOR, ConceptBrief, briefs, editors_only
from app.api.deps import require_account
from app.api.errors import AUTH_RESPONSES
from app.core.auth import Principal
from app.db.anchors import CV
from app.db.concept_proposals import ProposalGroup, ProposalRow, proposal_groups
from app.db.concepts import ConceptClass
from app.domain.interpretation import ConfidenceLevel, confidence_level
from app.vocab.lookup import labels, notations_of

router = APIRouter(prefix="/api/v1", tags=["concepts"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
MOST_GROUPS = 50


class PassageOut(BaseModel):
    """Where a proposal is named: a statement, with the action and the object a decomposition of it names it
    by, or a node, by its title."""

    statement_id: UUID | None
    node_id: UUID | None
    action_text: str | None
    object_text: str | None


class ProposalOut(BaseModel):
    id: UUID
    revision: int
    document_id: UUID
    label: str
    language: str
    qualifier: str
    granularity: str | None
    origin: str
    confidence: ConfidenceLevel | None
    links: int  # all that name it
    passages: list[PassageOut]  # the first few of them


class ProposalGroupOut(BaseModel):
    concept_class: ConceptClass
    label: str  # the oldest proposal's
    operator_iri: str | None  # a competency's, with its content
    content: ConceptBrief | None
    confirmed: ConceptBrief | None  # the concept that is confirmed as this one already: to merge into
    proposals: list[ProposalOut]  # the oldest first, as many as one decision takes
    count: int  # of all there are


class ProposalPageOut(BaseModel):
    groups: list[ProposalGroupOut]  # the longest open first
    next: str | None  # ``after`` of the following page; none where this is the last
    documents: dict[UUID, str | None]  # the title of each document named above
    granularities: list[str]  # what a content's granularity may be
    labels: dict[str, str]  # each value of a list above by its German label


@router.get(
    "/concepts/review",
    summary="The open proposals of all documents by what they propose - the editors alone",
    responses=NOT_EDITOR,
)
async def list_proposals(
    request: Request,
    who: Account,
    concept_class: Annotated[ConceptClass | None, Query(description="Those of this class only")] = None,
    after: Annotated[UUID | None, Query(description="``next`` of the page before")] = None,
    limit: Annotated[int, Query(ge=1, le=MOST_GROUPS)] = 20,
) -> ProposalPageOut:
    editors_only(who)
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        found = await proposal_groups(
            connection,
            concept_class=concept_class,
            after=None if after is None else str(after),
            limit=limit + 1,  # one more tells whether there is a further page
        )
        groups = found[:limit]
        rows = [row for group in groups for row in group.proposals]
        named = await briefs(
            connection,
            {each for group in groups for each in (group.confirmed, _content(group)) if each is not None},
        )
        cursor = await connection.execute(
            "SELECT id, title FROM document WHERE id = ANY(%s)", ([row.document_id for row in rows],)
        )
        documents = dict(await cursor.fetchall())
        granularities = sorted((await notations_of(connection, CV + "ContentGranularities")).values())
        values = {iri for row in rows for iri in (row.granularity, row.operator_iri) if iri is not None}
        return ProposalPageOut(
            groups=[_group(group, named) for group in groups],
            next=groups[-1].key if len(found) > limit else None,
            documents=documents,
            granularities=granularities,
            labels=await labels(connection, values | set(granularities)),
        )


def _content(group: ProposalGroup) -> UUID | None:
    return group.proposals[0].content_concept_id  # one for the group


def _group(group: ProposalGroup, named: dict[UUID, ConceptBrief]) -> ProposalGroupOut:
    content = _content(group)
    return ProposalGroupOut(
        concept_class=group.concept_class,
        label=group.label,
        operator_iri=group.proposals[0].operator_iri,
        content=None if content is None else named[content],
        confirmed=None if group.confirmed is None else named[group.confirmed],
        proposals=[_proposal(row) for row in group.proposals],
        count=group.count,
    )


def _proposal(row: ProposalRow) -> ProposalOut:
    passages = [PassageOut.model_validate(passage.__dict__) for passage in row.passages]
    told = row.__dict__ | {"confidence": confidence_level(row.confidence), "passages": passages}
    return ProposalOut.model_validate(told)
