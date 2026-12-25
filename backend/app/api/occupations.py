"""The occupations a document's specifications train for (plan M3c F2; app/db/occupations.py,
occupation_choice.py), of the KldB's directory.

Read by who reads the document, proposals and rejected ones with their status by who edits it, by others the
confirmed ones, as the interpretation beside them is (app/api/interpretation_rows.py). Decided on by the
editors (Redaktion, Admin) alone, whether the document is frozen or not: the role is asked before anything is
read. A change names what it was made on by its revision, is all or nothing, and has its entry in the audit
log, which says ids and codes and never a word of the document or the directory.

What a specification names without saying which occupation is kept nowhere. Telling it compares the
document's words with thousands of names, in a child process where they are many
(app/pipeline/occupation_said.py): a route of its own, ``COMPARISONS_AT_ONCE`` in a process, each within
``WAIT_S``, the wait for its turn with it.
"""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.alignment_answers import AlignmentOut, alignment_out
from app.api.concept_answers import (
    NOT_EDITOR,
    REFUSED,
    STALE,
    Responses,
    RevisionOut,
    SeenRow,
    editors_only,
    one_revision_each,
    refusal,
    stale_rows,
)
from app.api.deps import require_account
from app.api.document_access import editable_content, readable_document, reader
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.interpretation_rows import READ_RESPONSES
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.db.access import Level
from app.db.alignment_review import UnknownTarget
from app.db.alignments import AlignmentRow, alignments_of
from app.db.anchors import CV
from app.db.authority import active_release
from app.db.candidates import SEARCHED_SIGNS
from app.db.concept_standing import CONFIRMED
from app.db.interpretation_review import StaleInterpretation
from app.db.occupation_choice import NoSpecification, choose_occupation
from app.db.occupation_search import names_like
from app.db.occupations import OccupationLink, occupations_of, review_occupation, specifications_said
from app.domain.interpretation import ConfidenceLevel, confidence_level
from app.domain.occupation import OccupationName, still_said
from app.domain.text import storable
from app.exports.mem_export import REQUEST_S
from app.pipeline.n1_occupation import open_occupations
from app.pipeline.occupation_said import ComparisonFailed

