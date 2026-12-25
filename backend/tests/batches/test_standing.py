"""How long a batch stood still (app/db/batch_standing.py): what the alarm CurricartaBatchStuck reads. A batch
that waits for an editor, for a host or for its turn does not stand."""

from typing import Any
from uuid import UUID

import pytest
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.db.batch_standing import longest_standing
from tests.batches.made import World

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


def with_job(world: World, batch: UUID, status: str) -> None:
    world.rows("INSERT INTO job_lane (lane) VALUES ('hand') ON CONFLICT DO NOTHING")
    [job] = world.rows(
        "INSERT INTO job (id, kind, lane, payload) VALUES (gen_random_uuid(), 'batch.reckon', 'hand', %s)"
        " RETURNING id",
        Jsonb({}),
    )
    if status == "running":
        world.rows(
            "UPDATE job SET status = 'running', attempts = 1, started_at = now(), lease_owner = 'w',"
            " lease_token = gen_random_uuid(), lease_expires_at = now() + interval '1 minute' WHERE id = %s",
            job["id"],
        )
    world.set_item(batch, job_id=job["id"])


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
