"""The start of a document's extraction, one for the routes that ask for it (app/api/documents.py) and for
the beat of the batches (app/batches/beat.py): the same rights, the same admission, the same key.

It runs in the caller's transaction, so a refusal takes a document made for it back too. What it refuses for
good comes with a ``code``: ``DocumentError`` where no document can be made, ``ExtractionRefused`` where one
is extracted no more. ``BeingExtracted`` and ``OpenJob`` name what waits or runs already, looked for once
the admission's lock is held, and also where it refuses: following that asks for nothing. The admission's
own - ``NoBudget``, ``TooManyJobs``, ``RateLimited`` - are app/usage/admission.py's. The entry's content is
its readers' (app/api/source_content.py): that module's own refusals go on.
"""

from collections.abc import Sequence
from typing import Literal
from uuid import UUID

import psycopg

from app.api.document_access import readable_content, reader
from app.core.auth import Principal
from app.core.logging import current_request_id
from app.core.settings import Settings
from app.db.accounts import record_audit
from app.db.documents import Document, create_document, documents_made_of
from app.db.editing import frozen
from app.db.nodes import lock_tree
from app.jobs.queue import OpenJob, account_lane, enqueue, open_job, open_jobs
from app.pipeline.extraction import KIND, unique_key
from app.usage.admission import MODEL_JOB_KINDS, Look, admit_beside


class ExtractionRefused(Exception):
    """The document is not extracted: ``not_owner`` (its owner is charged for it), ``frozen``,
    ``not_extractable`` (a draft copy, an import)."""

    def __init__(self, code: Literal["not_owner", "frozen", "not_extractable"], message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class BeingExtracted(Exception):
    """The account's document of the conversion asked whose extraction waits or runs."""

    def __init__(self, document: Document, job_id: UUID) -> None:
        super().__init__(f"document {document.id} is being extracted")
        self.document = document
        self.job_id = job_id


async def begin_document(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    who: Principal,
    *,
    source_id: UUID,
    conversion_id: UUID,
    sector: str,
    regions: Sequence[str],
    kind: str = KIND,
    batch: UUID | None = None,
) -> tuple[Document, UUID]:
    """A document of ``who``'s made of the entry's finished conversion, and the job of ``kind`` that extracts
    it. The audit names the ``batch`` it is made for."""
    assert who.account_id is not None  # noqa: S101 - its callers refuse visitors
    owner = who.account_id
    document = await create_document(
        connection,
        reader(who, settings),
        third_party_content=settings.third_party_markdown != "hidden",
        source_id=source_id,
        conversion_id=conversion_id,
        sector=sector,
        regions=regions,
    )

    async def look() -> None:
        await _being_extracted(connection, owner, source_id, conversion_id)

    await _admit(connection, settings, owner, look)
    job_id = await enqueue_on(connection, document, kind)
    details = {"source": str(source_id), "conversion": str(conversion_id), "job": str(job_id)}
    await _audit(connection, who, "document.create", document, details, batch)
    return document, job_id


async def begin_extraction(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    who: Principal,
    document: Document,
    *,
    kind: str = KIND,
    batch: UUID | None = None,
) -> UUID:
    """The job of ``kind`` that extracts ``document`` - ``who``'s own, as they may edit it - on from the last
    stage done (plan M1 6.6). OpenJob where one waits or runs."""
    if document.owner_id != who.account_id:
        raise ExtractionRefused("not_owner", "Only the document's owner starts its extraction.")
    await lock_tree(connection, document.id)  # an edit's look and write see no job begun between
    await follow_open(connection, document)  # following the one waiting or running reads no content
    await extractable(connection, document)
    await readable_content(connection, who, settings, document)
    await _admit(connection, settings, document.owner_id, lambda: follow_open(connection, document))
    job_id = await enqueue_on(connection, document, kind)
    await _audit(connection, who, "extraction.start", document, {"job": str(job_id)}, batch)
    return job_id


async def extractable(connection: psycopg.AsyncConnection, document: Document) -> None:
    """Neither a frozen document - read under the tree's lock, which a freeze takes - nor a draft copy,
    which holds what the extraction read of the frozen one, nor an import, which holds its MEM plan's
    tree (app/api/mem.py), is extracted or repaired (plan M1 9.6, M2 E1)."""
    if await frozen(connection, document.id):
        raise ExtractionRefused("frozen", "The document is frozen: its draft copy takes changes.")
    if document.copy_of is not None:
        raise ExtractionRefused(
            "not_extractable", "A draft copy holds what the extraction read: edit and check it."
        )
    if document.mem_iri is not None:
        raise ExtractionRefused(
            "not_extractable", "An imported document holds its plan's tree: edit and check it."
        )


async def follow_open(connection: psycopg.AsyncConnection, document: Document) -> None:
    """OpenJob where an extraction, a repair or a check of the document waits or runs."""
    if (open_id := await open_job(connection, unique_key(document.id))) is not None:
        raise OpenJob(open_id)


async def enqueue_on(connection: psycopg.AsyncConnection, document: Document, kind: str) -> UUID:
    """The document's job of ``kind``, in its owner's lane, one at a time."""
    return await enqueue(
        connection,
        kind,
        account_lane(document.owner_id),
        {"document_id": str(document.id)},
        unique_key=unique_key(document.id),
    )


async def _being_extracted(
    connection: psycopg.AsyncConnection, owner: UUID, source_id: UUID, conversion_id: UUID
) -> None:
    # an import from MEM-Schule is no extraction, whatever its job (app/api/mem.py)
    made = [
        document
        for document in await documents_made_of(connection, owner, source_id, conversion_id)
        if document.mem_iri is None
    ]
    found = await open_jobs(connection, [unique_key(document.id) for document in made])
    for document in made:
        if (job_id := found.get(unique_key(document.id))) is not None:
            raise BeingExtracted(document, job_id)


async def _admit(
    connection: psycopg.AsyncConnection, settings: Settings, account_id: UUID, look: Look
) -> None:
    await admit_beside(
        connection,
        account_id,
        look,
        kinds=MODEL_JOB_KINDS,
        max_in_flight=settings.max_jobs_in_flight,
        starts_per_minute=settings.model_starts_per_minute,
    )


async def _audit(
    connection: psycopg.AsyncConnection,
    who: Principal,
    action: str,
    document: Document,
    details: dict[str, str],
    batch: UUID | None,
) -> None:
    await record_audit(
        connection,
        who.account_id,
        who.name,
        action,
        f"document:{document.id}",
        details | ({"batch": str(batch)} if batch else {}),
        current_request_id(),
    )
