"""How long a batch stood still (app/db/batch_standing.py): what the alarm CurricartaBatchStuck reads. A batch
that waits for an editor, for a host or for its turn does not stand."""

from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.db.batch_standing import longest_standing
from tests.batches.made import World
from tests.db.l1 import add_document

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

HOUR = 3600.0


async def standing(pool: AsyncConnectionPool) -> float:
    """In hours, to the tenth."""
    async with pool.connection() as connection:
        return round(await longest_standing(connection) / HOUR, 1)


def aged(world: World, *states: str, hours: float = 3, **columns: Any) -> UUID:
    """A batch made so long ago, its sources in ``states`` since then."""
    batch = world.batch(*(world.entry() for _ in states), **columns)
    long_ago = "now() - make_interval(mins => %s)"
    world.rows(f"UPDATE batch SET created_at = {long_ago} WHERE id = %s", hours * 60, batch)  # noqa: S608
    for position, state in enumerate(states, start=1):
        world.rows(
            f"UPDATE batch_item SET state = %s, changed_at = {long_ago}"  # noqa: S608
            " WHERE batch_id = %s AND position = %s",
            state,
            hours * 60,
            batch,
            position,
        )
    return batch


def ago(world: World, table: str, column: str, hours: float, batch: UUID) -> None:
    key = "id" if table == "batch" else "batch_id"
    world.rows(
        f"UPDATE {table} SET {column} = now() - make_interval(mins => %s) WHERE {key} = %s",  # noqa: S608
        hours * 60,
        batch,
    )


def a_job(world: World, status: str, *, lease: str = "1 minute", key: str | None = None) -> UUID:
    """A job; one running holds its lease for ``lease``, or lost it so long ago where that is negative."""
    world.rows("INSERT INTO job_lane (lane) VALUES ('hand') ON CONFLICT DO NOTHING")
    [job] = world.rows(
        "INSERT INTO job (id, kind, lane, payload, unique_key)"
        " VALUES (gen_random_uuid(), 'batch.reckon', 'hand', '{}', %s) RETURNING id",
        key,
    )
    if status == "running":
        world.rows(
            "UPDATE job SET status = 'running', attempts = 1, started_at = now(), lease_owner = 'w',"
            " lease_token = gen_random_uuid(), lease_expires_at = now() + %s::interval WHERE id = %s",
            lease,
            job["id"],
        )
    found: UUID = job["id"]
    return found


def with_job(world: World, batch: UUID, status: str, *, lease: str = "1 minute") -> None:
    world.set_item(batch, job_id=a_job(world, status, lease=lease))


async def test_no_batch_stands_where_there_is_none(world: World, pool: AsyncConnectionPool) -> None:
    assert await standing(pool) == 0


async def test_the_batch_standing_the_longest_counts_from_its_last_movement(
    world: World, pool: AsyncConnectionPool
) -> None:
    aged(world, "waiting", hours=2)
    batch = aged(world, "waiting", "done", hours=9)
    assert await standing(pool) == 9

    ago(world, "batch", "beat_at", 5, batch)  # the beat started a job for it
    assert await standing(pool) == 5

    world.rows(
        "UPDATE batch_item SET changed_at = now() - interval '4 hours' WHERE batch_id = %s AND position = 2",
        batch,
    )
    assert await standing(pool) == 4

    ago(world, "batch_item", "wait_until", 3, batch)  # its host's rest was over, nobody asked it again
    assert await standing(pool) == 3


@pytest.mark.parametrize(
    ("state", "columns"),
    [
        ("ready", {}),
        ("held", {"held_code": "cap_reached", "cap_tokens": 5}),
        ("done", {}),
        ("cancelled", {}),
    ],
)
async def test_a_batch_that_waits_for_an_editor_or_is_over_does_not_stand(
    world: World, pool: AsyncConnectionPool, state: str, columns: dict[str, Any]
) -> None:
    aged(world, "prepared", "waiting", state=state, **columns)

    assert await standing(pool) == 0


async def test_a_source_prepared_waits_for_nothing_before_the_release(
    world: World, pool: AsyncConnectionPool
) -> None:
    batch = aged(world, "waiting", "prepared", "failed")
    world.rows(
        "UPDATE batch_item SET wait_until = now() + interval '1 hour' WHERE batch_id = %s AND position = 1",
        batch,
    )
    assert await standing(pool) == 0  # the first one's host rests

    aged(world, "prepared", state="running", cap_tokens=5)
    assert await standing(pool) == 3


async def test_a_source_whose_file_is_there_waits_for_no_host(
    world: World, pool: AsyncConnectionPool
) -> None:
    batch = aged(world, "waiting")
    world.rows("UPDATE batch_item SET wait_until = now() + interval '1 hour'")
    assert await standing(pool) == 0

    world.file(world.item(batch)["source_id"])  # uploaded by hand meanwhile

    assert await standing(pool) == 3


