"""The job kinds the worker runs, each with its handler bound to the job context; the pipeline
stages register in ``make_handlers`` (M1).

Docling's conversions are a kind of their own (app/conversion/job.py), known only where Docling is
installed - the converter's image -, so a worker of the API's image never claims one; one that takes
them does not start without Docling's models (``check_models``): every conversion would fail. The
embedding (app/embedding/job.py) likewise is a kind only where its model's libraries are installed, and a
worker that takes it does not start without that model's files where EMBEDDING_MODELS names it.
"""

from collections.abc import Collection, Mapping, Sequence
from functools import partial
from importlib.util import find_spec
from pathlib import Path

from app.conversion.models import MODEL_FILES, MODELS_DIR, ModelFile, differing, missing
from app.embedding.models import EMBEDDING_FILES
from app.jobs.context import JobContext
from app.jobs.worker import Beat, Handler


class UnknownJobKind(ValueError):
    """WORKER_KINDS names a kind no handler has."""


class ModelsMissing(RuntimeError):
    """The worker takes Docling's conversions or the embedding, and its models are not in their folder."""


def beat_for(context: JobContext, handlers: Collection[str]) -> Beat | None:
    """The beat of the batches (app/batches/beat.py) for a worker that takes ``handlers``: only for one that
    reads their sources, so that no worker starts what none of its image takes."""
    from app.batches.beat import beat
    from app.pipeline.extraction import BATCH_KIND

    if BATCH_KIND not in handlers or context.llm is None:
        return None
    return partial(beat, context.pool, context.settings, context.llm)


def make_handlers(context: JobContext) -> dict[str, Handler]:
    from app.batches import reckon_job
    from app.conversion import job as convert_job
    from app.embedding import base as embedding
    from app.embedding import job as embed_job
    from app.pipeline import alignment, n1_decompose, n1_link, n2_choose, x5_check, x6_repair
    from app.pipeline import run as extract_run
    from app.pipeline.extraction import BATCH_KIND
    from app.pipeline.interpretation import LINK_KIND, RUN_KIND
    from app.sources import check_job, fetch_job
    from app.sources.mem import catalog as mem_catalog
    from app.sources.mem import import_job as mem_import

    handlers: dict[str, Handler] = {
        fetch_job.KIND: partial(fetch_job.fetch_source, context),
        fetch_job.LISTED_KIND: partial(fetch_job.fetch_listed, context),
        check_job.KIND: partial(check_job.check_sources, context),
        mem_catalog.KIND: partial(mem_catalog.read_catalog, context),
        mem_import.KIND: partial(mem_import.import_document, context),
        convert_job.KIND: partial(convert_job.convert_source, context),
        extract_run.KIND: partial(extract_run.extract_document, context),
        BATCH_KIND: partial(extract_run.extract_document, context),
        reckon_job.KIND: partial(reckon_job.reckon_source, context),
        x6_repair.REPAIR_KIND: partial(x6_repair.repair_document, context),
        x5_check.CHECK_KIND: partial(x5_check.check_document, context),
        RUN_KIND: partial(n1_decompose.interpret_document, context),
        LINK_KIND: partial(n1_link.link_document, context),
        alignment.ALIGN_KIND: partial(alignment.align_concepts, context),
        alignment.CHOOSE_KIND: partial(n2_choose.choose_entries, context),
    }
    if find_spec("docling") is not None:  # found, not imported: the child that converts imports it
        handlers[convert_job.DOCLING_KIND] = partial(convert_job.convert_source, context)
    if embedding.installed():
        handlers[embed_job.EMBED_KIND] = partial(embed_job.embed_document, context)
    return handlers


def select_handlers(handlers: Mapping[str, Handler], kinds: Collection[str]) -> dict[str, Handler]:
    """The handlers of ``kinds``, or all of them for none. A kind without a handler stops the start:
    a typo would leave a pod idle that looks busy in the deployment."""
    if not kinds:
        return dict(handlers)
    unknown = sorted(set(kinds) - set(handlers))
    if unknown:
        raise UnknownJobKind(f"WORKER_KINDS names kinds no handler has: {', '.join(unknown)}")
    return {kind: handler for kind, handler in handlers.items() if kind in kinds}


def handlers_for(
    context: JobContext, kinds: Collection[str], models: Path = MODELS_DIR
) -> dict[str, Handler]:
    """The handlers a worker starts with: those of ``kinds`` (all for none), their models there.
    UnknownJobKind or ModelsMissing stop its start. It may take seconds: the embedding model's files are
    read whole."""
    from app.embedding.job import EMBED_KIND

    handlers = select_handlers(make_handlers(context), kinds)
    needed = EMBEDDING_FILES if EMBED_KIND in handlers and context.settings.embeds else ()
    check_models(handlers, models, embedding_files=needed)
    return handlers


def check_models(
    handlers: Mapping[str, Handler],
    directory: Path = MODELS_DIR,
    *,
    files: Sequence[ModelFile] = MODEL_FILES,
    embedding_files: Sequence[ModelFile] = EMBEDDING_FILES,
) -> None:
    """ModelsMissing where the worker takes Docling's conversions and a model file is missing from
    ``directory`` or of another size; their hashes the fetch checks (app/conversion/fetch_models.py). So
    where it embeds and one of ``embedding_files`` is not as pinned - by its hash too: another revision's may
    have the same size, and its vectors would be kept as this version's."""
    from app.conversion.job import DOCLING_KIND
    from app.embedding.job import EMBED_KIND

    if EMBED_KIND in handlers:
        amiss = differing(directory, embedding_files)
        if amiss:
            raise ModelsMissing(
                f"the embedding model's files {', '.join(amiss)} are not in {directory} as pinned: "
                f"fetch them once with python -m app.embedding.fetch_models {directory}"
            )
    if DOCLING_KIND not in handlers:
        return
    gone = missing(directory, files)
    if gone:
        raise ModelsMissing(
            f"{len(gone)} of {len(files)} of Docling's model files are missing from {directory}: "
            f"fetch them once with python -m app.conversion.fetch_models {directory}"
        )
