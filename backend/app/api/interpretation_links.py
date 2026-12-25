"""A passage of a document linked by a person (plan M3b F2, M3d A4; app/db/interpretation_review.py,
concept_by_hand.py): to a concept there is, or to the one a label names. By whom and when is as reading and
reviewing are (interpretation_rows.py).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from app.api.concept_answers import DECIDED, REFUSED, STALE, SeenRow, refusal
from app.api.deps import require_account
from app.api.document_access import CONTENT_EDITED, editable_content
from app.api.edit_answers import audit
from app.api.errors import AUTH_RESPONSES, ErrorBody
from app.api.interpretation_rows import READ_RESPONSES
from app.core.auth import Principal
from app.db.concept_by_hand import link_by_label
from app.db.concept_links import Holder, HolderKind
from app.db.interpretation_review import set_link

router = APIRouter(prefix="/api/v1", tags=["interpretation"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]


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


@router.put(
    "/documents/{document_id}/interpretation/links",
    summary="Link a node, a statement or a decomposition to a concept, in place of another link where named",
    responses=READ_RESPONSES
    | CONTENT_EDITED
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
                await editable_content(connection, who, request.app.state.settings, document_id)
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
    | CONTENT_EDITED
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
                await editable_content(connection, who, request.app.state.settings, document_id)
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
