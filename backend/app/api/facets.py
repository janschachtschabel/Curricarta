"""What a curriculum is counted by on the map, set by hand where the rules fail (plan M4 A1;
app/db/facets.py): the subject, grades, stages and school forms of a document's specification, by the editors
(Redaktion, Admin) alone, on a draft and on a frozen document.

What the body names is set by hand from then on, null given back to the rules; what it does not name stays as
it is. "none" for the subject or the grades, an empty list for the others, says by hand that there is none.
``revision`` is the row's as it was read, null where there was none (409 ``stale_revision`` with the facts as
they stand). It is no part of the document: no check falls due, and a draft's copy takes it along;
once that is made, a fact set on the frozen document goes into its copies not published yet too
(app/db/facet_copies.py). Audited as ``facet.set`` of each by the facts named, never by their values.

Whoever reads the document reads them: of a frozen one what the map counts, of a draft what its freeze would
write (plan M4 A4). That what is known says different things is told to who edits it.
"""

from collections.abc import Collection
from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_account
from app.api.document_access import NOT_YOURS_TO_EDIT, editable_document, visible_document
from app.api.edit_answers import Responses, answers, audit, refusal_of, stale
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.db.editing import StaleRevision, frozen
from app.db.facet_copies import set_with_copies
from app.db.facets import Facet, counted_by, reckoned
from app.domain.facets import NONE, Basis, Fact
from app.domain.grades import FIRST, LAST, STAGES, Stage
from app.domain.school_forms import SCHOOL_FORMS
from app.domain.subjects import SUBJECT_KEYS
from app.vocab.form_values import FieldError

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
RESPONSES: Responses = {
    403: {
        "model": ErrorBody,
        "description": f"not_editor: the editors alone set it; {NOT_YOURS_TO_EDIT}",
    },
    409: {
        "model": ErrorBody,
        "description": "stale_revision (details.current: the facts as they stand)",
    },
    422: {"model": ErrorBody, "description": "invalid_field (details: field, problem): of no list of ours"},
}
Key = Annotated[str, Field(max_length=40)]


class GradesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grade_from: int  # 0 to 13
    grade_to: int


class FacetsIn(BaseModel):
    """The facts to set by hand; one left out stays, null gives it back to the rules, "none" or an empty list
    says that there is none."""

    model_config = ConfigDict(extra="forbid")
    revision: int | None = Field(ge=1)  # as it was read: null where there was no row
    subject: Key | None = None  # a key of our list, or "none"
    grades: GradesIn | Literal["none"] | None = None
    stages: list[Key] | None = Field(default=None, max_length=len(STAGES))
    school_forms: list[Key] | None = Field(default=None, max_length=len(SCHOOL_FORMS))


class GradesOut(BaseModel):
    grade_from: int
    grade_to: int


class FacetsOut(BaseModel):
    specification_id: UUID
    revision: int | None  # the token of a change; null without a row
    subject: str | None  # a key of our list of subjects
    subject_basis: Basis
    grades: GradesOut | None
    grades_basis: Basis
    stages: list[Stage]
    stages_basis: Basis
    school_forms: list[str]
    forms_basis: Basis
    disagrees: list[Fact]  # of which what is known says different things


@router.get(
    "/documents/{document_id}/facets",
    summary="What the document's curricula are counted by: subject, grades, stages and school forms",
    responses={404: {"model": ErrorBody, "description": "no_document: none the caller may read"}},
)
async def read_facets(document_id: UUID, request: Request, who: Account) -> list[FacetsOut]:
    async with request.app.state.pool.connection() as connection:
        document = await visible_document(connection, who, request.app.state.settings, document_id)
        told = await _told(connection, document_id, frozen=document.frozen_at is not None)
        found = [facets_out(facet) for facet in told]
    if document.may_edit:
        return found
    return [facet.model_copy(update={"disagrees": []}) for facet in found]


