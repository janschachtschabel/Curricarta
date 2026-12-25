"""The job source.fetch: a register entry's URL fetched, its file stored, the entry acquired.

A server that refuses (4xx) or asks to slow down (429), an address inside the network, a file too
large, a redirect loop, an answer no attempt can use or a file of no type a conversion reads end
the job (PermanentError, with a code the interface words); a server away for a moment, a broken
transfer or a timeout are tried again by the queue. The entry's register status says what was
found: unreachable, reachable (it answered, its file is of no use here), or acquired. The file is
named by the last address of the chain, or by the first.

The job source.fetch_listed does the same for an entry of no account - a seed's candidate an editor
has fetched - with each address of the chain through the gate (app/sources/polite.py): robots.txt
and the host's turn. What robots.txt forbids ends the job (``robots_forbidden``). A host that asks to
wait (429, 503), or gives no turn soon, ends it at once too (``host_resting``, the host in the job's
progress): it may ask for a day, and the queue would try three times within a minute. Such an entry
stays as it was, as the check has it. A kind of its own, so that a worker of an older image, which
knows no gate, never takes it.
"""

import asyncio
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID

import httpx2

from app.core.auth import visible_only
from app.db.sources import StoredFile, fetch_target, record_fetch, set_register_status
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, report_progress
from app.sources.archives import ArchiveTooLarge, ArchiveUnreadable
from app.sources.filetype import MAX_NAME_SIGNS, UnsupportedType, answer_name, examine, stored_name
from app.sources.polite import ASKED_TO_WAIT, Gate, HostRests, NotToBeAsked, RobotsForbid, Sleep
from app.sources.url_fetch import (
    BadAnswer,
    DownloadError,
    Fetched,
    FileTooLarge,
    HostNotResolved,
    TooManyRedirects,
    UrlNotAllowed,
    fetch,
    filename_from_url,
)

KIND = "source.fetch"
LISTED_KIND = "source.fetch_listed"
MIB = 2**20
MAX_TITLE_SIGNS = 500


