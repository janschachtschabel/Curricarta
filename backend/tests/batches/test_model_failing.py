"""A batch is held where its sources end by the model and not by themselves (plan M4v B8): a provider that is
gone takes no source after the other to its end, nor spends the cap on requests nobody answers."""

from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.settings import Settings
from app.db.batch_release import figures_of, release_batch
from app.db.batch_state import retry_batch
from app.db.batches import jobs_open
from app.pipeline.start import begin_document
from tests.batches.made import LLM, World
from tests.db.l1 import add_run
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


@pytest.fixture(autouse=True)
def unlimited(world: World) -> None:
    world.quota(None)


@pytest.fixture
def settings(database_url: str) -> Settings:
    """One source read at a time, as shipped."""
    return make_settings(database_url=database_url, batch_jobs_at_once=1)


async def ends(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    batch: UUID,
    *codes: str | None,
    unanswered: tuple[int, ...] = (),
    failure: str = "ModelTimeoutError",
) -> list[int]:
    """The next sources of the batch, begun one after the other, end with ``codes``, None: read; the attempts
    ``unanswered`` of each ended by ``failure``, a request booked as nobody answered it. Their positions."""
    begun = []
    for code in codes:
        await beat(pool, settings, LLM)
        [job] = [job for job in world.jobs() if job["kind"] == "batch.extract"]
        [item] = world.rows("SELECT * FROM batch_item WHERE job_id = %s", job["id"])
        begun.append(item["position"])
        with psycopg.connect(world.url) as connection:
            for attempt in unanswered:
                run = add_run(connection, item["document_id"], "stage_X1")
                connection.execute(
                    "UPDATE extraction_run SET job_id = %s, attempt = %s, outcome = 'failed',"
                    " finished_at = now(), result = %s WHERE id = %s",
                    (job["id"], attempt, Jsonb({"failure": failure}), run),
                )
                connection.execute(
                    "INSERT INTO llm_usage (account_id, job_id, run_id, purpose, model, input_tokens,"
                    " cached_input_tokens, output_tokens, requests, unanswered_requests, estimated)"
                    " VALUES (%s, %s, %s, 'x1.profile', 'gpt-6-luna', 1, 0, 0, 0, 1, true)",
                    (world.who, job["id"], run),
                )
            connection.execute("UPDATE job SET attempts = 3 WHERE id = %s", (job["id"],))
        if code is None:
            world.read(item["document_id"])
        world.end(job["id"], "failed" if code else "done", code=code)
    await beat(pool, settings, LLM)
    return begun


async def released(pool: AsyncConnectionPool, batch: UUID, who: UUID) -> bool:
    """The release of what the page shows, at the cap it proposes."""
    async with pool.connection() as connection, connection.transaction():
        shown = (await figures_of(connection, batch, editors=["redaktion"])).proposed
        assert shown is not None
        done, _ = await release_batch(
            connection,
            batch,
            who,
            cap=shown.tokens,
            shown_rest=shown.rest,
            price=shown.price,
            editors=["redaktion"],
        )
    return done


def running(world: World, sources: int, **columns: Any) -> UUID:
    return world.prepared(*[100] * sources, state="running", cap_tokens=100_000, **columns)


@pytest.mark.parametrize("code", ["handler_error", "model_unanswered", "model_refused"])
async def test_three_in_a_row_hold_the_batch_and_wait_with_their_documents(
    pool: AsyncConnectionPool, settings: Settings, world: World, code: str
) -> None:
    batch = running(world, 5)

    await ends(pool, settings, world, batch, code, code)
    # two are no more than two sources failed: the third is begun
    assert [state for state, _ in world.states(batch)] == [
        "failed", "failed", "extracting", "prepared", "prepared",
    ]  # fmt: skip
    [job] = world.jobs()
    world.end(job["id"], "failed", code=code)
    await beat(pool, settings, LLM)

    assert (world.state(batch), world.held(batch)) == ("held", "model_failing")
    assert world.states(batch) == [("prepared", None)] * 5  # the batch says why, not the source
    assert None not in [world.item(batch, position)["document_id"] for position in (1, 2, 3)]
    assert world.jobs() == []


