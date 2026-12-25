"""The concepts documents speak of, as any account looks them up (plan M3b F2; migration concept): searched by
their names - by the beginning of a word too, as somebody types it - and read one by one.

A confirmed concept is everybody's. A proposal tells the words of its document, so it is found and read only
by who reads that document and its entry's content; to anyone else it is none, as one that is not there (404
``no_concept``). A name a concept had before may be a proposal's, and so may that of one merged into it: to
anyone but the editors these are neither told nor found, but by the document they are of. The words asked are
searched in the database alone: no model is asked, and no net. What the editors decide on concepts is in
app/api/concept_decisions.py.
"""

from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query, Request
from pydantic import AfterValidator, BaseModel

from app.api.alignment_answers import AlignmentOut, IntroductionOut, alignment_out, introductions_to
from app.api.concept_answers import NO_CONCEPT, ConceptBrief, brief, no_concept
from app.api.deps import require_account
from app.api.document_access import readable_document
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.alignment_proposals import targets_gone
from app.db.alignments import alignments_of
from app.db.candidates import SEARCHED_SIGNS, search_concepts
from app.db.concept_editing import LabelRole
from app.db.concept_reading import ConceptRead, read_concept
from app.db.concept_standing import CONFIRMED, NoConcept
from app.db.concepts import ConceptClass
from app.db.decompositions import PROPOSED
from app.domain.text import storable
from app.vocab.lookup import labels

router = APIRouter(prefix="/api/v1", tags=["concepts"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
MOST_FOUND = 50
FORMER: tuple[LabelRole, ...] = ("hidden", "ambiguous")  # what a concept was called before


class ConceptHitOut(BaseModel):
    id: UUID
    concept_class: ConceptClass
    label: str
    language: str  # the label's
    qualifier: str  # tells homonyms apart; empty where there is none
    broader: str | None  # the label of one broader concept
    confirmed: bool  # else a proposal of the document asked with


class ConceptNameOut(BaseModel):
    label: str
    role: LabelRole
    language: str


class ConceptAlignmentOut(AlignmentOut):
    # whether the system's present release does not know the entry (any more): told to the editors alone, who
    # decide on it, else null
    target_gone: bool | None


class ConceptOut(ConceptBrief):
    revision: int
    definition: str | None
    granularity: str | None  # an IRI of cv:ContentGranularities, a content's alone
    origin: str
    iri: str | None  # given when it was confirmed
    document_id: UUID | None  # whose proposal it is; none once confirmed
    operator_iri: str | None  # a competency's, with its content
    content: ConceptBrief | None
    # its other names; former ones (hidden, ambiguous) of a confirmed concept are told to the editors alone
    names: list[ConceptNameOut]
    broader: list[ConceptBrief]
    merged_into: ConceptBrief | None  # what stands for it now
    # to authority data, with those of all that was merged into it: the confirmed ones, to the editors those
    # proposed, too
    alignments: list[ConceptAlignmentOut]
    # what Wikipedia says of the items they lead to, by the id of the alignment told above
    introductions: dict[UUID, IntroductionOut]
    labels: dict[str, str]  # each value of a list named above by its German label


@router.get(
    "/concepts",
    summary="The concepts whose names begin with or share the words asked, the best fitting first",
    responses={
        403: {
            "model": ErrorBody,
            "description": "file_hidden: the entry's content is no longer yours to read",
        },
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
    },
)
async def find_concepts(
    request: Request,
    who: Account,
    q: Annotated[str, Query(min_length=1, max_length=SEARCHED_SIGNS), AfterValidator(storable)],
    document_id: Annotated[UUID | None, Query(description="With this document's open proposals")] = None,
    concept_class: Annotated[ConceptClass | None, Query(description="Those of this class only")] = None,
    limit: Annotated[int, Query(ge=1, le=MOST_FOUND)] = 20,
) -> list[ConceptHitOut]:
    async with request.app.state.pool.connection() as connection:
        if document_id is not None:
            await readable_document(connection, who, request.app.state.settings, document_id)
        found = await search_concepts(
            connection,
            q,
            document_id=document_id,
            limit=limit,
            concept_class=concept_class,
            former=bool(who.roles & EDITORS),
        )
    return [
        ConceptHitOut(
            id=hit.concept_id,
            concept_class=hit.concept_class,
            label=hit.label,
            language=hit.language,
            qualifier=hit.qualifier,
            broader=hit.broader,
            confirmed=hit.confirmed,
        )
        for hit in found
    ]


@router.get("/concepts/{concept_id}", summary="A concept with its names", responses=NO_CONCEPT)
async def read_one(concept_id: UUID, request: Request, who: Account) -> ConceptOut:
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        try:
            found = await read_concept(connection, concept_id)
            await _readable(connection, who, request.app.state.settings, found.row.home_document_id)
        except NoConcept:
            raise no_concept() from None
        return await concept_out(connection, who, found)


async def _readable(
    connection: psycopg.AsyncConnection, who: Principal, settings: Settings, home: UUID | None
) -> None:
    if home is None:
        return
    try:
        await readable_document(connection, who, settings, home)
    except Refusal:  # which would tell that there is such a proposal
        raise no_concept() from None


async def concept_out(connection: psycopg.AsyncConnection, who: Principal, found: ConceptRead) -> ConceptOut:
    """The concept as the API tells it to who may read it: what is broader but another document's proposal is
    told to the editors alone, who read every document, and so are a confirmed concept's former names, the
    alignments nobody has confirmed, and of which the entry is gone."""
    row = found.row
    every = bool(who.roles & EDITORS)
    broader = [
        each for each in found.broader if every or each.home_document_id in (None, row.home_document_id)
    ]
    told = [
        each
        for each in (await alignments_of(connection, [row.id]))[row.id]
        if each.review_status == CONFIRMED or (every and each.review_status == PROPOSED)
    ]
    gone = await targets_gone(connection, [each.id for each in told]) if every else None
    aligned = [
        ConceptAlignmentOut(
            **dict(alignment_out(each)), target_gone=None if gone is None else each.id in gone
        )
        for each in told
    ]
    named = {row.granularity, row.operator_iri, *(each.relation for each in aligned)}
    return ConceptOut(
        **brief(row).model_dump(),
        revision=row.revision,
        definition=row.definition,
        granularity=row.granularity,
        origin=found.origin,
        iri=found.iri,
        document_id=row.home_document_id,
        operator_iri=row.operator_iri,
        content=None if found.content is None else brief(found.content),
        names=[
            ConceptNameOut.model_validate(name.__dict__)
            for name in found.labels
            if every or row.home_document_id is not None or name.role not in FORMER
        ],
        broader=[brief(each) for each in broader],
        merged_into=None if found.merged_into is None else brief(found.merged_into),
        alignments=aligned,
        introductions=await introductions_to(connection, aligned),
        labels=await labels(connection, {iri for iri in named if iri}),
    )
