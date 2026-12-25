"""A source of a batch whose conversion somebody else has read since costs nothing, so nothing is reckoned
for it and no cap holds it up (plan M4v B7)."""

from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.settings import Settings
from app.db.batch_reading import items_shown
from app.db.source_queries import Reader
from tests.batches.made import LLM, World
from tests.db.l1 import publish

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


async def test_a_source_read_since_needs_no_room_under_the_cap(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    # the cap was proposed without it: larger than what is left, it must not hold the batch
    world.quota(None)
    batch = world.prepared(100, 5_000, state="running", cap_tokens=200)
    document = world.document(batch, 2, read=True)
    await beat(pool, settings, LLM)
    [job] = world.jobs()
    await beat(pool, settings, LLM)
    # not even while the first is being read
    assert world.states(batch) == [("extracting", None), ("skipped", "has_document")]
    world.spend(job["id"], 200)
    world.read(world.item(batch, 1)["document_id"])
    world.end(job["id"])

    await beat(pool, settings, LLM)

    assert world.states(batch) == [("done", None), ("skipped", "has_document")]
    assert (world.state(batch), world.item(batch, 2)["document_id"]) == ("done", document)


async def test_a_source_read_since_is_not_reckoned_anew(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    world.quota(None)
    batch = world.prepared(100, 100, state="ready")
    world.set_item(batch, 2, reckoned_for="another model")
    world.document(batch, 2, read=True)

    await beat(pool, settings, LLM)

    assert (world.jobs(), world.state(batch)) == ([], "ready")


async def test_a_source_read_since_waits_for_no_other_of_its_conversion(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    world.quota(None)
    batch = world.prepared(100, 100, state="running", cap_tokens=1_000)
    [file] = world.rows("SELECT file_id FROM source WHERE id = %s", world.item(batch, 1)["source_id"])
    second = world.item(batch, 2)["source_id"]
    world.rows("UPDATE source SET file_id = %s WHERE id = %s", file["file_id"], second)
    world.set_item(batch, 2, conversion_id=world.item(batch, 1)["conversion_id"])
    await beat(pool, settings, LLM)
    await beat(pool, settings, LLM)
    assert [state for state, _ in world.states(batch)] == ["extracting", "prepared"]

    world.document(batch, 2, read=True)
    await beat(pool, settings, LLM)

    assert world.states(batch) == [("extracting", None), ("skipped", "has_document")]


async def test_the_newest_document_there_is_is_named(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.prepared(100, state="ready")
    world.document(batch, read=True)
    newest = world.document(batch, read=True)
    failed = world.document(batch, read=True)  # but not to its end
    world.rows("UPDATE extraction_run SET outcome = 'failed' WHERE document_id = %s", failed)

    await beat(pool, settings, LLM)

    assert world.item(batch)["document_id"] == newest


async def test_an_entry_with_another_file_since_is_not_taken_for_read(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.prepared(100, state="ready")
    world.document(batch, read=True)
    world.file(world.item(batch)["source_id"])

    await beat(pool, settings, LLM)

    assert world.states(batch) != [("skipped", "has_document")]


async def test_the_document_there_is_is_named_to_who_may_read_it(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.prepared(100, state="ready")
    document = world.document(batch, read=True)
    await beat(pool, settings, LLM)

    async def named(reader: Reader) -> UUID | None:
        async with pool.connection() as connection:
            [item], _ = await items_shown(connection, reader, batch, state=None, limit=10, offset=0)
        assert (item["state"], item["code"]) == ("skipped", "has_document")
        found: UUID | None = item["document_id"]
        return found

    another = Reader(uuid4(), sees_all=False)
    assert await named(another) is None
    assert await named(Reader(uuid4(), sees_all=True)) == document

    world.rows(
        "UPDATE document SET iri = 'https://example.org/doc/1', frozen_at = now() WHERE id = %s", document
    )
    with psycopg.connect(world.url) as connection:
        publish(connection, document)
    assert await named(another) == document
