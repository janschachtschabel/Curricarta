"""The job embed.run (plan M3b D1), the interpretation's step that asks no language model: the vectors of what
is due of a document and of the concepts offered to it (app/db/embeddings.py), by the model EMBEDDING_MODELS
names. It runs where the model's libraries are installed (app/jobs/handlers.py).

A round is up to ``ROUND`` texts: read, embedded in a child process (app/embedding/child.py) while no
connection is held, and kept a part at a time, each in a transaction that holds the job's lease. What is kept
is due no more, so an attempt after one that broke goes on behind it, and the rounds end once nothing is due -
not once a count is reached: a text changed meanwhile is not kept and comes again as it reads now, one gone
does not. Two jobs at once may both reckon a concept they share; it is kept once.
"""

from itertools import batched
from typing import Final
from uuid import UUID

from app.db.documents import document_for_job
from app.db.embeddings import BATCH, due_count, due_texts, store_vectors
from app.embedding.base import MOZ, EmbedderModel
from app.embedding.child import embed_in_child as embed_in_child  # a test counts the rounds here
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.pipeline.extraction import document_in
from app.pipeline.interpretation import EMBED_KIND as EMBED_KIND
from app.pipeline.interpretation import enqueue_next, next_made, report_step, unlocked

ROUND: Final = BATCH
# Fewer than a round: whoever proposes, confirms or merges a concept waits for the lock store_vectors holds
KEPT_AT_ONCE: Final = 250


async def embed_document(context: JobContext, job: Job, *, model: EmbedderModel = MOZ) -> None:
    """The handler of embed.run, its payload ``{"document_id": …, "then_link": bool}``: the link follows
    where that is true (``enqueue_next``). Another ``model`` stands in for the pinned one in tests."""
    unlocked(context.settings)
    document_id = document_in(job.payload)
    async with context.pool.connection() as connection:
        if await next_made(connection, job) is not None:
            return
        if document_id is None or await document_for_job(connection, document_id) is None:
            raise PermanentError("document_gone", "the document to embed is gone")
    if context.settings.embeds:  # else the model was taken out since the job was made
        await _embed_due(context, job, document_id, model)
    async with context.pool.connection() as connection:
        await enqueue_next(connection, context.settings, job, document_id, EMBED_KIND)


async def _embed_due(context: JobContext, job: Job, document_id: UUID, model: EmbedderModel) -> None:
    async with context.pool.connection() as connection:
        total = await due_count(connection, model.name, model.version, document_id=document_id)
    done = 0
    while True:
        async with context.pool.connection() as connection:
            due = await due_texts(connection, model.name, model.version, document_id=document_id, limit=ROUND)
            if not due:
                return
            total = max(total, done + len(due))  # texts changed or added since they were counted
            await report_step(connection, job, done=done, total=total)
        vectors = await embed_in_child(context.settings, [text.text for text in due], model=model)
        rows = list(zip(due, vectors, strict=True))
        for batch in batched(rows, KEPT_AT_ONCE, strict=False):
            async with context.pool.connection() as connection, connection.transaction():
                await hold_lease(connection, job)
                await store_vectors(connection, model.name, model.version, model.dimensions, batch)
                done += len(batch)
                await report_step(connection, job, done=done, total=total)