async def fetch_source(
    context: JobContext, job: Job, *, transport: httpx2.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    """Fetch the entry ``job.payload["source_id"]`` names; ``transport`` is the network (tests)."""
    return await _fetch_entry(context, job, transport, None)


async def fetch_listed(
    context: JobContext,
    job: Job,
    *,
    transport: httpx2.AsyncBaseTransport | None = None,
    sleep: Sleep = asyncio.sleep,
) -> dict[str, Any]:
    """``fetch_source`` through the gate; ``sleep`` is the wait for a host's turn (tests)."""
    return await _fetch_entry(context, job, transport, Gate(context, transport, sleep))


async def _fetch_entry(
    context: JobContext, job: Job, transport: httpx2.AsyncBaseTransport | None, gate: Gate | None
) -> dict[str, Any]:
    source_id = UUID(str(job.payload["source_id"]))
    async with context.pool.connection() as connection:
        target = await fetch_target(connection, source_id)
    if target is None or target.url is None:
        raise PermanentError("source_missing", "The register entry has no address to fetch.")
    if target.stored is not None:  # a run again after the entry got its file: nothing to fetch
        return _result(source_id, target.stored)
    fetched = await _fetched(context, job, source_id, target.url, transport, gate)
    name = filename_from_url(fetched.chain[-1]) or filename_from_url(target.url) or ""
    try:
        detected, digest = await asyncio.to_thread(
            examine,
            answer_name(name, fetched.content_type, filename_from_url(target.url) or ""),
            fetched.content,
        )
    except (UnsupportedType, ArchiveUnreadable):
        await _note(context, source_id, "reachable")
        raise PermanentError("unsupported_type", "The file is of no type a conversion reads.") from None
    except ArchiveTooLarge:
        await _note(context, source_id, "reachable")
        raise PermanentError(
            "archive_too_large", "The archive expands beyond what a document holds."
        ) from None
    file_name = stored_name(name, detected)
    stored = StoredFile(
        sha256=digest, size=len(fetched.content), mime=detected.mime, storage_key=f"sources/{digest.hex()}"
    )
    if not await context.storage.exists(stored.storage_key):
        await context.storage.put(stored.storage_key, fetched.content)
    async with context.pool.connection() as connection:
        await record_fetch(
            connection,
            source_id=source_id,
            account_id=target.owner_id,
            stored=stored,
            file_name=file_name,
            received_name=visible_only(name)[:MAX_NAME_SIGNS],
            chain=fetched.chain,
            # the stem trimmed, as an upload's ("Lehrplan .pdf"); should nothing be left, the name
            title=PurePosixPath(file_name).stem[:MAX_TITLE_SIGNS].strip() or file_name[:MAX_TITLE_SIGNS],
        )
    # the sweep may have taken the object of a file taken away meanwhile; once the row stands it takes it
    # no more (app/db/sources.py file_row): stored again, where it is gone
    if not await context.storage.exists(stored.storage_key):
        await context.storage.put(stored.storage_key, fetched.content)
    return _result(source_id, stored)


def _result(source_id: UUID, stored: StoredFile) -> dict[str, Any]:
    return {"source_id": str(source_id), "sha256": stored.sha256.hex(), "size": stored.size}


async def _fetched(
    context: JobContext,
    job: Job,
    source_id: UUID,
    url: str,
    transport: httpx2.AsyncBaseTransport | None,
    gate: Gate | None,
) -> Fetched:
    """The file at ``url``, or PermanentError for a failure another attempt would meet again,
    the entry's status noting what was found; any other DownloadError - and a name the resolver
    did not answer for, which is not one that does not exist - is tried again, and at the
    last attempt leaves the entry unreachable."""
    last_attempt = job.attempts >= job.max_attempts
    try:
        return await fetch(
            url,
            max_bytes=context.settings.max_upload_mb * MIB,
            transport=transport,
            user_agent=context.settings.fetch_user_agent,
            before_hop=gate.hop if gate else None,
        )
    except RobotsForbid:
        await _note(context, source_id, "unreachable")
        raise PermanentError("robots_forbidden", "The host's robots.txt forbids the address.") from None
    except NotToBeAsked:
        await _note(context, source_id, "unreachable")
        raise PermanentError("url_not_allowed", "The way leads to a host that is not asked.") from None
    except HostRests as resting:
        raise await _host_rests(context, job, resting.resting) from None
    except UrlNotAllowed as error:
        if isinstance(error, HostNotResolved) and error.transient:  # the resolver's bad moment
            if last_attempt:
                await _note(context, source_id, "unreachable")
            raise DownloadError("the host's name did not resolve for now") from None
        await _note(context, source_id, "unreachable")
        raise PermanentError("url_not_allowed", str(error)) from None
    except FileTooLarge as error:
        await _note(context, source_id, "reachable")
        raise PermanentError("file_too_large", str(error)) from None
    except TooManyRedirects as error:
        await _note(context, source_id, "reachable")
        raise PermanentError("too_many_redirects", str(error)) from None
    except BadAnswer as error:
        await _note(context, source_id, "reachable")
        raise PermanentError("bad_answer", str(error)) from None
    except DownloadError as error:
        if gate is not None and error.status in ASKED_TO_WAIT:
            await gate.hold(gate.host_asked, error.retry_after)
            raise await _host_rests(context, job, gate.host_asked) from None
        if error.status == 429:  # another attempt within seconds would only press the server
            await _note(context, source_id, "reachable")
            raise PermanentError("download_throttled", str(error)) from None
        if error.status is not None and 400 <= error.status < 500:
            await _note(context, source_id, "unreachable")
            raise PermanentError("download_refused", str(error)) from None
        if last_attempt:  # the queue fails the job: the entry must not stay unchecked
            await _note(context, source_id, "unreachable")
        raise  # away for a moment: another attempt


async def _host_rests(context: JobContext, job: Job, host: str) -> PermanentError:
    """The job's end where ``host`` is not to be asked now, the host kept in its progress: who asks
    from when on it may be asked again (app/db/source_fetches.py) needs the one that rests, and a
    redirect may have led to another than the entry's."""
    async with context.pool.connection() as connection:
        await report_progress(connection, job, "host_resting", {"host": host})
    return PermanentError("host_resting", "The host is not to be asked now.")


async def _note(context: JobContext, source_id: UUID, status: str) -> None:
    async with context.pool.connection() as connection:
        await set_register_status(connection, source_id, status)
