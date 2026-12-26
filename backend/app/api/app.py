"""The ASGI application: routers and middlewares, built from the settings."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

from fastapi import FastAPI

from app import __version__
from app.api import (
    accounts,
    alignment_decisions,
    alignments,
    assessments,
    batches,
    concept_decisions,
    concept_proposals,
    concepts,
    concepts_export,
    conversions,
    coverage,
    deleting,
    document_blocks,
    document_check,
    document_findings,
    document_meta,
    document_page,
    document_tree,
    documents,
    exports,
    facets,
    freeze,
    internal,
    interpretation,
    interpretation_links,
    interpretation_next,
    interpretation_rows,
    jobs,
    kern_export,
    lexicon_review,
    lexicon_terms,
    mem,
    node_editing,
    occupations,
    placements,
    profiles,
    publication,
    review,
    rules,
    search,
    settling,
    source_checks,
    source_fetch,
    source_register,
    sources,
    specifications,
    statement_editing,
    system,
    usage,
    values,
    works,
)
from app.api.body_limit import JSON_BODY_LIMIT, MIB, BodyLimit
from app.api.errors import ERROR_RESPONSES, install_error_handlers
from app.api.request_log import RequestLog
from app.api.security_headers import SecurityHeaders
from app.conversion.job import DOCLING_KIND
from app.core.settings import Settings
from app.core.storage import open_storage
from app.core.storage_async import AsyncStorage
from app.db.migrate import load_migrations
from app.db.pool import create_pool
from app.exports.kern_export import KernExporter
from app.exports.mem_export import MemExporter
from app.jobs.context import JobContext
from app.jobs.handlers import make_handlers
from app.llm.settings import LLMSettings
from app.pipeline.interpretation import EMBED_KIND

SUMMARY = "Curricula captured after Curriculum-Kern 1.0, docked to competence and level schemes, linked."
DESCRIPTION = """\
Curricula of every education sector - school, early childhood, vocational, higher and adult
education - are extracted from documents or entered in forms, following the Curriculum-Kern 1.0
ontology. Their parts are docked to competence dimensions, level systems and authority files,
and linked into a knowledge map.

