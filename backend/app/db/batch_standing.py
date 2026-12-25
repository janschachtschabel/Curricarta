"""How long a batch of sources has stood still, for the alarm on it (deploy/alerts): the metric beside the
counts of the sources (app/api/internal.py), read by every API replica alike."""

import psycopg

# A batch that may go on by itself and has a source that waits for nothing but its next step: not one whose
# host rests while its file is not there (as batch_state.py settles it), nor, before the release, one
# prepared. It moved when a source of it did, when the beat started a job for it, or when the last host's rest
# was over. One whose job runs does not stand, however long the job takes; nor does one without a job of its
# own while another batch's runs: the places are taken (BATCH_JOBS_AT_ONCE), and its turn comes. A job nobody
# takes is no movement: that is what the alarm is for
_STANDING = """
SELECT coalesce(max(extract(epoch FROM now() - s.moved)), 0)::float8 FROM (
    SELECT greatest(b.beat_at, max(i.changed_at),
        max(i.wait_until) FILTER (WHERE i.wait_until <= now())) AS moved
    FROM batch b JOIN batch_item i ON i.batch_id = b.id
        LEFT JOIN source f ON f.id = i.source_id
        LEFT JOIN job j ON j.id = i.job_id AND j.status IN ('queued', 'running')
    WHERE b.state IN ('preparing', 'running')
    GROUP BY b.id
    HAVING bool_or(i.state NOT IN ('done', 'failed', 'skipped')
            AND NOT (b.state = 'preparing' AND i.state = 'prepared')
            AND NOT (i.state = 'waiting' AND f.file_id IS NULL AND coalesce(i.wait_until > now(), false)))
        AND NOT bool_or(j.status IS NOT DISTINCT FROM 'running')
        AND (count(j.id) > 0 OR NOT EXISTS (
            SELECT FROM batch_item o JOIN job r ON r.id = o.job_id WHERE r.status = 'running'
        ))
) s
"""


async def longest_standing(connection: psycopg.AsyncConnection) -> float:
    """Seconds since the last movement of the batch that has stood still the longest; 0: none does."""
    cursor = await connection.execute(_STANDING)
    found = await cursor.fetchone()
    return float(found[0]) if found else 0.0
