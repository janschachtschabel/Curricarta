"""The sources of a batch that ended by the model and not by themselves (plan M4v B8): how many in a row, and
their way back to "prepared" once the batch is held for it (app/batches/spend.py ``note_end``).

``batch_item.by_model`` says it: "counted" of a source of the row, "put_back" of one that waits with its
document since the batch was held. The beat's transaction holds the batch's row, and so does a release.
"""

from uuid import UUID

import psycopg

from app.db.batch_state import Batch

# What a run says of a request without an answer: the names of pydantic-ai's errors, as app/pipeline/asking.py
# writes them (tests/batches/test_batch_whole.py meets the one of a provider that hangs)
_NO_ANSWER = ["ModelTimeoutError", "ModelRequestTimeout", "ModelConnectionError", "ModelAPIError"]
_COUNT = "UPDATE batch_item SET by_model = 'counted' WHERE batch_id = %s AND position = %s"
_IN_A_ROW = """
SELECT count(*), (SELECT held_code FROM batch WHERE id = %(batch)s) FROM batch_item
WHERE batch_id = %(batch)s AND by_model = 'counted'
"""
_ANEW = "UPDATE batch_item SET by_model = NULL WHERE batch_id = %s AND by_model = 'counted'"
_PUT_BACK = """
UPDATE batch_item SET state = 'prepared', code = NULL, by_model = 'put_back', changed_at = now()
WHERE batch_id = %s AND by_model = 'counted' AND state = 'failed' AND document_id IS NOT NULL
"""
# Each attempt of the source's job ended by a request that went out and that nobody answered. The run says
# what ended it: requests cut off by an error of the service's own are booked alike. Not one put back before:
# a source that hangs by itself, with a provider that answers the others, would hold its batch for good
_UNANSWERED = """
SELECT i.by_model IS NULL AND j.attempts > 0 AND j.attempts = (
    SELECT count(DISTINCT r.attempt) FROM extraction_run r
    WHERE r.job_id = j.id AND r.outcome = 'failed' AND r.result->>'failure' = ANY(%s) AND EXISTS (
        SELECT FROM llm_usage u WHERE u.job_id = j.id AND u.run_id = r.id AND u.unanswered_requests > 0
    )
) FROM batch_item i JOIN job j ON j.id = i.job_id WHERE i.batch_id = %s AND i.position = %s
"""


async def never_answered(connection: psycopg.AsyncConnection, batch: Batch, position: int) -> bool:
    """Whether no attempt to read the source, whose job is still named, was answered to its end."""
    cursor = await connection.execute(_UNANSWERED, (_NO_ANSWER, batch.id, position))
    found = await cursor.fetchone()
    return bool(found and found[0])


async def count_failed(
    connection: psycopg.AsyncConnection, batch: Batch, position: int
) -> tuple[int, str | None]:
    """Count the source as ended by the model: how many did in a row, and what the batch is held for."""
    await connection.execute(_COUNT, (batch.id, position))
    cursor = await connection.execute(_IN_A_ROW, {"batch": batch.id})
    found = await cursor.fetchone()
    assert found is not None  # noqa: S101 - an aggregate always has its row
    return int(found[0]), found[1]


async def count_anew(connection: psycopg.AsyncConnection, batch_id: UUID) -> None:
    """The model answered, or the batch was released: those that ended before are no part of a row."""
    await connection.execute(_ANEW, (batch_id,))


async def put_back(connection: psycopg.AsyncConnection, batch: Batch) -> None:
    """The sources of the row wait for the next release, each with its document. The batch says what for:
    their own codes would tell of sources that failed."""
    await connection.execute(_PUT_BACK, (batch.id,))
