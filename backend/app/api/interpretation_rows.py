"""What was read of a statement - its decompositions, and the concepts they and it are linked to -, and the
review of it (plan M3b F2; app/db/interpretations.py, interpretation_review.py).

Read, reviewed and linked by who may edit the document - its owner, the editors, the admins - while its
entry's content is theirs to read: a decomposition is that content in other words. It lies beside the
document, so neither its being frozen nor a job of it stands in the way, nor the interpretation's switch. A
change names each row by the revision it was read at, and is all or nothing. Its entry in the audit log
says ids and numbers alone.
"""

from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.concept_answers import (
    DECIDED,
    REFUSED,
    STALE,
    ConceptBrief,
    Responses,
    RevisionOut,
    SeenRow,
    briefs,
    one_revision_each,
    refusal,
)
from app.api.deps import require_account
from app.api.document_access import readable_document
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.core.auth import Principal
from app.db.anchors import CV
from app.db.concept_by_hand import link_by_label
from app.db.concept_links import Holder, HolderKind, Relation
from app.db.concepts import canonical
from app.db.interpretation_review import (
    InterpretationItem,
    InterpretationKind,
    review_interpretation,
    set_link,
)
from app.db.interpretations import DecompositionRow, LinkRow, interpretation_of
from app.domain.interpretation import Check, ConfidenceLevel, confidence_level
from app.vocab.lookup import labels