async def test_a_job_that_runs_is_movement_one_that_nobody_takes_is_none(
    world: World, pool: AsyncConnectionPool
) -> None:
    batch = aged(world, "reckoning")
    with_job(world, batch, "queued")
    assert await standing(pool) == 3

    with_job(world, batch, "running")
    assert await standing(pool) == 0


async def test_a_batch_waits_for_its_turn_while_another_s_job_runs(
    world: World, pool: AsyncConnectionPool
) -> None:
    aged(world, "waiting")
    busy = aged(world, "reckoning")
    with_job(world, busy, "running")
    assert await standing(pool) == 0

    # but not one whose own job waits for a worker
    stuck = aged(world, "reckoning", hours=2)
    with_job(world, stuck, "queued")
    assert await standing(pool) == 2


async def test_a_job_whose_worker_is_dead_is_no_movement_though_nobody_took_it_back(
    world: World, pool: AsyncConnectionPool
) -> None:
    # only a living worker hands an expired lease back: without one the row says "running" for good
    dead = aged(world, "extracting", hours=9, state="running", cap_tokens=5)
    with_job(world, dead, "running", lease="-8 hours")
    assert await standing(pool) == 9

    world.rows("UPDATE batch SET state = 'cancelled' WHERE id = %s", dead)
    aged(world, "waiting", hours=4)  # nor does it stand in another's way
    assert await standing(pool) == 4


async def test_a_batch_waits_for_its_turn_while_another_s_job_waits_for_a_worker(
    world: World, pool: AsyncConnectionPool
) -> None:
    aged(world, "waiting", hours=5)
    first = aged(world, "reckoning", hours=2)
    with_job(world, first, "queued")

    assert await standing(pool) == 2  # the one whose job it is


async def test_a_conversion_somebody_else_asked_for_is_followed(
    world: World, pool: AsyncConnectionPool
) -> None:
    batch = world.prepared(100)
    conversion = world.item(batch)["conversion_id"]
    world.rows("UPDATE batch_item SET state = 'converting', changed_at = now() - interval '3 hours'")
    assert await standing(pool) == 3

    world.rows("UPDATE conversion SET job_id = %s WHERE id = %s", a_job(world, "running"), conversion)
    assert await standing(pool) == 0

    world.rows("UPDATE conversion SET job_id = %s WHERE id = %s", a_job(world, "queued"), conversion)
    assert await standing(pool) == 3


async def test_a_document_read_by_hand_is_waited_for(world: World, pool: AsyncConnectionPool) -> None:
    batch = world.prepared(100, state="running", cap_tokens=5)
    item = world.item(batch)
    made = {"source": item["source_id"], "conversion": item["conversion_id"], "owner": world.who}
    with psycopg.connect(world.url) as connection:
        document = add_document(connection, made)
    world.set_item(batch, document_id=document)
    world.rows("UPDATE batch_item SET changed_at = now() - interval '3 hours'")
    assert await standing(pool) == 3

    by_hand = a_job(world, "running", key=f"extract.run:{document}")
    assert await standing(pool) == 0

    # but not while that job waits for a worker, though another batch's runs
    world.rows("DELETE FROM job WHERE id = %s", by_hand)
    a_job(world, "queued", key=f"extract.run:{document}")
    with_job(world, aged(world, "reckoning"), "running")
    assert await standing(pool) == 3


def one_over(world: World, state: str) -> UUID:
    """The document of the source that is over, in a batch whose other one stands."""
    batch = world.prepared(100, 100, state="running", cap_tokens=5)
    document = world.document(batch, read=True)
    world.set_item(batch, document_id=document, state=state)
    world.rows("UPDATE batch_item SET changed_at = now() - interval '3 hours'")
    return document


@pytest.mark.parametrize("state", ["done", "failed", "skipped"])
async def test_a_repair_of_a_source_that_is_over_hides_no_standstill(
    world: World, pool: AsyncConnectionPool, state: str
) -> None:
    a_job(world, "running", key=f"extract.run:{one_over(world, state)}")

    assert await standing(pool) == 3


@pytest.mark.parametrize("state", ["done", "failed", "skipped"])
async def test_a_repair_of_a_source_that_is_over_is_no_job_the_batch_stands_for(
    world: World, pool: AsyncConnectionPool, state: str
) -> None:
    # the batch itself waits for its turn behind another's
    document = one_over(world, state)
    a_job(world, "queued", key=f"extract.run:{document}")
    with_job(world, aged(world, "reckoning"), "running")
    assert await standing(pool) == 0
