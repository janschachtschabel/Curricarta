"""What a batch of sources may spend and spent (plan M4v B3): the cap its release named, in tokens weighed
as the account's budget counts them, less all that is booked and held under its jobs.

``left_of_cap`` is read by the reservation (app/usage/ledger.py), in its transaction and once it holds the
quota row of the account: every job of a batch is paid by the account that started it, so requests side by
side, whichever worker sends them, are counted one after the other. A job another account pays may spend
nothing of the batch: that lock would not hold it apart.
"""

from uuid import UUID

import psycopg

from app.pipeline.extraction import BATCH_KIND

# Of batch ``b``: its cap - none without a release - less what its jobs spent and hold
_LEFT_OF = """
SELECT CASE WHEN b.state IN ('running', 'held') THEN coalesce(b.cap_tokens, 0) ELSE 0 END
    - (SELECT coalesce(sum(u.charged_tokens), 0) FROM batch_job o JOIN llm_usage u ON u.job_id = o.job_id
        WHERE o.batch_id = b.id)
    - (SELECT coalesce(sum(r.charged_tokens), 0) FROM batch_job o JOIN usage_reservation r
        ON r.job_id = o.job_id WHERE o.batch_id = b.id)
"""
_LEFT = f"""{_LEFT_OF}, b.account_id = %(account)s
FROM batch_job j JOIN batch b ON b.id = j.batch_id WHERE j.job_id = %(job)s
"""
_LEFT_NOW = f"{_LEFT_OF} FROM batch b WHERE b.id = %s"
# Each source not at its end at its unfavourable figure, or what it spent where that is more; beside them the
# most room one of them holds
_PROPOSED = """
SELECT coalesce(sum(CASE WHEN i.state IN ('done', 'failed', 'skipped') THEN s.spent
        ELSE greatest(i.unfavourable_tokens, s.spent) END), 0)
    + coalesce(max(i.room_tokens) FILTER (WHERE i.state NOT IN ('done', 'failed', 'skipped')), 0)
FROM batch_item i CROSS JOIN LATERAL (
    SELECT coalesce(sum(u.charged_tokens), 0) AS spent
    FROM batch_job o JOIN llm_usage u ON u.job_id = o.job_id
    WHERE o.batch_id = i.batch_id AND o.position = i.position
) s WHERE i.batch_id = %s
"""
_IS_BATCH_S = "SELECT kind = %s FROM job WHERE id = %s"


async def left_of_cap(connection: psycopg.AsyncConnection, job_id: UUID, account_id: UUID) -> int | None:
    """What the batch the job works for may still spend, never below nothing; None where it is of no batch.
    Nothing without a release - no cap, or a batch cancelled or prepared anew -, and nothing for a batch's
    own kind of job no batch knows: its row went with the batch."""
    cursor = await connection.execute(_LEFT, {"job": job_id, "account": account_id})
    found = await cursor.fetchone()
    if found is not None:
        left, own = found
        return max(0, int(left)) if own else 0
    cursor = await connection.execute(_IS_BATCH_S, (BATCH_KIND, job_id))
    kind = await cursor.fetchone()
    return 0 if kind is not None and kind[0] else None


async def left_of_batch(connection: psycopg.AsyncConnection, batch_id: UUID) -> int:
    """What the batch may still spend; what the foresight of its beat reckons by (app/db/batch_steps.py)."""
    cursor = await connection.execute(_LEFT_NOW, (batch_id,))
    found = await cursor.fetchone()
    return 0 if found is None else max(0, int(found[0]))


async def proposed_cap(connection: psycopg.AsyncConnection, batch_id: UUID) -> int:
    """The cap under which each source of the batch is read to its end though it costs what was reckoned as
    unfavourable, with what the batch spent so far: a cap counts over its whole life. It means something only
    once each source has its figures."""
    cursor = await connection.execute(_PROPOSED, (batch_id,))
    found = await cursor.fetchone()
    return int(found[0]) if found else 0