router = APIRouter(prefix="/api/v1", tags=["interpretation"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
MOST_REVIEWED = 2_000  # rows of one review, as of a document's (app/api/review.py)
READ_RESPONSES: Responses = {
    403: {"model": ErrorBody, "description": "file_hidden: the entry's content is no longer yours to read"},
    404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
}


class LinkOut(BaseModel):
    id: UUID
    revision: int
    relation: Relation
    concept: ConceptBrief  # what the concept chosen was merged into at last, itself where it was not
    mention_text: str | None  # the words that name it
    origin: str
    method: str
    review_status: str
    confidence: ConfidenceLevel | None  # none of a person's choice
    stale: bool  # made of another wording than there is now
    applies: bool  # false once the statement is rejected, of another kind or addressed to no learners


class DecompositionOut(BaseModel):
    """One action the statement asks for, in its own words; the lists' values by their IRIs."""

    id: UUID
    revision: int
    action_text: str
    operator_iri: str | None  # the operator's lemma; none where the list has none for the action
    object_text: str | None
    condition_text: str | None
    quality_criterion: str | None
    development_qualifier: str | None
    autonomy: str | None
    knowledge_type: str | None
    competence_dimension: str | None
    checks: list[Check]  # what the wording does not hold of it
    origin: str
    review_status: str
    confidence: ConfidenceLevel | None
    stale: bool
    applies: bool
    links: list[LinkOut]


class StatementInterpretationOut(BaseModel):
    statement_id: UUID
    decompositions: list[DecompositionOut]  # in their order
    links: list[LinkOut]  # of the statement itself, as of one that names content
    labels: dict[str, str]  # each value of a list named above by its German label


class NodeInterpretationOut(BaseModel):
    node_id: UUID
    links: list[LinkOut]  # what its title names


class InterpretationItemIn(SeenRow):
    kind: InterpretationKind


class InterpretationReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["proposed", "confirmed", "rejected"]  # of cv:ReviewStatuses, by its rev_ name
    items: Annotated[list[InterpretationItemIn], AfterValidator(one_revision_each)] = Field(
        min_length=1, max_length=MOST_REVIEWED
    )


class InterpretationReviewOut(BaseModel):
    revisions: list[RevisionOut]  # each row named, once


class HolderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: HolderKind
    id: UUID


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    holder: HolderIn
    concept_id: UUID
    replaces: SeenRow | None = None  # the link it goes in place of, which is rejected


class ConceptByHandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    holder: HolderIn
    label: str  # refused by its field where it is none, or too long (app/db/concept_by_hand.py)
    replaces: SeenRow | None = None  # the link it goes in place of, which is rejected


class LinkedOut(BaseModel):
    id: UUID  # the link's: a new one, or the one there was to the concept


@router.get(
    "/documents/{document_id}/interpretation/statements/{statement_id}",
    summary="What was read of a statement: its actions and the concepts it is linked to",
    responses=READ_RESPONSES
    | {
        404: {
            "model": ErrorBody,
            "description": "no_document: none the caller may read; no_statement: none of the document",
        }
    },
)
async def read_statement(
    document_id: UUID, statement_id: UUID, request: Request, who: Account
) -> StatementInterpretationOut:
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        await readable_document(connection, who, request.app.state.settings, document_id)
        cursor = await connection.execute(
            "SELECT FROM statement WHERE id = %s AND document_id = %s", (statement_id, document_id)
        )
        if await cursor.fetchone() is None:
            raise Refusal(404, "no_statement", "The document has no such statement.")
        read = await interpretation_of(connection, document_id, statement_ids=[statement_id])
        links = [*read.links, *(link for row in read.decompositions for link in row.links)]
        named = await _named(connection, links)
        values = {
            iri
            for row in read.decompositions
            for iri in (row.operator_iri, row.autonomy, row.knowledge_type, row.competence_dimension)
            if iri is not None
        }
        return StatementInterpretationOut(
            statement_id=statement_id,
            decompositions=[_decomposition(row, named) for row in read.decompositions],
            links=[_link(link, named) for link in read.links],
            labels=await labels(connection, values),
        )


@router.get(
    "/documents/{document_id}/interpretation/nodes/{node_id}",
    summary="The concepts a node's title is linked to",
    responses=READ_RESPONSES
    | {
        404: {
            "model": ErrorBody,
            "description": "no_document: none the caller may read; no_node: none of the document",
        }
    },
)
async def read_node(
    document_id: UUID, node_id: UUID, request: Request, who: Account
) -> NodeInterpretationOut:
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        await readable_document(connection, who, request.app.state.settings, document_id)
        cursor = await connection.execute(
            "SELECT FROM node WHERE id = %s AND document_id = %s", (node_id, document_id)
        )
        if await cursor.fetchone() is None:
            raise Refusal(404, "no_node", "The document has no such node.")
        read = await interpretation_of(connection, document_id, statement_ids=[], node_id=node_id)
        named = await _named(connection, list(read.links))
        return NodeInterpretationOut(node_id=node_id, links=[_link(link, named) for link in read.links])


@router.post(
    "/documents/{document_id}/interpretation/review",
    summary="Set the review status of decompositions and links at once",
    responses=READ_RESPONSES | {409: {"model": ErrorBody, "description": STALE}},
)
async def review_rows(
    document_id: UUID, body: InterpretationReviewIn, request: Request, who: Account
) -> InterpretationReviewOut:
    items = [InterpretationItem(item.kind, item.id, item.revision) for item in body.items]
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await readable_document(connection, who, request.app.state.settings, document_id)
                revisions = await review_interpretation(
                    connection, document_id, items, f"{CV}rev_{body.status}"
                )
                details = {"status": body.status, "items": len(revisions)}
                await audit(connection, who, "interpretation.review", f"document:{document_id}", details)
        except REFUSED as error:
            raise await refusal(connection, who, error, {item.id: item.kind for item in items}) from error
    asked = dict.fromkeys(item.id for item in items)
    return InterpretationReviewOut(revisions=[RevisionOut(id=row, revision=revisions[row]) for row in asked])


@router.put(
    "/documents/{document_id}/interpretation/links",
    summary="Link a node, a statement or a decomposition to a concept, in place of another link where named",
    responses=READ_RESPONSES
    | {
        404: {
            "model": ErrorBody,
            "description": "no_document: none the caller may read; no_concept: none, or another document's "
            "proposal; no_link: the link to replace is not there",
        },
        409: {
            "model": ErrorBody,
            "description": f"{STALE}, {DECIDED}, holder_unfit: gone, rejected or outdated, link_unfit "
            "(details.reason: class, addressee)",
        },
    },
)
async def put_link(document_id: UUID, body: LinkIn, request: Request, who: Account) -> LinkedOut:
    replaces = None if body.replaces is None else (body.replaces.id, body.replaces.revision)
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await readable_document(connection, who, request.app.state.settings, document_id)
                holder = Holder(body.holder.kind, body.holder.id)
                link, changed = await set_link(
                    connection, document_id, holder, body.concept_id, replaces=replaces
                )
                if changed:
                    details = {"link": str(link), "concept": str(body.concept_id)}
                    if replaces is not None:
                        details["replaces"] = str(replaces[0])
                    await audit(connection, who, "interpretation.link", f"document:{document_id}", details)
        except REFUSED as error:
            raise await refusal(connection, who, error) from error
    return LinkedOut(id=link)


@router.post(
    "/documents/{document_id}/interpretation/concepts",
    summary="Link a passage to the content a label names, proposed in the document where there is none",
    responses=READ_RESPONSES
    | {
        404: {
            "model": ErrorBody,
            "description": "no_document: none the caller may read; no_link: the link to replace is not there",
        },
        409: {
            "model": ErrorBody,
            "description": f"label_taken (details.concepts: those it may mean), {DECIDED}, {STALE}, "
            "holder_unfit: gone, rejected or outdated, link_unfit (details.reason: class)",
        },
        422: {"model": ErrorBody, "description": "invalid_field (details: field, problem)"},
    },
)
async def propose_concept(
    document_id: UUID, body: ConceptByHandIn, request: Request, who: Account
) -> LinkedOut:
    replaces = None if body.replaces is None else (body.replaces.id, body.replaces.revision)
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await readable_document(connection, who, request.app.state.settings, document_id)
                holder = Holder(body.holder.kind, body.holder.id)
                link, changed = await link_by_label(
                    connection, document_id, holder, body.label, replaces=replaces
                )
                if changed:
                    cursor = await connection.execute(
                        "SELECT concept_id::text FROM concept_link WHERE id = %s", (link,)
                    )
                    ((concept,),) = await cursor.fetchall()
                    details = {"link": str(link), "concept": concept}
                    if replaces is not None:
                        details["replaces"] = str(replaces[0])
                    subject = f"document:{document_id}"
                    await audit(connection, who, "interpretation.concept", subject, details)
        except REFUSED as error:
            raise await refusal(connection, who, error) from error
    return LinkedOut(id=link)


async def _named(connection: psycopg.AsyncConnection, links: list[LinkRow]) -> dict[UUID, ConceptBrief]:
    """What each link's concept was merged into at last, by the concept the link names."""
    ends = await canonical(connection, {link.concept_id for link in links})
    told = await briefs(connection, set(ends.values()))
    return {concept: told[end] for concept, end in ends.items()}


def _decomposition(row: DecompositionRow, named: dict[UUID, ConceptBrief]) -> DecompositionOut:
    told = row.__dict__ | {
        "checks": list(row.checks),
        "confidence": confidence_level(row.confidence),
        "links": [_link(link, named) for link in row.links],
    }
    return DecompositionOut.model_validate(told)


def _link(row: LinkRow, named: dict[UUID, ConceptBrief]) -> LinkOut:
    told = row.__dict__ | {
        "concept": named[row.concept_id],
        "confidence": confidence_level(row.confidence),
    }
    return LinkOut.model_validate(told)
