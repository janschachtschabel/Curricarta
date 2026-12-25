"""The start of a register entry's conversion (X0), one for the route that asks for it
(app/api/conversions.py) and for the beat of the batches (app/batches/beat.py): the same rights, the same
engine, the same limit.

It runs in the caller's transaction and holds the entry before it reads it: taken away, or its file taken
off, meanwhile (app/api/deleting.py), it is read as it is after. What it refuses comes as
``ConversionRefused`` with a code; the limit of a minute (CONVERSIONS_PER_MINUTE) as ``RateLimited``, which
passes. The entry's content is its readers' (app/api/source_content.py): that module's own refusals go on.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

import psycopg

from app.api.source_content import content_row
from app.conversion.base import EngineName
from app.conversion.job import BILLABLE, KIND, READS_SCANS, kind_of
from app.conversion.readers import ENDINGS, READS, readers
from app.core.auth import Principal
from app.core.ids import new_id
from app.core.logging import current_request_id
from app.core.settings import Settings
from app.db.accounts import record_audit
from app.db.conversions import conversion_for, lock_conversion, start_conversion
from app.db.deleting import hold_entry
from app.db.rate_limits import take
from app.jobs.queue import account_lane, enqueue
from app.usage.ledger import usage_of


class ConversionRefused(Exception):
    """No conversion of the entry's file is begun: ``no_entry``, ``no_file`` (it has none), ``not_pdf`` (of
    no type the engines asked of read), ``no_pages`` (the account has none left for an engine that counts
    them)."""

    def __init__(self, code: Literal["no_entry", "no_file", "not_pdf", "no_pages"], message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Begun:
    """The conversion asked for: the one there - waiting, running or done -, or one started now."""

    conversion_id: UUID
    source_file_id: UUID
    engine: str
    job_id: UUID | None  # of the one started now; None: it was there


async def begin_conversion(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    who: Principal,
    source_id: UUID,
    *,
    engine: EngineName | None = None,
    batch: UUID | None = None,
) -> Begun:
    """The conversion of the entry's file by ``engine`` - one the service offers -, or, where none is named,
    by the one there or the first whose pages ``who`` may spend; a failed one is started anew. The audit
    names the ``batch`` it is started for."""
    assert who.account_id is not None  # noqa: S101 - its callers refuse visitors
    if not await hold_entry(connection, source_id):
        raise ConversionRefused("no_entry", "No such register entry.")
    row = await content_row(connection, who, settings, source_id)
    if row["file_id"] is None:
        raise ConversionRefused("no_file", "The entry has no file yet.")
    file_id, mime = row["file_id"], row["mime"]
    reading = readers(settings.conversion_engine_list, mime, row["file_name"])
    if not reading or (engine is not None and engine not in reading):
        raise _not_read([engine] if engine else settings.conversion_engine_list)
    chosen = engine or await _engine_for(connection, reading, who.account_id, file_id)
    await lock_conversion(connection, file_id, chosen)
    there = await conversion_for(connection, file_id, chosen)
    if there is not None and there.status != "failed":
        return Begun(there.id, file_id, chosen, None)
    # its pages are booked when it is done (app/db/conversions.py); the job holds the file to the pages left
    # as it starts (app/conversion/job.py). An account without a quota may spend none
    if chosen in BILLABLE and (await usage_of(connection, who.account_id)).pages_left == 0:
        raise ConversionRefused("no_pages", "This account has no pages left for the converter.")
    # one limit for every engine's conversions, named by the first kind
    await take(connection, who.account_id, KIND, per_minute=settings.conversions_per_minute)
    conversion_id = there.id if there else new_id()
    job_id = await enqueue(
        connection,
        kind_of(chosen),
        account_lane(who.account_id),
        {"conversion_id": str(conversion_id), "mime": mime},
    )
    await start_conversion(
        connection,
        conversion_id,
        source_file_id=file_id,
        engine=chosen,
        account_id=who.account_id,
        job_id=job_id,
    )
    details = {"conversion": str(conversion_id), "job": str(job_id), "engine": chosen}
    await record_audit(
        connection,
        who.account_id,
        who.name,
        "source.convert",
        f"source:{source_id}",
        details | ({"batch": str(batch)} if batch else {}),
        current_request_id(),
    )
    return Begun(conversion_id, file_id, chosen, job_id)


_KINDS = {mime: ending[1:].upper() for mime, ending in ENDINGS.items()}  # PDF, DOCX, HTML


def _not_read(engines: Sequence[str]) -> ConversionRefused:
    kinds = [_KINDS[mime] for mime in ENDINGS if any(mime in READS[engine] for engine in engines)]
    return ConversionRefused(
        "not_pdf", f"Converted with {' or '.join(engines)} are {', '.join(kinds)} files; this is none."
    )


async def _engine_for(
    connection: psycopg.AsyncConnection, offered: list[str], account_id: UUID, file_id: UUID
) -> str:
    """The engine asked of where none is named, of those ``offered`` that read the file's type: that of a
    conversion of the file there and not failed - it costs nothing -, else the first offered whose pages
    the account may spend on, a free one's always, but one that failed on this file for this account's
    want of pages, or because it reads no scan and the file is one; else the first offered that could
    read it (and its refusal, no_pages)."""
    there = {engine: await conversion_for(connection, file_id, engine) for engine in offered}
    standing = [engine for engine, state in there.items() if state is not None and state.status != "failed"]
    if standing:
        return standing[0]
    left: int | None = None
    if any(engine in BILLABLE for engine in offered):
        left = (await usage_of(connection, account_id)).pages_left
    # asked again, an engine that reads no scan would fail on the scan again; Docling refused one too before
    # it read scans (3b-1): that says nothing of it now
    unread = {
        engine
        for engine, state in there.items()
        if state and state.error_code == "needs_ocr" and engine not in READS_SCANS
    }
    for engine in offered:
        failed = there[engine]
        wanting = failed is not None and failed.error_code == "no_pages" and failed.account_id == account_id
        if engine not in unread and (engine not in BILLABLE or (left != 0 and not wanting)):
            return engine
    return next((engine for engine in offered if engine not in unread), offered[0])
