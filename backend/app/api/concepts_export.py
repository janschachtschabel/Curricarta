"""The export of what was read into a frozen document (plan M3b G1): ``GET /documents/{id}/concepts.ttl``
gives its decompositions and the concepts it is linked to as Turtle (app/exports/concepts_rdf.py), beside its
Kern export (app/api/kern_export.py), which holds the statements this one only names - to whom, on which
conditions and within which limits as there: who may read the document and its entry's content (404
``no_document``, 403 ``file_hidden``), frozen (409 ``export_not_frozen``: only then do its statements have
their IRIs), counted with the other exports (429 ``too_many_exports``), built in a child process in its time
(503 ``export_unavailable``).

It is made anew each time and kept nowhere, as every review changes it: of one snapshot of the database, as
are the counts of what is generated and not reviewed in the header ``Curricarta-Generated``. A document nobody
interpreted gives an empty graph, its counts 0. With the interpretation switched off (INTERPRETATION_ENABLED)
what is there is given as before: no model is asked.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_account
from app.api.document_access import readable_document
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.kern_export import RETRY_AFTER_S
from app.api.limits import within_limit
from app.core.auth import Principal
from app.exports.concepts_child import run_child
from app.exports.concepts_rows import read_concepts
from app.exports.kern_export import KernExporter
from app.exports.mem_export import ExportUnavailable

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
GENERATED_HEADER = "Curricarta-Generated"
build_child = run_child  # the child's target (a test starts another)


@router.get(
    "/documents/{document_id}/concepts.ttl",
    summary="Export a frozen document's decompositions and concepts as Curriculum-Kern RDF (Turtle)",
    status_code=200,  # FastAPI reads it from the response class's signature otherwise
    response_class=Response,
    responses={
        200: {
            "content": {"text/turtle": {"schema": {"type": "string", "format": "binary"}}},
            "description": "The decompositions and the confirmed links to confirmed concepts, as a download, "
            "with these concepts' confirmed alignments to Wikidata, the GND and ESCO, and the confirmed "
            "occupations of its specifications with the KldB's code and theirs to ESCO; "
            f"counted in {GENERATED_HEADER} (generated=3; unreviewed=2; links=1; unreviewed-links=4; "
            "alignments=2; unreviewed-alignments=1; exact-as-close=0; occupations=1; "
            "unreviewed-occupations=0): the generated decompositions, those of them nobody reviewed, the "
            "links, those left out unreviewed, the alignments, those left out unreviewed, the exact matches "
            "told as close ones, as a merge brought two of a system together, the occupations, those left "
            "out unreviewed",
        },
        403: {
            "model": ErrorBody,
            "description": "file_hidden: the entry's content is not the caller's to read",
        },
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
        409: {"model": ErrorBody, "description": "export_not_frozen"},
        429: {"model": ErrorBody, "description": "too_many_exports: wait and try again"},
        503: {"model": ErrorBody, "description": "export_unavailable: the build did not end, try again"},
    },
)
async def export_concepts(document_id: UUID, request: Request, who: Account) -> Response:
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    settings = request.app.state.settings
    async with request.app.state.pool.connection() as connection:
        document = await readable_document(connection, who, settings, document_id)
        if document.frozen_at is None:
            raise Refusal(409, "export_not_frozen", "Only a frozen document is exported: freeze it first.")
        await within_limit(
            connection, who.account_id, "export", settings.exports_per_minute, "too_many_exports"
        )
    async with request.app.state.pool.connection() as connection:  # idle: the rows in one snapshot
        rows = await read_concepts(connection, document.id)
    exporter: KernExporter = request.app.state.kern_exporter
    try:
        turtle = await exporter.build(build_child, rows, document.id)
    except ExportUnavailable:
        raise Refusal(
            503, "export_unavailable", "The export was not built in its time: try again.",
            {"Retry-After": str(RETRY_AFTER_S)},
        ) from None  # fmt: skip
    headers = {
        "Content-Disposition": f'attachment; filename="concepts-{document.id}-r{rows.revision}.ttl"',
        "Cache-Control": "private, no-store",
        GENERATED_HEADER: "; ".join(f"{name}={count}" for name, count in rows.counted().items()),
    }
    return Response(turtle, media_type="text/turtle; charset=utf-8", headers=headers)
