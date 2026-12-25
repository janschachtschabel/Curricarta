"""The hosts a batch of sources waits for (plan M4v B2): from when on one may be asked, and whether it serves
at all. A host with a limit serves a few files, asks to wait, and serves again: no source is lost to it,
however often it is refused. Only one that answered nobody between a source's refusals counts against it.

A host answered where a fetch of an entry on it ended with its file, or with what it said instead: an address
gone is an answer too.
"""

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

import psycopg

from app.db.source_fetches import fetch_key, fetch_state, host_of
from app.domain.batches import HOST_RESTING, LEAST_REST
from app.sources.fetch_job import KIND, LISTED_KIND

# How a fetch ends that the host answered (app/sources/fetch_job.py), beside "done"
_ANSWERED = (
    "download_refused",
    "unsupported_type",
    "archive_too_large",
    "file_too_large",
    "too_many_redirects",
    "bad_answer",
)
# A fetch of the host, whoever asked for it, ended at its rest a moment ago (index job_ended)
_MET_AT_REST = """
SELECT max(finished_at) + %(least)s FROM job
WHERE status = 'failed' AND finished_at > now() - %(least)s AND kind = %(kind)s
    AND progress->>'code' = 'host_resting' AND progress->'params'->>'host' = %(host)s
"""
# When the entry's fetch met a host at rest the time before the last
_REFUSED_BEFORE = """
SELECT finished_at FROM job WHERE unique_key = %s AND status = 'failed' AND error->>'code' = %s
ORDER BY created_at DESC, id DESC OFFSET 1 LIMIT 1
"""
# The addresses that may be of the hosts: which are is told by host_of (index job_ended)
_ANSWERS = """
SELECT s.url FROM job j
    JOIN source s ON s.id = CASE WHEN j.kind = ANY(%(kinds)s) THEN (j.payload->>'source_id')::uuid END
WHERE j.finished_at > %(since)s AND j.status IN ('done', 'failed', 'cancelled')
    AND (j.status = 'done' OR j.status = 'failed' AND j.error->>'code' = ANY(%(answered)s))
    AND EXISTS (SELECT FROM unnest(%(hosts)s::text[]) h WHERE strpos(lower(s.url), h) > 0)
"""
_GIVEN_UP = """
SELECT s.url, i.changed_at FROM batch_item i JOIN source s ON s.id = i.source_id
WHERE i.batch_id = %s AND i.state = 'failed' AND i.code = %s AND strpos(lower(s.url), %s) > 0
ORDER BY i.changed_at DESC
"""


async def rests_until(connection: psycopg.AsyncConnection, source_id: UUID, url: str) -> datetime | None:
    """From when on the source's host may be asked: where it said so, or a fetch from it was met by its rest
    less than LEAST_REST ago - the batch's own patience with a host that names no time. None: now."""
    cursor = await connection.execute(
        _MET_AT_REST, {"least": LEAST_REST, "kind": LISTED_KIND, "host": host_of(url)}
    )
    found = await cursor.fetchone()
    named = (await fetch_state(connection, source_id, url)).rests_until
    return max((time for time in (named, found and found[0]) if time), default=None)


async def served_meanwhile(
    connection: psycopg.AsyncConnection, source_id: UUID, hosts: Collection[str]
) -> bool:
    """Whether one of ``hosts`` answered anybody since the source's fetch was refused the time before this
    one; False for the first refusal."""
    cursor = await connection.execute(_REFUSED_BEFORE, (fetch_key(source_id), HOST_RESTING))
    before = await cursor.fetchone()
    return before is not None and await _answered(connection, hosts, before[0])


async def given_up(connection: psycopg.AsyncConnection, batch_id: UUID, url: str) -> bool:
    """Whether a source of the batch ended at the rests of this address's host, which answered nobody since:
    the others need not be refused as often one after another."""
    host = host_of(url)
    cursor = await connection.execute(_GIVEN_UP, (batch_id, HOST_RESTING, host))
    ended = [at for other, at in await cursor.fetchall() if host_of(other) == host]
    return bool(ended) and not await _answered(connection, (host,), ended[0])


async def _answered(connection: psycopg.AsyncConnection, hosts: Collection[str], since: datetime) -> bool:
    values = {
        "kinds": [KIND, LISTED_KIND],
        "since": since,
        "answered": list(_ANSWERED),
        "hosts": [host for host in hosts if host],
    }
    cursor = await connection.execute(_ANSWERS, values)
    return any(host_of(url) in hosts for (url,) in await cursor.fetchall())
