"""What happens beside a batch (plan M4v B2): entries, files and jobs that go, a document finished by hand,
a batch cancelled, an account that may no more. Nothing holds the batch up, nothing is lost."""

import asyncio
import random
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.settings import Settings
from app.db.batch_state import cancel_batch
from app.db.deleting import EntryHeld, drop_orphan_file, drop_source, take_file_off
from app.db.source_queries import Reader, get_source
from app.sources import convert_start
from tests.batches.made import LLM, World

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


async def delete_entry(connection: psycopg.AsyncConnection, source_id: UUID) -> None:
    """As DELETE /sources/{id} does it (app/api/deleting.py)."""
    async with connection.transaction():
        found = await get_source(connection, Reader(UUID(int=0), sees_all=True), source_id, for_update=True)
        assert found is not None
        await drop_source(connection, source_id, found[0])
    if found[0]["file_id"]:
        async with connection.transaction():
            await drop_orphan_file(connection, found[0]["file_id"])


async def take_off(connection: psycopg.AsyncConnection, source_id: UUID) -> None:
    """As DELETE /sources/{id}/file does it."""
    async with connection.transaction():
        found = await get_source(connection, Reader(UUID(int=0), sees_all=True), source_id, for_update=True)
        assert found is not None
        if found[0]["file_id"]:
            await take_file_off(connection, source_id, found[0]["file_id"], "unchecked")


async def cancel(pool: AsyncConnectionPool, batch: UUID) -> bool:
    async with pool.connection() as connection:
        return await cancel_batch(connection, batch)


async def converted(pool: AsyncConnectionPool, settings: Settings, world: World, batch: UUID) -> None:
    """Every item of the batch, each with its file, at its conversion's end."""
    await beat(pool, settings, LLM)
    for row in world.rows("SELECT conversion_id FROM batch_item WHERE batch_id = %s", batch):
        world.converted(row["conversion_id"])


@pytest.mark.parametrize("file", [False, True], ids=["fetch", "conversion"])
async def test_a_job_swept_away_does_not_hold_its_batch(
    pool: AsyncConnectionPool, settings: Settings, world: World, file: bool
) -> None:
    # retention took the job, or a restore lost it, and it left nothing
    batch = world.batch(world.entry(file=file))
    await beat(pool, settings, LLM)
    world.rows("UPDATE conversion SET job_id = NULL")
    world.rows("DELETE FROM job")

    await beat(pool, settings, LLM)

    assert (world.states(batch), world.state(batch)) == ([("failed", "lost")], "done")


