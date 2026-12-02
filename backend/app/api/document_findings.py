"""A document's findings (plan M1 8b; table validation_finding): what the extraction's stages found on it
- X5's checks, the SHACL gate, the reading of the model's answers - gravest first, each with the kind
and the wording or title of the row it is about - a value named by its holder (plan M3a F2) -, the
counts of all beside and at most
``MOST_FINDINGS`` listed. Who may read the document reads them (app/api/document_access.py); its
owner reads too which work packages a repair would ask again (POST /documents/{id}/repair).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.api.deps import require_account
from app.api.document_access import readable_document
from app.api.errors import AUTH_RESPONSES, ErrorBody
from app.core.auth import Principal
from app.db.findings import findings_of
from app.db.runs import done_stages
from app.domain.l1 import Severity
from app.pipeline.x6_units import repairable_units

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]


class FocusOut(BaseModel):
    kind: str  # the kind of the row: "statement", "node", "document", "frame_part", "workload" …
    id: UUID
    # its wording or title - a value's holder's -, cut to what a list shows; none for a row without
    label: str | None
    # a value's ("level_assignment", "time_span", "workload", "applicability_context"): the row that holds it
    # - "node", "statement", "specification", "assessment", "placement"; a period's its workload's, a
    # context's values' its specification -, none for another row and a value gone
    holder_kind: str | None
    holder_id: UUID | None
    # a placement's, or a value's at one: the node it places, which the tree counts it at (plan M3a K)
    placed_node_id: UUID | None


class FindingOut(BaseModel):
    rule: str  # "x5.wording_not_found", "shacl.StatementShape" …
    severity: Severity
    stage: str | None  # the stage whose run found it, "X5"
    focus: FocusOut
    path: str | None  # the property, where it is about one
    message: str
    message_lang: str | None  # its language where the stage knew it, SHACL's German "de"; else English
    unit: str | None  # the work package it names, "E2"


class SeverityCounts(BaseModel):
    violation: int
    warning: int
    info: int


class FindingsOut(BaseModel):
    counts: SeverityCounts  # of all the document's findings
    findings: list[FindingOut]
    truncated: bool  # more were found than are listed
    # the work packages a repair would ask again, "E2": to the owner, once X5 has checked the document
    repairable: list[str]


@router.get(
    "/documents/{document_id}/findings",
    summary="The document's findings, gravest first",
    responses={
        403: {
            "model": ErrorBody,
            "description": "file_hidden: the entry's content is no longer yours to read",
        },
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
    },
)
async def read_findings(document_id: UUID, request: Request, who: Account) -> FindingsOut:
    async with request.app.state.pool.connection() as connection:
        # a finding names its row's wording or title: the entry's content
        document = await readable_document(connection, who, request.app.state.settings, document_id)
        page = await findings_of(connection, document_id)
        repairable: list[str] = []
        if document.owner_id == who.account_id and "X5" in await done_stages(connection, document_id):
            cap = request.app.state.output_cap
            repairable = [unit.package.key for unit in await repairable_units(connection, document_id, cap)]
    return FindingsOut(
        counts=SeverityCounts(**page.counts),
        findings=[
            FindingOut(
                rule=row.rule,
                severity=row.severity,
                stage=row.stage,
                focus=FocusOut(
                    kind=row.focus_kind,
                    id=row.focus_id,
                    label=row.focus_label,
                    holder_kind=row.holder_kind,
                    holder_id=row.holder_id,
                    placed_node_id=row.placed_node_id,
                ),
                path=row.path,
                message=row.message,
                message_lang=row.message_lang,
                unit=row.unit,
            )
            for row in page.rows
        ],
        truncated=page.truncated,
        repairable=repairable,
    )