@router.put(
    "/documents/{document_id}/facets/{specification_id}",
    summary="Set a curriculum's subject, grades, stages or school forms by hand - the editors alone",
    responses=answers(
        "no_document: none the caller may read; no_specification: none of the document's", RESPONSES
    ),
)
async def set_a_curriculum_s_facets(
    document_id: UUID, specification_id: UUID, body: FacetsIn, request: Request, who: Account
) -> FacetsOut:
    settings = request.app.state.settings
    named = body.model_fields_set - {"revision"}
    async with request.app.state.pool.connection() as connection:
        try:
            async with connection.transaction():
                await editable_document(connection, who, settings, document_id)
                if not who.roles & EDITORS:
                    raise Refusal(403, "not_editor", "Only the editors set what a curriculum is counted by.")
                given = {name: value for name, value in _given(body).items() if name in named}
                found = await set_with_copies(connection, document_id, specification_id, body.revision, given)
                if found is None:
                    raise Refusal(404, "no_specification", "No such specification.")
                subject = f"document:{document_id}"
                if found.changed:
                    details = _noted(found.facet, named)
                    await audit(connection, who, "facet.set", subject, details)
                for copy in found.copies:
                    details = _noted(copy.facet, copy.facts) | {"from": subject}
                    await audit(connection, who, "facet.set", f"document:{copy.document_id}", details)
        except StaleRevision as error:
            raise stale("facet", await _current(connection, document_id, specification_id)) from error
        except FieldError as error:
            raise await refusal_of(connection, who, document_id, error) from error
    return facets_out(found.facet)


def _noted(facet: Facet, facts: Collection[str]) -> dict[str, Any]:
    return {
        "specification": str(facet.specification_id), "revision": facet.revision, "facts": sorted(facts),
    }  # fmt: skip


def _given(body: FacetsIn) -> dict[str, Any]:
    """The body's facts as the store takes them; FieldError for one of no list of ours."""
    if body.subject not in (None, NONE) and body.subject not in SUBJECT_KEYS:
        raise FieldError("subject", "not_offered")
    grades = (
        (body.grades.grade_from, body.grades.grade_to) if isinstance(body.grades, GradesIn) else body.grades
    )
    if isinstance(grades, tuple) and not FIRST <= grades[0] <= grades[1] <= LAST:
        raise FieldError("grades", "not_offered")
    return {
        "subject": body.subject,
        "grades": grades,
        "stages": _listed("stages", body.stages, STAGES),
        "school_forms": _listed("school_forms", body.school_forms, SCHOOL_FORMS),
    }


def _listed(field: str, values: list[str] | None, offered: tuple[str, ...]) -> tuple[str, ...] | None:
    """The values, each once and in the order of the list they are of."""
    if values is None:
        return None
    if not set(values) <= set(offered):
        raise FieldError(field, "not_offered")
    return tuple(value for value in offered if value in values)


async def _told(connection: psycopg.AsyncConnection, document_id: UUID, *, frozen: bool) -> list[Facet]:
    """Of a frozen document what the map counts, of a draft what its freeze would write."""
    return await (counted_by if frozen else reckoned)(connection, document_id)


async def _current(
    connection: psycopg.AsyncConnection, document_id: UUID, specification_id: UUID
) -> FacetsOut | None:
    found = await _told(connection, document_id, frozen=await frozen(connection, document_id))
    return next((facets_out(facet) for facet in found if facet.specification_id == specification_id), None)


def facets_out(facet: Facet) -> FacetsOut:
    told = facet.facets
    grades = None if told.grades is None else GradesOut(grade_from=told.grades[0], grade_to=told.grades[1])
    return FacetsOut(
        specification_id=facet.specification_id, revision=facet.revision,
        subject=told.subject, subject_basis=told.subject_basis,
        grades=grades, grades_basis=told.grades_basis,
        stages=list(told.stages), stages_basis=told.stages_basis,
        school_forms=list(told.school_forms), forms_basis=told.forms_basis, disagrees=list(told.disagrees),
    )  # fmt: skip
