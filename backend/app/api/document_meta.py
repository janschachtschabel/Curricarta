"""A document's work and metadata (plan M1 9.6; Paket 9b H3, H4; app/db/document_meta.py): the editors
(Redaktion, Admin) set its work - one there is, or one made of a title, a country and a short title -,
its owner and the editors its issuer, edition, title and countries and the edition it supersedes - a
frozen one of the same work under another IRI the caller reads, else 422 ``invalid_field`` (plan M3a B2).
Refused as app/api/edit_answers.py says, a work there is not with 404 ``no_work``, and what the document's
IRI is made of once it has one with 409 ``named``. Who says what they saw there (``instead_of``) writes over
nothing another set since: 409 ``work_changed`` (details.work), ``metadata_changed`` (details.now). A
second work of a country and short title is none to make: 409 ``work_exists`` (details.work, unless the caller
may not be told of it). Each audited; the answer is the document.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import require_account
from app.api.document_access import EDITED, NOT_YOURS_TO_EDIT, editable_document, reader, visible_document
from app.api.documents import DocumentOut, Notation, document_out
from app.api.edit_answers import REFUSED, Responses, answers, audit, refusal_of
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.db.document_meta import ExistingWork, NewWork, SeenWork, set_metadata, set_work
from app.db.documents import DocumentError

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
NO_DOCUMENT = "no_document: none the caller may read"
META_RESPONSES: Responses = {
    422: {"model": ErrorBody, "description": "invalid_field (details: field, problem)"},
    409: {
        "model": ErrorBody,
        "description": "job_open (details.job_id to the owner and the admins), frozen, named: the"
        " document's IRI is made of it; not_extracted for the metadata: X4 has not read every package;"
        " work_changed (details.work: the one it has now), metadata_changed (details.now): not as the body"
        " says it was shown, nor what it asks for; work_exists: one of this country and short title is there"
        " (details.work: the one with an IRI, else the oldest; no details where only documents hidden from"
        " the caller name it)",
    },
}


class ExistingWorkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_id: UUID
    # the work the page shows at the document, null for none: with another there by now, nothing is set
    instead_of: UUID | None = None


class NewWorkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    region: Annotated[str, Field(pattern=r"^[A-Z]{2}(-[A-Z0-9]{1,3})?$")]  # ISO 3166: DE, DE-NW
    short_title: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=200)]  # a slug
    instead_of: UUID | None = None


class SeenMetadataIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    issuer: str | None = None
    edition: str | None = None
    regions: list[Notation] | None = None  # in any order
    supersedes: UUID | None = None  # by its document's id


class MetadataIn(BaseModel):
    """The metadata to set and the edition it supersedes (a document's id); one left out stays, null or a
    blank text empties it."""

    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    issuer: str | None = None
    edition: str | None = None
    regions: Annotated[list[Notation], Field(max_length=17)] | None = None  # null: its work's
    supersedes: UUID | None = None
    # those of the row the page shows: where one is another by now, nothing is set. One left out is not asked
    instead_of: SeenMetadataIn = SeenMetadataIn()


@router.patch(
    "/documents/{document_id}/work",
    summary="Set the document's work: one there is, or one made - the editors alone",
    responses=answers(NO_DOCUMENT + "; no_work: no such work", META_RESPONSES)
    | {
        403: {
            "model": ErrorBody,
            "description": f"not_editor: the editors alone set a work; {NOT_YOURS_TO_EDIT}",
        }
    },
)
async def set_a_work(
    document_id: UUID, body: ExistingWorkIn | NewWorkIn, request: Request, who: Account
) -> DocumentOut:
    settings = request.app.state.settings
    work = (
        ExistingWork(body.work_id)
        if isinstance(body, ExistingWorkIn)
        else NewWork(body.title, body.region, body.short_title)
    )
    seen = SeenWork(body.instead_of) if "instead_of" in body.model_fields_set else None
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await editable_document(connection, who, settings, document_id)
                if not who.roles & EDITORS:
                    raise Refusal(403, "not_editor", "Only the editors set a document's work.")
                done = await set_work(connection, reader(who, settings), document_id, work, seen)
                if done is None:  # taken away meanwhile
                    raise Refusal(404, "no_document", "No such document.")
                details = {"work": str(done.work_id), "made": isinstance(work, NewWork)}
                if done.deleted is not None:
                    details["deleted"] = str(done.deleted)
                await audit(connection, who, "document.work", f"document:{document_id}", details)
        except DocumentError as error:
            if error.code != "no_work":
                raise await refusal_of(connection, who, document_id, error) from error
            raise Refusal(404, "no_work", "No such work.") from error
        except REFUSED as error:
            raise await refusal_of(connection, who, document_id, error) from error
        return await document_out(
            connection, await visible_document(connection, who, settings, document_id), who
        )


@router.patch(
    "/documents/{document_id}",
    summary="Set the document's issuer, edition, title or countries, or the edition it supersedes",
    responses=answers(NO_DOCUMENT, META_RESPONSES) | EDITED,
)
async def set_the_metadata(
    document_id: UUID, body: MetadataIn, request: Request, who: Account
) -> DocumentOut:
    settings = request.app.state.settings
    given: dict[str, Any] = body.model_dump(include=body.model_fields_set - {"instead_of"})
    seen = body.instead_of.model_dump(include=body.instead_of.model_fields_set)
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await editable_document(connection, who, settings, document_id)
                changed = await set_metadata(connection, reader(who, settings), document_id, given, seen)
                if changed is None:  # taken away meanwhile
                    raise Refusal(404, "no_document", "No such document.")
                if changed:
                    details = {"fields": sorted(given)}
                    await audit(connection, who, "document.edit", f"document:{document_id}", details)
        except REFUSED as error:
            raise await refusal_of(connection, who, document_id, error) from error
        return await document_out(
            connection, await visible_document(connection, who, settings, document_id), who
        )