Probes and metrics (`/health`, `/ready`, `/metrics`) answer on the internal port only and are
not part of this specification.
"""
# Every tag an operation uses is declared here with a description (tests/api/test_openapi.py)
TAGS = [
    {"name": "system", "description": "Facts about the running service."},
    {"name": "accounts", "description": "Accounts, roles and API tokens; managed by admins."},
    {"name": "usage", "description": "What an account may spend on the language model, and has spent."},
    {"name": "jobs", "description": "Fetching, converting, extracting run as jobs: their state, a cancel."},
    {"name": "sources", "description": "The register of curriculum documents: uploads and their files."},
    {"name": "batches", "description": "Sources read together: prepared, released with a cap, read."},
    {"name": "conversions", "description": "A register file converted into named blocks (X0), page by page."},
    {"name": "documents", "description": "Documents of a conversion and their extraction, one at a time."},
    {"name": "interpretation", "description": "What the model read of a document's statements, reviewed."},
    {"name": "concepts", "description": "What documents speak of: concepts looked up, proposed, decided on."},
    {"name": "alignments", "description": "Concepts linked to Wikidata, GND and ESCO: run, decided on."},
    {"name": "map", "description": "What the map tells of all published curricula: which are held here."},
    {"name": "profiles", "description": "A sector's profile as the editor offers it: its form and values."},
    {"name": "lexicon", "description": "The editors' review of the research cues: a sample, the decisions."},
]


def job_kinds() -> frozenset[str]:
    """Every kind a worker may run, the label values of the queue's gauges: Docling's conversions and
    the embedding too, which workers of the converter's image run and this image, without their
    libraries, knows no handler for.
    The handlers are only bound to the context, never run, so none is needed here."""
    return frozenset({*make_handlers(cast(JobContext, None)), DOCLING_KIND, EMBED_KIND})


# what an unset OPENAI_MODEL and LLM_MAX_OUTPUT_TOKENS give
DEFAULT_MODEL: str = LLMSettings.model_fields["openai_model"].default
DEFAULT_OUTPUT_CAP: int = LLMSettings.model_fields["llm_max_output_tokens"].default


def create_app(
    settings: Settings, *, model: str = DEFAULT_MODEL, output_cap: int = DEFAULT_OUTPUT_CAP
) -> FastAPI:
    """The API; ``model`` the one the workers ask (OPENAI_MODEL), ``output_cap`` the cap on its answer they
    send (LLM_MAX_OUTPUT_TOKENS): a repair's offer and start leave out what a repair under it would not ask,
    those of the choice among authority entries the cases the model was asked about."""
    if settings.api_key_pepper is None:
        raise ValueError("API_KEY_PEPPER is required for the API: API keys are checked against it")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Without its store the API does not start (StorageNotConfigured names the setting): an
        # upload failing later would cost the caller the file. Opening may ask the service
        # (S3's head_bucket), so it runs in a thread
        app.state.storage = AsyncStorage(await asyncio.to_thread(open_storage, settings))
        app.state.mem_exporter = MemExporter(app.state.storage, settings)  # its kept exports, its checks
        app.state.kern_exporter = KernExporter(app.state.storage, settings)  # its kept exports, its builds
        # the uploads this process takes at once: each spools its file to /tmp (app/api/sources.py)
        app.state.upload_slots = asyncio.Semaphore(settings.max_concurrent_uploads)
        # each may start a child process (app/api/occupations.py)
        app.state.occupation_comparisons = asyncio.Semaphore(occupations.COMPARISONS_AT_ONCE)
        # Opened without waiting: the process starts and answers /health while the database
        # is away; /ready says so
        pool = create_pool(settings, name="curricarta-api", statement_timeout=True)
        await pool.open(wait=False)
        app.state.pool = pool
        try:
            yield
        finally:
            await pool.close()

    app = FastAPI(
        lifespan=lifespan,
        title=system.SERVICE_NAME,
        summary=SUMMARY,
        description=DESCRIPTION,
        version=__version__,
        openapi_tags=TAGS,
        responses=ERROR_RESPONSES,
        # FastAPI's /docs and /redoc load scripts, styles and fonts from third-party hosts into
        # the visitor's browser; the spec stays at /openapi.json
        docs_url=None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.model = model
    app.state.output_cap = output_cap
    app.state.expected_migrations = frozenset(migration.version for migration in load_migrations())
    app.state.job_kinds = job_kinds()
    app.state.queue_read_at = None  # when /metrics last read the queue (app/api/internal.py)
    install_error_handlers(app)
    app.include_router(internal.router)
    app.include_router(system.router)
    app.include_router(accounts.router)
    app.include_router(usage.router)
    app.include_router(jobs.router)
    app.include_router(sources.router)
    app.include_router(source_register.router)
    app.include_router(source_checks.router)
    app.include_router(source_fetch.router)
    app.include_router(batches.router)
    app.include_router(mem.router)
    app.include_router(exports.router)
    app.include_router(kern_export.router)
    app.include_router(concepts_export.router)
    app.include_router(conversions.router)
    app.include_router(document_page.router)  # before documents: /documents/page is no document's id
    app.include_router(settling.router)  # as /documents/settling is none
    app.include_router(documents.router)
    app.include_router(document_findings.router)
    app.include_router(document_check.router)
    app.include_router(document_tree.router)
    app.include_router(document_blocks.router)
    app.include_router(node_editing.router)
    app.include_router(statement_editing.router)
    app.include_router(values.router)
    app.include_router(specifications.router)
    app.include_router(assessments.router)
    app.include_router(review.router)
    app.include_router(document_meta.router)
    app.include_router(facets.router)
    app.include_router(coverage.router)
    app.include_router(freeze.router)
    app.include_router(publication.router)
    app.include_router(works.router)
    app.include_router(deleting.router)
    app.include_router(interpretation.router)
    app.include_router(interpretation_next.router)
    app.include_router(interpretation_rows.router)
    app.include_router(interpretation_links.router)
    app.include_router(occupations.router)
    app.include_router(concept_proposals.router)  # before concepts: /concepts/review is no concept's id
    app.include_router(concept_decisions.router)
    app.include_router(concepts.router)
    app.include_router(alignments.router)
    app.include_router(alignment_decisions.router)
    app.include_router(profiles.router)
    app.include_router(lexicon_review.router)
    app.include_router(lexicon_terms.router)
    app.include_router(rules.router)
    app.include_router(search.router)
    app.include_router(placements.router)
    app.add_middleware(internal.InternalOnly, port=settings.internal_port)
    # an upload takes a file and the form around it; every other body is JSON
    upload_limit = (settings.max_upload_mb + 1) * MIB
    app.add_middleware(
        BodyLimit, default=JSON_BODY_LIMIT, limits={("POST", sources.UPLOAD_PATH): upload_limit}
    )
    # Added after InternalOnly, so it runs before: every answer, the refused internal ones too, is
    # named and logged
    app.add_middleware(RequestLog, routes=app.routes)
    # Added last, so it runs first: the 500 the request log answers itself carries the headers too
    app.add_middleware(SecurityHeaders)
    return app