router = APIRouter(prefix="/api/v1", tags=["interpretation"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
COMPARISONS_AT_ONCE = 2
WAIT_S = REQUEST_S  # the same edge in front of it as of the exports
RETRY_AFTER_S = 30
MOST_NAMES = 20
MOST_LINKS = 200  # of one specification, and room
DECIDE_RESPONSES: Responses = READ_RESPONSES | NOT_EDITOR


class OccupationOut(BaseModel):
    """As the directory's release ``version`` had it when the occupation was first named."""

    id: UUID
    name: str | None  # to the editors alone (plan M3c, section 9): others have the document's words
    code: str
    version: str


class OccupationLinkOut(BaseModel):
    id: UUID
    revision: int
    occupation: OccupationOut
    mention_text: str | None  # the specification's words for it; none where it does not say it (any more)
    origin: str
    review_status: str
    confidence: ConfidenceLevel | None  # none of a person's choice
    alignments: list[AlignmentOut]  # the occupation's to ESCO, the confirmed ones alone


class TrainedSpecificationOut(BaseModel):
    id: UUID
    title: str
    field_text: str | None
    links: list[OccupationLinkOut]  # none where it names no occupation, or not which


class DocumentOccupationsOut(BaseModel):
    wording: Level  # how much of its wording the caller is told: less than full, its words are null
    directory: str | None  # the version of the KldB's release that is read; none where none is loaded
    specifications: list[TrainedSpecificationOut]


class NameOut(BaseModel):
    code: str
    name: str


class FoundNameOut(NameOut):
    version: str  # of the release it is of


class OpenSpecificationOut(BaseModel):
    specification_id: UUID
    names: list[NameOut]  # those in question, the first of them


class OccupationReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["proposed", "confirmed", "rejected"]  # of cv:ReviewStatuses, by its rev_ name
    revision: int = Field(ge=1)


class OccupationIn(BaseModel):
    """An occupation chosen for a specification, by a code and a name the directory has for it."""

    model_config = ConfigDict(extra="forbid")
    specification_id: UUID
    code: str = Field(pattern=r"^[0-9]{5}$")
    name: Annotated[str, Field(min_length=1, max_length=500), AfterValidator(storable)]
    # the specification's links as they were shown, every one of them
    seen: Annotated[list[SeenRow], AfterValidator(one_revision_each)] = Field(max_length=MOST_LINKS)
    replaces: UUID | None = None  # the one it goes in place of, which is rejected


@router.get(
    "/documents/{document_id}/occupations",
    summary="The occupations a document's specifications are linked to",
    responses=READ_RESPONSES,
)
async def read_occupations(document_id: UUID, request: Request, who: Account) -> DocumentOccupationsOut:
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        settings = request.app.state.settings
        document = await readable_document(connection, who, settings, document_id)
        links = await occupations_of(connection, document_id, reader(who, settings))
        aligned = await alignments_of(connection, {link.occupation_id for link in links})
        named = bool(who.roles & EDITORS)
        release = await active_release(connection, "kldb")
        return DocumentOccupationsOut(
            wording=document.wording,
            directory=None if release is None else release.version,
            specifications=[
                TrainedSpecificationOut(
                    id=each.id,
                    title=each.title,
                    field_text=each.field_text,
                    links=[
                        _link(link, each.texts, aligned[link.occupation_id], named=named)
                        for link in links
                        if link.specification_id == each.id
                    ],
                )
                for each in await specifications_said(connection, document_id, reader(who, settings))
            ],
        )


@router.get(
    "/documents/{document_id}/occupations/open",
    summary="The specifications that name an occupation, but not which - the editors alone",
    responses=DECIDE_RESPONSES
    | {503: {"model": ErrorBody, "description": "occupations_unavailable: not told in its time, try again"}},
)
async def read_open(document_id: UUID, request: Request, who: Account) -> list[OpenSpecificationOut]:
    """Reckoned anew each time: to be asked where somebody is to choose, not with every page."""
    editors_only(who)
    pool, settings = request.app.state.pool, request.app.state.settings
    async with pool.connection() as connection:
        document = await editable_content(connection, who, settings, document_id)
    try:
        async with asyncio.timeout(WAIT_S), request.app.state.occupation_comparisons:
            found = await open_occupations(pool, settings, document)
    except (ComparisonFailed, TimeoutError):
        raise Refusal(
            503, "occupations_unavailable", "The names were not compared in their time: try again.",
            {"Retry-After": str(RETRY_AFTER_S)},
        ) from None  # fmt: skip
    return [
        OpenSpecificationOut(
            specification_id=each.id, names=[NameOut(code=name.code, name=name.name) for name in each.names]
        )
        for each in found
    ]


@router.post(
    "/documents/{document_id}/occupations/{link_id}/review",
    summary="Confirm an occupation of a document, reject it, or take that back - the editors alone",
    responses=DECIDE_RESPONSES
    | {409: {"model": ErrorBody, "description": f"{STALE}, no_iri_base: the service names none (IRI_BASE)"}},
)
async def review_link(
    document_id: UUID, link_id: UUID, body: OccupationReviewIn, request: Request, who: Account
) -> RevisionOut:
    editors_only(who)
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await editable_content(connection, who, settings, document_id)
                revision = await review_occupation(
                    connection, document_id, link_id, f"{CV}rev_{body.status}", revision=body.revision,
                    base=settings.iri_base,
                )  # fmt: skip
                if revision != body.revision:
                    details = {"link": str(link_id), "status": body.status}
                    await audit(connection, who, "occupation.review", f"document:{document_id}", details)
        except REFUSED as error:
            raise await refusal(connection, who, error, {link_id: "occupation_link"}) from error
    return RevisionOut(id=link_id, revision=revision)


@router.put(
    "/documents/{document_id}/occupations",
    summary="Link a specification to an occupation of the directory, confirmed - the editors alone",
    responses=DECIDE_RESPONSES
    | {
        404: {
            "model": ErrorBody,
            "description": "no_document: none the caller may read; no_specification: none of the document",
        },
        409: {
            "model": ErrorBody,
            "description": f"{STALE}, no_such_target: the directory has no such name for the code, "
            "no_iri_base: the service names none (IRI_BASE)",
        },
    },
)
async def put_occupation(
    document_id: UUID, body: OccupationIn, request: Request, who: Account
) -> RevisionOut:
    """The answer names the link: a new one, or the one there was to the occupation."""
    editors_only(who)
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await editable_content(connection, who, settings, document_id)
                chosen = await choose_occupation(
                    connection, document_id, body.specification_id, OccupationName(body.code, body.name),
                    seen={row.id: row.revision for row in body.seen}, replaces=body.replaces,
                    base=settings.iri_base,
                )  # fmt: skip
                if chosen.changed:
                    details = {
                        "link": str(chosen.id), "specification": str(body.specification_id),
                        "code": body.code,
                    }  # fmt: skip
                    if body.replaces is not None:
                        details["replaces"] = str(body.replaces)
                    await audit(connection, who, "occupation.set", f"document:{document_id}", details)
        except NoSpecification:
            raise Refusal(404, "no_specification", "The document has no such specification.") from None
        except UnknownTarget:
            raise Refusal(409, "no_such_target", "The directory has no such name for the code.") from None
        except StaleInterpretation as error:
            raise stale_rows(error.current, {}, "occupation_link") from error
        except REFUSED as error:
            raise await refusal(connection, who, error) from error
    return RevisionOut(id=chosen.id, revision=chosen.revision)


@router.get(
    "/occupations",
    summary="The names of the KldB's directory that have the words asked - the editors alone",
    responses=NOT_EDITOR,
)
async def find_names(
    request: Request,
    who: Account,
    q: Annotated[str, Query(min_length=1, max_length=SEARCHED_SIGNS), AfterValidator(storable)],
) -> list[FoundNameOut]:
    """One code has many names: ``/authority/kldb`` tells the codes, this one what an occupation is called.
    None where the directory is not loaded."""
    editors_only(who)
    async with request.app.state.pool.connection() as connection:
        found = await names_like(connection, q, limit=MOST_NAMES)
    return [FoundNameOut(code=each.code, name=each.name, version=found.version) for each in found.names]


def _link(
    row: OccupationLink, texts: tuple[str, ...], aligned: list[AlignmentRow], *, named: bool
) -> OccupationLinkOut:
    """``named``: with the directory's name for the occupation."""
    words = row.mention_text
    return OccupationLinkOut(
        id=row.id,
        revision=row.revision,
        occupation=OccupationOut(
            id=row.occupation_id,
            name=row.name if named else None,
            code=row.kldb_code,
            version=row.kldb_version,
        ),
        mention_text=words if words and still_said(words, texts) else None,
        origin=row.origin,
        review_status=row.review_status,
        confidence=confidence_level(row.confidence),
        alignments=[alignment_out(each) for each in aligned if each.review_status == CONFIRMED],
    )
