"""The job ``batch.reckon`` (plan M4v B3): what reading a converted source of a batch will cost, reckoned
without the model (app/pipeline/reckon_ahead.py) and written at the source, where the release of the batch
reads it. No document is made. A source that went on without the job - cancelled, taken away, reckoned by
another - is left as it is."""

from typing import Any
from uuid import UUID

from app.db.batch_steps import Figures, reckoned_by, write_reckoning
from app.db.documents import DocumentError
from app.domain.batches import READS_IN_WINDOWS
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.llm.client import price_of
from app.pipeline.reckon_ahead import reckon_ahead, reckoned_for
from app.vocab.lookup import current_release

KIND = "batch.reckon"


def payload_of(batch_id: UUID, position: int) -> dict[str, Any]:
    return {"batch_id": str(batch_id), "position": position}


async def reckon_source(context: JobContext, job: Job) -> dict[str, Any]:
    batch_id, position = UUID(job.payload["batch_id"]), int(job.payload["position"])
    assert context.llm is not None  # noqa: S101 - every worker's context has the model layer's settings
    asked_at_once = context.settings.extract_concurrency
    async with context.pool.connection() as connection:
        found = await reckoned_by(connection, batch_id, position, job.id)
        # read before: vocabularies loaded meanwhile leave the figures behind, and they are reckoned anew
        holds_for = reckoned_for(context.llm, asked_at_once, await current_release(connection))
    if found is None:
        return {"written": False}
    conversion_id, sector, regions = found
    try:
        ahead = await reckon_ahead(
            context.pool,
            context.settings.ontology_dir,
            context.llm,
            conversion_id,
            sector,
            regions,
            at_once=asked_at_once,
        )
    except DocumentError as refused:
        raise PermanentError(refused.code or "unexpected", "no document can be made of the source") from None
    code = READS_IN_WINDOWS if ahead.reads_in_windows else None
    figures = Figures(
        conversion_id,
        ahead.expected,
        ahead.unfavourable,
        ahead.room,
        ahead.whole,
        price_of(context.llm),
        holds_for,
        code,
    )
    async with context.pool.connection() as connection, connection.transaction():
        await hold_lease(connection, job)
        written = await write_reckoning(connection, batch_id, position, job.id, figures)
    return {
        "written": written,
        "units": ahead.units,
        "prefix_tokens": ahead.prefix_tokens,
        "expected_tokens": ahead.expected,
        "unfavourable_tokens": ahead.unfavourable,
        "room_tokens": ahead.room,
        "whole_tokens": ahead.whole,
    }
