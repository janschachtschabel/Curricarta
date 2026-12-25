"""The editors' decisions on alignments (plan M3c D2; app/db/alignment_review.py, alignment_cases.py): what
waits for them page by page, a proposal confirmed, rejected or that taken back, an entry set by hand, and a
case closed that no entry fits.

An occupation with its IRI (app/db/alignment_source.py) is read and decided on under the same paths, by its
own id.

By the editors (Redaktion, Admin) alone: the role is asked before anything is read. A row is named with the
revision it was seen at, and whoever aligns a concept names the concept's, too. A decision is all or nothing,
with its entry in the audit log, which says ids and codes, never a label. What is refused has a code
(app/api/alignment_answers.py). Reading and deciding go on while the interpretation's switch is off.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.alignment_answers import (
    EXACT_MATCH,
    NOT_CONFIRMED,
    REFUSED,
    AlignmentOut,
    IntroductionOut,
    alignment_of,
    alignment_out,
    alignment_refusal,
    introductions_to,
)
from app.api.concept_answers import (
    NO_CONCEPT,
    NOT_EDITOR,
    STALE,
    Responses,
    RevisionOut,
    SeenRow,
    editors_only,
    no_concept,
)
from app.api.concept_decisions import INVALID
from app.api.deps import require_account
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody
from app.core.auth import Principal
from app.db.alignment_cases import close_case
from app.db.alignment_proposals import ReviewItem, alignments_to_review, concept_to_review, read_key
from app.db.alignment_review import Verdict, offered_relations, review_alignment, set_alignment
from app.db.alignment_source import SourceClass
from app.db.alignments import alignments_of
from app.db.decompositions import REJECTED
from app.domain.alignment import System
from app.vocab.lookup import labels

router = APIRouter(prefix="/api/v1", tags=["alignments"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
MOST_ITEMS = 50


class AlignedConceptOut(BaseModel):
    """The concept, or the occupation, as it is called now, at the revision a decision names."""

    id: UUID
    revision: int
    concept_class: SourceClass
    label: str
    qualifier: str
    definition: str | None


class ConceptAlignmentsOut(AlignedConceptOut):
    # with those of all that was merged into it; no rejected one
    alignments: list[AlignmentOut]
    introductions: dict[UUID, IntroductionOut]  # Wikipedia's of the items they lead to, by the alignment's id


class ReviewItemOut(BaseModel):
    """An alignment to decide on, or a case the look-up in the system left open, which has none."""

    system: System
    concept: AlignedConceptOut  # what the alignment's own was merged into at last, itself where it was not
    alignment: AlignmentOut | None
    description: str | None  # the entry's, in the system's present release
    target_gone: bool  # that release does not know the entry (any more)
    introduction: IntroductionOut | None  # of an item of Wikidata, where its article is loaded


class ReviewPageOut(BaseModel):
    items: list[ReviewItemOut]
    next: str | None  # ``after`` of the following page; none where this is the last
    relations: list[str]  # what a confirmation may name
    labels: dict[str, str]  # each of them by its German label


class AlignmentReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Verdict  # of cv:ReviewStatuses, by its rev_ name; proposed: a decision taken back
    revision: int = Field(ge=1)  # the alignment's
    concept: SeenRow | None = None  # as it was shown; a confirmation names it
    relation: str | None = None  # with a confirmation alone; null: the one it has


class AlignmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    system: System
    entry_id: str = Field(max_length=500)  # as app/api/alignments.py's search gives it
    relation: str
    revision: int = Field(ge=1)  # the concept's


class CaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    system: System
    revision: int = Field(ge=1)  # the concept's


def _a_key(after: str) -> str:
    read_key(after)
    return after


def _conflicts(codes: str) -> Responses:
    return NOT_EDITOR | {409: {"model": ErrorBody, "description": f"{STALE}, {codes}"}}


@router.get(
    "/alignments/review",
    summary="The alignments and open cases that wait for a decision - the editors alone",
    responses=NOT_EDITOR,
)
async def list_alignments(
    request: Request,
    who: Account,
    system: Annotated[System | None, Query(description="Those of this system only")] = None,
    after: Annotated[
        str | None, Query(description="``next`` of the page before"), AfterValidator(_a_key)
    ] = None,
    limit: Annotated[int, Query(ge=1, le=MOST_ITEMS)] = 20,
) -> ReviewPageOut:
    editors_only(who)
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        # one more tells whether there is a further page
        found = await alignments_to_review(connection, system=system, after=after, limit=limit + 1)
        relations = await offered_relations(connection)
        items = found[:limit]
        told = [(item, alignment_of(item)) for item in items]
        introductions = await introductions_to(connection, [each for _, each in told if each is not None])
        return ReviewPageOut(
            items=[_item(item, alignment, introductions) for item, alignment in told],
            next=items[-1].key if len(found) > limit else None,
            relations=relations,
            labels=await labels(connection, relations),
        )


@router.post(
    "/alignments/{alignment_id}/review",
    summary="Confirm an alignment, reject it, or take that back - the editors alone",
    responses=_conflicts(EXACT_MATCH)
    | INVALID
    | {404: {"model": ErrorBody, "description": "no_alignment: none (any more)"}},
)
async def review_one(
    alignment_id: UUID, body: AlignmentReviewIn, request: Request, who: Account
) -> RevisionOut:
    async with _deciding(request, who) as connection:
        revision = await review_alignment(
            connection,
            alignment_id,
            body.status,
            revision=body.revision,
            concept=None if body.concept is None else (body.concept.id, body.concept.revision),
            relation=body.relation,
            role=_role(who),
        )
        if revision != body.revision:
            details: dict[str, str] = {"status": body.status}
            if body.relation is not None:
                details["relation"] = body.relation
            await audit(connection, who, "alignment.review", f"alignment:{alignment_id}", details)
    return RevisionOut(id=alignment_id, revision=revision)


@router.get(
    "/concepts/{concept_id}/alignments",
    summary="What a concept, or an occupation, is aligned to - the editors alone",
    responses=NOT_EDITOR | NO_CONCEPT,
)
async def read_aligned(concept_id: UUID, request: Request, who: Account) -> ConceptAlignmentsOut:
    """Either as it is itself: one merged is not followed, as its alignments may be read there alone."""
    editors_only(who)
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        if (concept := await concept_to_review(connection, concept_id)) is None:
            raise no_concept()
        found = (await alignments_of(connection, [concept_id]))[concept_id]
        aligned = [alignment_out(each) for each in found if each.review_status != REJECTED]
        return ConceptAlignmentsOut(
            **vars(concept),
            alignments=aligned,
            introductions=await introductions_to(connection, aligned),
        )


@router.post(
    "/concepts/{concept_id}/alignments",
    summary="Align a concept to an entry chosen by hand, confirmed - the editors alone",
    status_code=201,
    responses=_conflicts(
        f"{NOT_CONFIRMED}, no_such_target: none in the system's present release, {EXACT_MATCH}"
    )
    | NO_CONCEPT
    | INVALID
    | {200: {"model": RevisionOut, "description": "The concept had the entry: confirmed as asked"}},
)
async def align_by_hand(
    concept_id: UUID, body: AlignmentIn, request: Request, response: Response, who: Account
) -> RevisionOut:
    """The answer names the alignment: a new one, or the one there was to the entry."""
    async with _deciding(request, who) as connection:
        done = await set_alignment(
            connection,
            concept_id,
            body.system,
            body.entry_id,
            body.relation,
            concept_revision=body.revision,
            role=_role(who),
        )
        details = {"alignment": str(done.id), "system": body.system, "relation": body.relation}
        await audit(connection, who, "alignment.set", f"concept:{concept_id}", details)
    if not done.new:
        response.status_code = 200
    return RevisionOut(id=done.id, revision=done.revision)


@router.post(
    "/concepts/{concept_id}/alignments/close",
    summary="Say that no entry of a system fits a concept - the editors alone",
    status_code=204,
    responses=_conflicts(
        f"{NOT_CONFIRMED}, no_open_case, proposal_waiting (details.alignment_id: to be rejected first)"
    )
    | NO_CONCEPT,
)
async def close_one(concept_id: UUID, body: CaseIn, request: Request, who: Account) -> Response:
    async with _deciding(request, who) as connection:
        role = _role(who)
        await close_case(connection, concept_id, body.system, concept_revision=body.revision, role=role)
        # the table has no place for the role
        details = {"system": body.system, "role": role}
        await audit(connection, who, "alignment.close", f"concept:{concept_id}", details)
    return Response(status_code=204)


@asynccontextmanager
async def _deciding(request: Request, who: Principal) -> AsyncIterator[psycopg.AsyncConnection]:
    """The transaction of a decision; what it is refused by answered with its code."""
    editors_only(who)
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                yield connection
        except REFUSED as error:
            raise await alignment_refusal(connection, who, error) from error


def _role(who: Principal) -> str:
    """The role that decides, as the row keeps it: whoever is of the Redaktion decides as that."""
    return "redaktion" if "redaktion" in who.roles else "admin"


def _item(
    item: ReviewItem, alignment: AlignmentOut | None, introductions: dict[UUID, IntroductionOut]
) -> ReviewItemOut:
    return ReviewItemOut(
        system=item.system,
        concept=AlignedConceptOut.model_validate(vars(item.concept)),
        alignment=alignment,
        description=None if item.target is None else item.target.description,
        target_gone=item.target_gone,
        introduction=None if alignment is None else introductions.get(alignment.id),
    )
