"""The Kern export of a frozen document (plan M3a C2, E6, E8): ``GET /documents/{id}/kern.ttl`` gives its
Curriculum-Kern 1.0 graph as Turtle under the IRIs freezing gave (app/exports/kern_export.py) - an extracted
document's as an import's from MEM-Schule, which keeps its MEM export beside it (app/api/exports.py) - to
who edits the document and reads its entry's content; any other account gets, of a published document whose
wording they are told, what the pages show them of it (app/api/exporting.py; 404 ``no_document``, 403
``wording_hidden``, ``file_hidden``), a file of its own (app/exports/kern_others.py), built for the request
and kept nowhere, which says nothing of the check the headers below tell of. Only a frozen
document is exported (409 ``export_not_frozen``), only one whose rows all have their IRIs (409
``export_unnamed``: frozen before its specifications or rules were named, until ``python -m
app.db.name_frozen`` ran); a build that did not end in its time is no answer (503 ``export_unavailable``, try
again), nor one gone from the store between its build and its reading. Exports of both kinds are counted
together per account and minute (429 ``too_many_exports``, EXPORTS_PER_MINUTE). The violations the editors
accepted when they froze it are counted in a header (``Curricarta-Accepted-Violations``), as in the file's
head (plan M3a E7); where X5 checked it under another graph than is built now, ``Curricarta-Graph-Version``
names both (``checked=unknown; built=<version>``), as the file's head does.

The database connections are let go before the build: it runs in a child process for seconds.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_account
from app.api.downloads import ObjectDownload
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.exporting import EXPORT_REFUSED, rows_to_export
from app.core.auth import Principal
from app.core.storage import ObjectNotFound
from app.exports.kern_child import checked_under
from app.exports.kern_export import ExportUnnamed, KernExporter
from app.exports.kern_rdf import KERN_GRAPH_VERSION
from app.exports.kern_rows import read_document
from app.exports.mem_export import ExportUnavailable

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
RETRY_AFTER_S = 30
TURTLE = "text/turtle; charset=utf-8"
VIOLATIONS_HEADER = "Curricarta-Accepted-Violations"
GRAPH_HEADER = "Curricarta-Graph-Version"


@router.get(
    "/documents/{document_id}/kern.ttl",
    summary="Export a frozen document as Curriculum-Kern RDF (Turtle), under the IRIs freezing gave",
    status_code=200,  # FastAPI reads it from the response class's signature otherwise
    response_class=ObjectDownload,
    responses={
        200: {
            "content": {"text/turtle": {"schema": {"type": "string", "format": "binary"}}},
            "description": "The document's Kern Turtle, as a download; the violations the editors accepted "
            f"when they froze it in {VIOLATIONS_HEADER}; where X5 checked it under another graph than is "
            f"built now, both versions in {GRAPH_HEADER} (checked=unknown; built={KERN_GRAPH_VERSION}). To "
            "who does not edit it, what the pages show them of a published document, and neither header",
        },
        403: {"model": ErrorBody, "description": EXPORT_REFUSED},
        404: {"model": ErrorBody, "description": "no_document: none the caller may read"},
        409: {
            "model": ErrorBody,
            "description": "export_not_frozen; export_unnamed: frozen before its specifications or rules "
            "were named (python -m app.db.name_frozen), or its assessments or placements by an earlier image "
            "(freeze a draft copy)",
        },
        429: {"model": ErrorBody, "description": "too_many_exports: wait and try again"},
        503: {"model": ErrorBody, "description": "export_unavailable: the build did not end, try again"},
    },
)
async def export_kern(document_id: UUID, request: Request, who: Account) -> Response:
    rows = await rows_to_export(request, who, document_id, read_document)
    exporter: KernExporter = request.app.state.kern_exporter
    headers = {
        "Content-Disposition": f'attachment; filename="kern-{document_id}-r{rows.document["revision"]}.ttl"',
        "Cache-Control": "private, no-store",
    }
    try:
        if rows.for_others:
            turtle = await exporter.build_for_others(rows)
            return Response(turtle, media_type=TURTLE, headers=headers)
        made = await exporter.export(rows)
    except ExportUnnamed:
        raise Refusal(
            409, "export_unnamed",
            "The document was frozen before its specifications or rules were named: the operators name them "
            "with python -m app.db.name_frozen. Its assessments and placements a draft copy names when it is "
            "frozen.",
        ) from None  # fmt: skip
    except ExportUnavailable:
        raise Refusal(
            503, "export_unavailable", "The export was not built in its time: try again.",
            {"Retry-After": str(RETRY_AFTER_S)},
        ) from None  # fmt: skip
    try:
        stream = await request.app.state.storage.open_stream(made.key)
    except ObjectNotFound:  # taken from the store since the exporter looked: the next request makes it anew
        raise Refusal(
            503, "export_unavailable", "The export is being made anew: try again.",
            {"Retry-After": str(RETRY_AFTER_S)},
        ) from None  # fmt: skip
    headers[VIOLATIONS_HEADER] = str(rows.document["violations"])
    if (versions := checked_under(rows.document)) is not None:
        headers[GRAPH_HEADER] = versions
    if stream.size is not None:
        headers["Content-Length"] = str(stream.size)
    return ObjectDownload(stream, media_type=TURTLE, headers=headers)
