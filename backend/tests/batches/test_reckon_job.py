"""The job batch.reckon (app/batches/reckon_job.py): the figures at the source, for whoever still waits for
them; no model is asked - the context has none."""

from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from app.batches.reckon_job import KIND, payload_of, reckon_source
from app.core.ids import new_id
from app.db.documents import Document
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, LeaseLost, account_lane, claim, enqueue
from app.llm.client import price_of
from app.pipeline.reckon_ahead import reckoned_for
from tests.llm.test_client import llm_settings
from tests.pipeline.test_run import a_document, context_of, rows, setup
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the database with the ontology's vocabularies and a pool, shared with test_run
WRITTEN = (
    "SELECT state, code, expected_tokens, unfavourable_tokens, room_tokens, reckoned_for, reckoned_at,"
    " whole_tokens, price FROM batch_item"
)


async def to_reckon(
    connection: psycopg.AsyncConnection, document: Document, sector: str = "school"
) -> tuple[UUID, Job]:
    """A batch whose one source - the document's entry - waits for the job, claimed."""
    batch = new_id()
    lane = account_lane(document.owner_id)
    await enqueue(connection, KIND, lane, payload_of(batch, 1))
    job = await claim(connection, "w", [KIND], 60)
    assert job is not None
    await connection.execute(
        "INSERT INTO batch (id, account_id, title, request_key, request_digest)"
        " VALUES (%s, %s, 'Physik', gen_random_uuid(), sha256(''))",
        (batch, document.owner_id),
    )
    await connection.execute(
        "INSERT INTO batch_item (batch_id, position, source_id, conversion_id, sector, regions, state,"
        " job_id) VALUES (%s, 1, %s, %s, %s, '{DE-NW}', 'reckoning', %s)",
        (batch, document.source_id, document.conversion_id, sector, job.id),
    )
    return batch, job


async def test_the_figures_stand_at_the_source(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_document(connection)
    _, job = await to_reckon(connection, document)

    told = await reckon_source(context_of(pool, tmp_path, None, database_url), job)

    [(state, code, expected, unfavourable, room, holds_for, at, whole, price)] = await rows(
        connection, WRITTEN
    )
    [(release,)] = await rows(connection, "SELECT max(id) FROM vocab_release")
    assert (state, code, at is not None) == ("reckoning", None, True)  # the beat takes it on
    assert (told["expected_tokens"], told["unfavourable_tokens"]) == (expected, unfavourable)
    assert told["room_tokens"] == room > 0
    assert 0 < expected < unfavourable
    assert holds_for == reckoned_for(llm_settings(), make_settings().extract_concurrency, release)
    assert told["whole_tokens"] == whole
    assert price == price_of(llm_settings())  # what a release names, never reckoned anew by the API
    assert told["written"] is True


@pytest.mark.parametrize(
    "meanwhile",
    [
        "UPDATE batch_item SET state = 'skipped'",
        "UPDATE batch_item SET job_id = gen_random_uuid()",
        "UPDATE batch_item SET conversion_id = NULL",
    ],
)
async def test_a_source_that_went_on_is_left_as_it_is(
    setup: Any, tmp_path: Path, database_url: str, meanwhile: str
) -> None:
    pool, connection = setup
    _, job = await to_reckon(connection, await a_document(connection))
    await connection.execute(meanwhile)

    told = await reckon_source(context_of(pool, tmp_path, None, database_url), job)

    assert told == {"written": False}
    assert (await rows(connection, WRITTEN))[0][2:] == (None,) * 7


async def test_a_sector_nobody_knows_ends_the_job_by_its_code(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    _, job = await to_reckon(connection, await a_document(connection), sector="nirgends")

    with pytest.raises(PermanentError) as ended:
        await reckon_source(context_of(pool, tmp_path, None, database_url), job)

    assert ended.value.code == "unknown_sector"


async def test_a_job_that_lost_its_lease_writes_nothing(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    _, job = await to_reckon(connection, await a_document(connection))
    await connection.execute("UPDATE job SET lease_expires_at = now() - interval '1 second'")

    with pytest.raises(LeaseLost):
        await reckon_source(context_of(pool, tmp_path, None, database_url), job)

    assert (await rows(connection, WRITTEN))[0][2] is None
