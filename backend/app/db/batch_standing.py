"""How long a batch of sources has stood still, for the alarm on it (deploy/alerts): the metric beside the
counts of the sources (app/api/internal.py), read by every API replica alike."""

import psycopg

# A job runs while its worker renews the lease: that of a dead one says "running" until a living worker hands
# it back, and there may be none
_RUNS = "({0}.status = 'running' AND {0}.lease_expires_at > now())"
_OPEN = "i.state NOT IN ('done', 'failed', 'skipped')"
# A batch that may go on by itself and has a source that waits for nothing but its next step: not one whose
# host rests while its file is not there (as batch_state.py settles it), nor, before the release, one
# prepared. It moved when a source of it did, when the beat started a job for it, or when the last host's rest
# was over. One whose job runs does not stand, however long the job takes; ``j`` is the source's own or the
# conversion's it follows, ``h`` reads its document, whoever started them - of an open source alone:
# at the document of one that is over, others repair and check. Nor does one without a job while another
# batch's runs or waits: the places are taken (BATCH_JOBS_AT_ONCE), and its turn comes. A job nobody takes is
# no movement of the batch it is of: that is what the alarm is for
_STANDING = f"""
SELECT coalesce(max(extract(epoch FROM now() - s.moved)), 0)::float8 FROM (
    SELECT greatest(b.beat_at, max(i.changed_at),
        max(i.wait_until) FILTER (WHERE i.wait_until <= now())) AS moved
    FROM batch b JOIN batch_item i ON i.batch_id = b.id
        LEFT JOIN source f ON f.id = i.source_id
        LEFT JOIN conversion c ON c.id = i.conversion_id AND i.state = 'converting'
        LEFT JOIN job j ON j.id = coalesce(i.job_id, c.job_id) AND j.status IN ('queued', 'running')
        LEFT JOIN job h ON h.unique_key = 'extract.run:' || i.document_id
            AND h.status IN ('queued', 'running') AND {_OPEN}
    WHERE b.state IN ('preparing', 'running')
    GROUP BY b.id
    HAVING bool_or({_OPEN}
            AND NOT (b.state = 'preparing' AND i.state = 'prepared')
            AND NOT (i.state = 'waiting' AND f.file_id IS NULL AND coalesce(i.wait_until > now(), false)))
        AND NOT bool_or(coalesce({_RUNS.format("j")}, false) OR coalesce({_RUNS.format("h")}, false))
        AND (count(j.id) + count(h.id) > 0 OR NOT EXISTS (
            SELECT FROM batch_item o JOIN job r ON r.id = o.job_id
            WHERE o.job_id IS NOT NULL AND (r.status = 'queued' OR {_RUNS.format("r")})
        ))
) s
"""  # noqa: S608 - fixed parts


async def longest_standing(connection: psycopg.AsyncConnection) -> float:
    """Seconds since the last movement of the batch that has stood still the longest; 0: none does."""
    cursor = await connection.execute(_STANDING)
    found = await cursor.fetchone()
    return float(found[0]) if found else 0.0