async def test_a_worker_without_a_model_holds_the_batch_at_once(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = running(world, 2)

    await ends(pool, settings, world, batch, "model_not_configured")

    assert (world.held(batch), world.states(batch)) == (
        "model_failing",
        [("prepared", None)] * 2,
    )


async def test_what_ends_between_them_counts_by_whether_the_model_answered(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    gone = "handler_error"
    batch = running(world, 12)

    # one read, or cut in its answer: the model is there, and the count begins anew
    await ends(pool, settings, world, batch, gone, gone, None, gone, gone, "answer_cut", gone, gone)
    assert (world.state(batch), world.states(batch)[0]) == ("running", ("failed", gone))
    # one that failed before any question says nothing of the model
    await ends_open(world, "prefix_too_long")
    await beat(pool, settings, LLM)
    assert world.state(batch) == "running"
    await ends_open(world, gone)
    await beat(pool, settings, LLM)

    assert world.held(batch) == "model_failing"
    back = [number for number, (state, _) in enumerate(world.states(batch), start=1) if state == "prepared"]
    assert back == [7, 8, 10, 11, 12]  # those of the row alone, and those not yet begun


async def ends_open(world: World, code: str) -> None:
    [job] = world.jobs()
    world.end(job["id"], "failed", code=code)


async def test_a_source_skipped_between_them_does_not_break_the_row(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = running(world, 5)
    world.document(batch, 2, read=True)

    begun = await ends(pool, settings, world, batch, *["handler_error"] * 3)

    assert (begun, world.held(batch)) == ([1, 3, 4], "model_failing")
    assert world.states(batch)[1] == ("skipped", "has_document")


async def test_a_source_whose_every_attempt_went_unanswered_holds_the_batch_at_once(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = running(world, 3)

    await ends(pool, settings, world, batch, "handler_error", unanswered=(1, 2, 3))

    assert (world.held(batch), world.states(batch)[0]) == ("model_failing", ("prepared", None))


@pytest.mark.parametrize(
    "told",
    [{"unanswered": (2, 3)}, {"unanswered": (1, 2, 3), "failure": "KeyError"}],
    ids=["one attempt ended otherwise", "cut off by an error of the service's own"],
)
async def test_attempts_that_ended_otherwise_hold_nothing_at_once(
    pool: AsyncConnectionPool, settings: Settings, world: World, told: dict[str, Any]
) -> None:
    batch = running(world, 3)

    await ends(pool, settings, world, batch, "handler_error", **told)

    assert (world.state(batch), world.states(batch)[0]) == ("running", ("failed", "handler_error"))


async def test_after_a_release_the_count_begins_anew_and_the_others_go_first(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = running(world, 6)
    await ends(pool, settings, world, batch, *["handler_error"] * 3)
    documents = [world.item(batch, position)["document_id"] for position in (1, 2, 3)]

    assert await released(pool, batch, world.who)
    begun = await ends(pool, settings, world, batch, "handler_error", "handler_error")

    # two are two again; the release goes on with those the model has not failed yet
    assert (begun, world.state(batch)) == ([4, 5], "running")
    assert [state for state, _ in world.states(batch)][3:] == ["failed", "failed", "extracting"]
    [job] = world.jobs()
    world.read(world.item(batch, 6)["document_id"])
    world.end(job["id"])
    # and those that wait are read at last, on with the document each has
    assert await ends(pool, settings, world, batch, None, None, None) == [1, 2, 3]
    assert [world.item(batch, position)["document_id"] for position in (1, 2, 3)] == documents
    assert world.state(batch) == "done"


async def test_a_release_for_more_money_begins_the_count_anew_too(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = running(world, 6)
    await ends(pool, settings, world, batch, "handler_error", "handler_error", "batch_cap")
    assert world.held(batch) == "cap_reached"

    assert await released(pool, batch, world.who)
    await ends(pool, settings, world, batch, "handler_error")

    assert world.state(batch) == "running"
    assert [state for state, _ in world.states(batch)][:2] == ["failed", "failed"]


async def test_a_source_that_hangs_by_itself_holds_its_batch_once_alone(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    # the provider answers others: released again, the batch comes to its end without it
    batch = running(world, 2)
    await ends(pool, settings, world, batch, "handler_error", unanswered=(1, 2, 3))
    assert await released(pool, batch, world.who)

    begun = await ends(pool, settings, world, batch, None)
    assert begun == [2]
    begun = await ends(pool, settings, world, batch, "handler_error", unanswered=(1, 2, 3))

    assert (begun, world.state(batch)) == ([1], "done")
    assert world.states(batch) == [("failed", "handler_error"), ("done", None)]


async def test_one_still_being_read_as_its_batch_is_held_waits_with_the_others(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    settings = make_settings(database_url=world.url, batch_jobs_at_once=2)
    batch = running(world, 3)
    await beat(pool, settings, LLM)
    first, second = world.jobs()
    world.end(first["id"], "failed", code="model_not_configured")
    await beat(pool, settings, LLM)
    assert world.held(batch) == "model_failing"

    world.end(second["id"], "failed", code="handler_error")
    await beat(pool, settings, LLM)

    assert [state for state, _ in world.states(batch)] == ["prepared"] * 3


async def test_nothing_is_begun_beside_an_end_the_beat_has_not_seen(
    pool: AsyncConnectionPool, settings: Settings, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the job ends after the beat looked at its source and before it counts the places: one is free then
    batch = running(world, 2)
    await beat(pool, settings, LLM)
    [job] = world.jobs()

    async def ended_meanwhile(connection: psycopg.AsyncConnection) -> int:
        world.end(job["id"], "failed", code="model_not_configured")
        return await jobs_open(connection)

    monkeypatch.setattr("app.batches.beat.jobs_open", ended_meanwhile)
    await beat(pool, settings, LLM)
    assert world.states(batch) == [("extracting", None), ("prepared", None)]

    monkeypatch.undo()
    await beat(pool, settings, LLM)
    assert (world.held(batch), world.states(batch)) == ("model_failing", [("prepared", None)] * 2)


async def test_a_reckoning_that_fails_asked_no_model(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = running(world, 4)
    for position in range(1, 5):  # reckoned anew, each with the document it has
        world.set_item(batch, position, document_id=world.document(batch, position), reckoned_for="older")
    settings = make_settings(database_url=world.url, batch_jobs_at_once=4)
    await beat(pool, settings, LLM)
    for job in world.jobs():
        world.end(job["id"], "failed", code="handler_error")

    await beat(pool, settings, LLM)

    assert (world.state(batch), world.states(batch)) == ("done", [("failed", "handler_error")] * 4)


async def test_a_source_whose_document_was_deleted_is_not_read_anew_unasked(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = running(world, 2)
    await ends(pool, settings, world, batch, "batch_cap")
    world.rows("DELETE FROM document WHERE id = %s", world.item(batch)["document_id"])
    assert await released(pool, batch, world.who)

    begun = await ends(pool, settings, world, batch, None)
    assert (begun, world.states(batch)) == ([2], [("failed", "lost"), ("done", None)])

    # asked to, it is: from its conversion, for a release of its own
    async with pool.connection() as connection:
        assert await retry_batch(connection, batch)
    assert world.states(batch)[0] == ("converting", None)
    await beat(pool, settings, LLM)
    [job] = world.jobs()
    world.reckoned(batch)
    world.end(job["id"])
    await beat(pool, settings, LLM)
    assert (world.state(batch), world.states(batch)[0]) == ("ready", ("prepared", None))


async def test_a_source_skipped_and_one_begun_are_two_transactions(
    pool: AsyncConnectionPool, settings: Settings, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a start locks the document's tree: never in one that moved a source (app/batches/beat.py)
    batch = running(world, 2)
    world.document(batch, 1, read=True)
    seen: list[tuple[str, str | None]] = []
    real = begin_document

    async def looked(connection: psycopg.AsyncConnection, *args: Any, **more: Any) -> Any:
        seen.extend(world.states(batch))  # on a connection of its own: what is committed
        return await real(connection, *args, **more)

    monkeypatch.setattr("app.batches.spend.begin_document", looked)

    await beat(pool, settings, LLM)

    assert seen == [("skipped", "has_document"), ("prepared", None)]
