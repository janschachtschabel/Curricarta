"""The editors' decisions on concepts (plan M3b F2; app/db/concept_review.py, concept_merging.py,
concept_editing.py): a group of proposals (app/api/concept_proposals.py) confirmed as one concept of
everybody's, proposals turned down and that taken back, two concepts merged and taken apart again, one
changed.

By the editors (Redaktion, Admin) alone, who read every document: the role is asked before anything is read.
Each concept is named with the revision it was seen at; a decision is all or nothing, under the concepts'
lock, with its entry in the audit log, which says ids and names of fields, never a label. What is refused has
a code (app/api/concept_answers.py).
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.concept_answers import (
    DECIDED,
    NO_CONCEPT,
    NOT_EDITOR,
    REFUSED,
    STALE,
    ConceptBrief,
    Responses,
    RevisionOut,
    SeenRow,
    briefs,
    editors_only,
    one_revision_each,
    refusal,
)
from app.api.concepts import ConceptOut, concept_out
from app.api.deps import require_account
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody
from app.core.auth import Principal
from app.db.concept_editing import DEFINITION_LIMIT, ConceptChange, ConceptLabel, LabelRole, edit_concept
from app.db.concept_merging import merge, undo_merge
from app.db.concept_proposals import MOST_PROPOSALS
from app.db.concept_reading import read_concept
from app.db.concept_review import confirm, reject, reopen
from app.db.concept_standing import QUALIFIER_LIMIT, standing
from app.db.concepts import LABEL_LIMIT
from app.vocab.form_values import FieldError

router = APIRouter(prefix="/api/v1", tags=["concepts"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
MOST_DECIDED = MOST_PROPOSALS  # concepts of one decision: as many as a group is told with
SeenRows = Annotated[
    list[SeenRow], Field(min_length=1, max_length=MOST_DECIDED), AfterValidator(one_revision_each)
]
MOST_NAMES = 100  # other names of a concept, and concepts broader than it
INVALID: Responses = {422: {"model": ErrorBody, "description": "invalid_field (details: field, problem)"}}


def _refused(codes: str) -> Responses:
    return NOT_EDITOR | NO_CONCEPT | {409: {"model": ErrorBody, "description": f"{STALE}, {codes}"}}


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposals: SeenRows  # the first gives the IRI
    label: str = Field(max_length=LABEL_LIMIT)
    qualifier: str = Field(default="", max_length=QUALIFIER_LIMIT)
    granularity: str | None = Field(default=None, max_length=2000)


class DecidedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concepts: SeenRows


class DecidedOut(BaseModel):
    revisions: list[RevisionOut]


class MergeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concept: SeenRow
    target: UUID


class UndoMergeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concept: SeenRow


class UndoneOut(BaseModel):
    concept: ConceptOut
    # confirmed competencies that took the other content while the two were one, and go on naming it
    keeping: list[ConceptBrief]


class NameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(max_length=LABEL_LIMIT)
    role: LabelRole
    language: str = Field(default="de", max_length=35)


class ConceptChangeIn(BaseModel):
    """The fields to change; one not sent stays."""

    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    label: str = Field(default="", max_length=LABEL_LIMIT)
    qualifier: str = Field(default="", max_length=QUALIFIER_LIMIT)
    names: list[NameIn] = Field(default=[], max_length=MOST_NAMES)  # all its other names
    broader: list[UUID] = Field(default=[], max_length=MOST_NAMES)  # all that is broader
    granularity: str | None = Field(default=None, max_length=2000)
    definition: str | None = Field(default=None, max_length=DEFINITION_LIMIT)


@router.post(
    "/concepts/confirm",
    summary="Make a group's proposals one concept of everybody's - the editors alone",
    responses=_refused(
        f"{DECIDED}, concept_exists (details.concept_id: merge into it, or tell them apart by a qualifier), "
        "competency_exists (details.concept_id: merge into it), "
        "content_not_confirmed (details.concept_id: goes first), not_one_group, no_iri_base"
    )
    | INVALID,
)
async def confirm_proposals(body: ConfirmIn, request: Request, who: Account) -> ConceptOut:
    async with _deciding(request, who) as connection:
        concept = await confirm(
            connection,
            _seen(body.proposals),
            label=body.label,
            qualifier=body.qualifier,
            granularity_iri=body.granularity,
            base=request.app.state.settings.iri_base,
        )
        details = {"proposals": [str(row.id) for row in body.proposals]}
        await audit(connection, who, "concept.confirm", f"concept:{concept}", details)
        return await concept_out(connection, who, await read_concept(connection, concept))


@router.post(
    "/concepts/reject", summary="Turn proposals down - the editors alone", responses=_refused(DECIDED)
)
async def reject_proposals(body: DecidedIn, request: Request, who: Account) -> DecidedOut:
    async with _deciding(request, who) as connection:
        await reject(connection, _seen(body.concepts))
        return await _decided(connection, who, "concept.reject", body)


@router.post(
    "/concepts/reopen",
    summary="Take the rejection of proposals back - the editors alone",
    responses=_refused(DECIDED),
)
async def reopen_proposals(body: DecidedIn, request: Request, who: Account) -> DecidedOut:
    async with _deciding(request, who) as connection:
        await reopen(connection, _seen(body.concepts))
        return await _decided(connection, who, "concept.reopen", body)


@router.post(
    "/concepts/merge",
    summary="Merge a concept into another - the editors alone",
    responses=_refused(f"{DECIDED}, merge_ring, merge_unfit (details.reason: class, home)"),
)
async def merge_concepts(body: MergeIn, request: Request, who: Account) -> ConceptOut:
    """The answer is the concept merged, with its revision after, by which the merge is taken back."""
    async with _deciding(request, who) as connection:
        concept = body.concept.id
        await merge(connection, concept, body.target, body.concept.revision)
        await audit(connection, who, "concept.merge", f"concept:{concept}", {"target": str(body.target)})
        return await concept_out(connection, who, await read_concept(connection, concept))


@router.post(
    "/concepts/undo-merge",
    summary="Take a merge apart again - the editors alone",
    responses=_refused(
        "not_merged, name_taken (details.concept_id: rename that one first), competency_exists "
        "(details.concept_id), merge_built_upon (details.concepts: competencies "
        "merged since, taken apart first)"
    ),
)
async def undo_a_merge(body: UndoMergeIn, request: Request, who: Account) -> UndoneOut:
    async with _deciding(request, who) as connection:
        concept = body.concept.id
        keeping = await undo_merge(connection, concept, body.concept.revision)
        details = {"keeping": [str(each) for each in keeping]}
        await audit(connection, who, "concept.undo_merge", f"concept:{concept}", details)
        told = await briefs(connection, keeping)
        return UndoneOut(
            concept=await concept_out(connection, who, await read_concept(connection, concept)),
            keeping=[told[each] for each in keeping],
        )


@router.patch(
    "/concepts/{concept_id}",
    summary="Change how a concept is called, what is broader, its granularity, its definition",
    responses=_refused(
        f"{DECIDED}, concept_exists (details.concept_id), proposal_exists (details.concept_id: of the same "
        "document, turned down or not), broader_ring, broader_unfit"
    )
    | INVALID,
)
async def change_concept(
    concept_id: UUID, body: ConceptChangeIn, request: Request, who: Account
) -> ConceptOut:
    async with _deciding(request, who) as connection:
        change = _change(body)
        try:
            revision = await edit_concept(connection, concept_id, body.revision, change)
        except FieldError as error:
            if error.key == "labels":  # as the request calls them
                raise FieldError("names", error.problem) from error
            raise
        if revision != body.revision:
            fields = sorted(body.model_fields_set - {"revision"})
            await audit(connection, who, "concept.edit", f"concept:{concept_id}", {"fields": fields})
        return await concept_out(connection, who, await read_concept(connection, concept_id))


@asynccontextmanager
async def _deciding(request: Request, who: Principal) -> AsyncIterator[psycopg.AsyncConnection]:
    """The transaction of a decision; what it is refused by answered with its code."""
    editors_only(who)
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                yield connection
        except REFUSED as error:
            raise await refusal(connection, who, error) from error


def _seen(rows: Sequence[SeenRow]) -> dict[UUID, int]:
    return {row.id: row.revision for row in rows}


async def _decided(
    connection: psycopg.AsyncConnection, who: Principal, action: str, body: DecidedIn
) -> DecidedOut:
    after = await standing(connection, _seen(body.concepts))
    await audit(connection, who, action, "concepts", {"concepts": [str(each) for each in after]})
    return DecidedOut(revisions=[RevisionOut(id=each, revision=row.revision) for each, row in after.items()])


def _change(body: ConceptChangeIn) -> ConceptChange:
    """The fields sent."""
    change: ConceptChange = {}
    sent = body.model_fields_set
    if "label" in sent:
        change["label"] = body.label
    if "qualifier" in sent:
        change["qualifier"] = body.qualifier
    if "names" in sent:
        change["labels"] = [ConceptLabel(name.label, name.role, name.language) for name in body.names]
    if "broader" in sent:
        change["broader"] = body.broader
    if "granularity" in sent:
        change["granularity"] = body.granularity
    if "definition" in sent:
        change["definition"] = body.definition
    return change
