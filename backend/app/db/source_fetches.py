"""How the fetch of a listed entry stands (the job source.fetch_listed): the one waiting or running, why the
last one failed, and from when on the host may be asked again where it asked to wait."""

from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

import psycopg

from app.sources.polite import HOST_WAIT_S

# The latest fetch of the entry (index job_by_key), with the host it met at rest
_LAST = """
SELECT id, status, CASE WHEN status = 'failed' THEN error->>'code' END,
    CASE WHEN progress->>'code' = 'host_resting' THEN progress->'params'->>'host' END
FROM job WHERE unique_key = %s ORDER BY created_at DESC, id DESC LIMIT 1
"""
# The later time where both the entry's own host and the one its last fetch met rest: the way asks both.
# A host whose turn comes within what a job waits for it is not at rest
_RESTS = """
SELECT max(next_at) FROM host_throttle
WHERE host = ANY(%s) AND next_at > clock_timestamp() + make_interval(secs => %s)
"""


@dataclass(frozen=True)
class FetchState:
    job_id: UUID | None  # of the fetch waiting or running
    error_code: str | None  # why the last one failed, where none waits or runs
    rests_until: datetime | None  # when the host may be asked again; None: now


def fetch_key(source_id: UUID) -> str:
    """The key no two open fetches of a listed entry share."""
    return f"source.fetch:{source_id}"


async def fetch_state(connection: psycopg.AsyncConnection, source_id: UUID, url: str) -> FetchState:
    cursor = await connection.execute(_LAST, (fetch_key(source_id),))
    job_id, status, error_code, host = await cursor.fetchone() or (None, None, None, None)
    resting = await connection.execute(_RESTS, ([host or "", host_of(url)], HOST_WAIT_S))
    found = await resting.fetchone()
    return FetchState(
        job_id=job_id if status in ("queued", "running") else None,
        error_code=error_code,
        rests_until=found[0] if found else None,
    )


def host_of(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:  # brackets that close no IPv6 address: its fetch says so
        return ""