async def test_an_entry_deleted_does_not_hold_its_batch(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    waiting, converting = world.entry(owner_id=world.who), world.entry(owner_id=world.who, file=True)
    batch = world.batch(waiting, converting)
    world.set_item(batch, 1, wait_until="infinity")
    await beat(pool, settings, LLM)
    world.converted(world.item(batch, 2)["conversion_id"])

    async with pool.connection() as connection:
        await delete_entry(connection, waiting)
        await delete_entry(connection, converting)
    await beat(pool, settings, LLM)

    assert (world.states(batch), world.state(batch)) == ([("failed", "lost")] * 2, "done")
    assert world.item(batch, 2)["conversion_id"] is None  # the file had no other entry: it went


async def test_a_file_taken_off_ends_its_source(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    source, exchanged = world.entry(file=True), world.entry(file=True)
    batch = world.batch(source, exchanged)
    await converted(pool, settings, world, batch)

    async with pool.connection() as connection:
        await take_off(connection, source)
        await take_off(connection, exchanged)
    world.file(exchanged)  # and another put in its place
    await beat(pool, settings, LLM)

    # the address would lead to the same wrong file again: an editor's word, and a retry, go on from here
    assert world.states(batch) == [("failed", "file_taken_off"), ("converting", None)]
    assert world.item(batch, 1)["conversion_id"] is None
    [job] = world.jobs()
    assert world.item(batch, 2)["job_id"] == job["id"]
    assert str(world.item(batch, 2)["conversion_id"]) == job["payload"]["conversion_id"]


async def test_a_document_finished_by_hand_ends_a_held_batch(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry(file=True))
    await converted(pool, settings, world, batch)
    document = world.document(batch)
    world.reckoned(batch, state="prepared", document_id=document, job_id=None)
    world.rows("UPDATE batch SET state = 'held', held_code = 'cap_reached', cap_tokens = 5")

    await beat(pool, settings, LLM)
    assert (world.states(batch), world.state(batch)) == ([("prepared", None)], "held")

    # its owner has it read: the last check done, but a job of it open still
    world.read(document)
    world.rows("INSERT INTO job_lane (lane) VALUES ('hand')")
    world.rows(
        "INSERT INTO job (id, kind, lane, unique_key) VALUES (gen_random_uuid(), 'extract.run', 'hand', %s)",
        f"extract.run:{document}",
    )
    await beat(pool, settings, LLM)
    assert world.state(batch) == "held"

    world.end(world.jobs()[0]["id"])
    await beat(pool, settings, LLM)
    assert (world.states(batch), world.state(batch)) == ([("done", None)], "done")


async def test_a_cancel_starts_nothing_more(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry(), world.entry(file=True), world.entry())
    world.set_item(batch, 3, wait_until="infinity")
    await beat(pool, settings, LLM)
    fetch, convert = (world.item(batch, position)["job_id"] for position in (1, 2))
    # a worker is at the conversion: it is asked to stop, and does so later
    world.rows(
        "UPDATE job SET status = 'running', lease_owner = 'w', lease_token = gen_random_uuid(),"
        " lease_expires_at = now() + interval '1 minute' WHERE id = %s",
        convert,
    )

    assert await cancel(pool, batch)
    assert await cancel(pool, batch)  # again is no fault
    await beat(pool, settings, LLM)

    assert world.states(batch) == [("skipped", "cancelled"), ("converting", None), ("skipped", "cancelled")]
    assert world.rows("SELECT status FROM job WHERE id = %s", fetch) == [{"status": "cancelled"}]
    assert world.rows("SELECT cancel_requested FROM job WHERE id = %s", convert)[0]["cancel_requested"]

    world.end(convert, "cancelled")
    await beat(pool, settings, LLM)
    assert (world.states(batch)[1], world.state(batch)) == (("skipped", "cancelled"), "cancelled")
    assert (await beat(pool, settings, LLM), world.jobs()) == (0, [])


async def test_what_was_done_stays_after_a_cancel(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry(file=True), world.entry(file=True))
    await converted(pool, settings, world, batch)
    document = world.document(batch, read=True)
    world.set_item(batch, 1, state="extracting", document_id=document)

    await cancel(pool, batch)
    await beat(pool, settings, LLM)

    assert world.states(batch) == [("done", None), ("skipped", "cancelled")]
    [left] = world.rows(
        "SELECT (SELECT count(*) FROM conversion WHERE status = 'done') AS conversions,"
        " (SELECT count(*) FROM source_file) AS files, (SELECT count(*) FROM document) AS documents"
    )
    assert left == {"conversions": 2, "files": 2, "documents": 1}


async def test_a_cancel_leaves_another_s_conversion_alone(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    source = world.entry(file=True)
    first = world.batch(source)
    await beat(pool, settings, LLM)
    second = world.batch(source)
    await beat(pool, settings, LLM)

    await cancel(pool, second)
    await beat(pool, settings, LLM)

    assert (world.states(second), world.states(first)) == ([("skipped", "cancelled")], [("converting", None)])
    assert [job["cancel_requested"] for job in world.jobs()] == [False]


@pytest.mark.parametrize("by_hand", [False, True], ids=["another batch", "by hand"])
async def test_a_conversion_followed_and_cancelled_is_begun_anew(
    pool: AsyncConnectionPool, settings: Settings, world: World, by_hand: bool
) -> None:
    source = world.entry(file=True)
    first = world.batch(source)
    await beat(pool, settings, LLM)
    second = world.batch(source)
    await beat(pool, settings, LLM)

    if by_hand:
        world.end(world.item(first)["job_id"], "cancelled")
    else:
        await cancel(pool, first)
    await beat(pool, settings, LLM)

    # the batch cancelled is over; whoever else needs the conversion goes on with the one begun anew
    assert world.states(first) == [("converting", None) if by_hand else ("skipped", "cancelled")]
    assert world.states(second) == [("converting", None)]
    [job] = world.jobs()
    assert world.item(second)["job_id"] == job["id"]


async def test_a_batch_done_is_not_cancelled(pool: AsyncConnectionPool, world: World) -> None:
    batch = world.batch(state="done")

    assert not await cancel(pool, batch)
    assert not await cancel(pool, UUID(int=7))
    assert world.state(batch) == "done"


@pytest.mark.parametrize(
    "change",
    ["UPDATE account SET disabled_at = now()", "DELETE FROM role_grant"],
    ids=["disabled", "no editor's"],
)
async def test_an_account_no_longer_an_editor_s_starts_nothing(
    pool: AsyncConnectionPool, settings: Settings, world: World, change: str
) -> None:
    batch = world.batch(world.entry(), world.entry(file=True))
    world.rows(change)

    await beat(pool, settings, LLM)

    assert (world.state(batch), world.states(batch)) == ("cancelled", [("skipped", "cancelled")] * 2)
    assert world.jobs() == []
    assert world.rows("SELECT action, subject, details FROM audit_log") == [
        {"action": "batch.cancel", "subject": f"batch:{batch}", "details": {"code": "account_not_allowed"}}
    ]


@pytest.mark.parametrize("taking", [delete_entry, take_off], ids=["the entry", "its file"])
async def test_what_is_being_taken_away_is_left_to_the_next_beat(
    pool: AsyncConnectionPool, settings: Settings, world: World, taking: Any
) -> None:
    source = world.entry(owner_id=world.who, file=True)
    batch = world.batch(source, world.entry())
    async with pool.connection() as other:
        async with other.transaction():
            await other.execute("SELECT FROM source WHERE id = %s FOR UPDATE", (source,))
            # it does not wait for the entry: the other source goes on
            await asyncio.wait_for(beat(pool, settings, LLM), 1.5)
            assert world.states(batch) == [("waiting", None), ("fetching", None)]
        await taking(other, source)

    await beat(pool, settings, LLM)

    # gone: lost; without its file: fetched again, or - an account's own - refused
    ended = ("failed", "lost") if taking is delete_entry else ("failed", "private_entry")
    assert world.states(batch)[0] == ended
    assert world.rows("SELECT FROM conversion") == []


@pytest.mark.parametrize("taking", [delete_entry, take_off], ids=["the entry", "its file"])
async def test_a_conversion_the_beat_begins_keeps_the_entry(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    taking: Any,
) -> None:
    source = world.entry(owner_id=world.who, file=True)
    batch = world.batch(source)
    began, go = asyncio.Event(), asyncio.Event()
    record = getattr(convert_start, "record_audit")  # noqa: B009 - imported there, not exported

    async def held(*arguments: Any, **keywords: Any) -> None:
        began.set()
        await go.wait()
        await record(*arguments, **keywords)

    monkeypatch.setattr(convert_start, "record_audit", held)
    beating = asyncio.create_task(beat(pool, settings, LLM))
    await asyncio.wait_for(began.wait(), 10)
    async with pool.connection() as other:
        removing = asyncio.create_task(taking(other, source))
        await asyncio.sleep(0.3)
        assert not removing.done()  # it waits for the conversion to stand
        go.set()
        with pytest.raises(EntryHeld) as refused:
            await asyncio.wait_for(removing, 10)
    await beating

    assert refused.value.code == "job_open"
    assert world.states(batch) == [("converting", None)]
    assert len(world.jobs()) == 1


async def test_beats_and_deletions_beside_each_other_neither_block_nor_lose(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    # pairs of entries share a file: the taking away of one locks what the beat needs for the other
    sources = []
    for _ in range(12):
        first, second = world.entry(owner_id=world.who, file=True), world.entry(owner_id=world.who)
        world.rows(
            "UPDATE source SET (file_id, file_name, mime, register_status) = (SELECT file_id, file_name,"
            " mime, register_status FROM source WHERE id = %s) WHERE id = %s",
            first,
            second,
        )
        sources += [first, second]
    batch = world.batch(*sources)
    order = random.Random(7).sample(sources, len(sources))  # noqa: S311 - an order, no secret
    held: list[UUID] = []

    async def remove(part: list[UUID]) -> None:
        async with await psycopg.AsyncConnection.connect(world.url, autocommit=True) as connection:
            for number, source in enumerate(part):
                try:
                    await (delete_entry if number % 2 else take_off)(connection, source)
                except EntryHeld as error:
                    assert error.code == "job_open"
                    held.append(source)

    async def keep_beating() -> None:
        for _ in range(15):
            await beat(pool, settings, LLM)

    # a deadlock would be an error of either
    await asyncio.wait_for(
        asyncio.gather(remove(order[::2]), remove(order[1::2]), keep_beating(), keep_beating()), 60
    )
    await beat(pool, settings, LLM)

    # each source has its conversion with the entry that keeps it, or an end with its reason
    for item in world.rows("SELECT * FROM batch_item WHERE batch_id = %s", batch):
        if item["state"] == "converting":
            assert item["source_id"] is not None and item["conversion_id"] is not None
        else:
            assert (item["state"], item["code"]) in {
                ("failed", "lost"),
                ("failed", "file_taken_off"),
                ("failed", "private_entry"),
            }
    [dangling] = world.rows(
        "SELECT count(*) AS jobs FROM job j WHERE j.status = 'queued' AND NOT EXISTS ("
        " SELECT FROM conversion c WHERE c.job_id = j.id)"
    )
    assert dangling["jobs"] == 0
