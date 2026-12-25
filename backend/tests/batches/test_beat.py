"""The beat of the batches (app/batches/beat.py; plan M4v B2): each source goes from step to step, whatever
is refused, taken away or cut off in between. The jobs are ended by hand here; workers run them in
test_beat_beside_workers.py, and what is deleted or cancelled meanwhile is in test_beat_meanwhile.py."""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg
import pytest
from prometheus_client import REGISTRY
from psycopg_pool import AsyncConnectionPool

from app.batches import beat as beat_module
from app.batches import prepare
from app.batches.beat import beat
from app.core.settings import Settings
from app.db import batches
from app.db.batch_state import Batch, retry_batch, set_state, settle, take_beat
from app.db.batches import move
from app.db.rate_limits import RateLimited
from app.domain.batches import BATCH_NEXT, ITEM_NEXT, BatchState, ItemState
from app.jobs.queue import OpenJob
from app.usage.admission import TooManyJobs
from tests.batches.made import HOST, LLM, World
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


async def test_a_source_is_fetched_converted_and_stands_there(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    source = world.entry()
    batch = world.batch(source)

    await beat(pool, settings, LLM)
    [fetch] = world.jobs()
    assert (world.states(batch), fetch["kind"]) == ([("fetching", None)], "source.fetch_listed")
    assert world.item(batch)["job_id"] == fetch["id"]
    assert fetch["lane"].endswith(str(world.who))

    world.file(source)
    world.end(fetch["id"])
    await beat(pool, settings, LLM)
    [convert] = world.jobs()
    item = world.item(batch)
    assert (item["state"], item["job_id"], convert["kind"]) == ("converting", convert["id"], "source.convert")
    assert str(item["conversion_id"]) == convert["payload"]["conversion_id"]

    world.converted(item["conversion_id"])
    await beat(pool, settings, LLM)
    assert world.states(batch) == [("reckoning", None)]  # and on from there in test_reading.py

    audits = world.rows("SELECT action, actor_id, details FROM audit_log ORDER BY id")
    assert [audit["action"] for audit in audits] == ["source.fetch", "source.convert"]
    assert all(audit["details"]["batch"] == str(batch) for audit in audits)
    assert all(audit["actor_id"] == world.who for audit in audits)


# (from, what stands beside, to): what the plan's table says, seen in the tables
SETTLED: list[tuple[BatchState, list[ItemState], BatchState]] = [
    ("preparing", ["prepared", "failed", "skipped"], "ready"),
    ("preparing", ["prepared", "converting"], "preparing"),
    ("preparing", ["failed", "waiting"], "preparing"),
    ("preparing", ["failed", "skipped"], "done"),
    ("ready", ["done", "failed"], "done"),
    ("ready", ["prepared"], "ready"),
    ("running", ["done", "skipped"], "done"),
    ("running", ["done", "prepared"], "running"),
    ("held", ["done"], "done"),
    ("held", ["prepared", "done"], "held"),
    ("cancelled", ["skipped"], "cancelled"),
]


@pytest.mark.parametrize(("state", "items", "then"), SETTLED)
async def test_each_state_goes_on_to_its_next(
    pool: AsyncConnectionPool, world: World, state: BatchState, items: list[ItemState], then: BatchState
) -> None:
    columns: dict[str, Any] = {"cap_tokens": 5, "held_code": "no_budget"} if state == "held" else {}
    if state == "running":
        columns = {"cap_tokens": 5}
    batch = world.batch(*(None for _ in items), state=state, **columns)
    for position, item in enumerate(items, start=1):
        world.set_item(batch, position, state=item)

    async with pool.connection() as connection:
        assert await settle(connection, Batch(batch, world.who, state)) == then

    assert world.state(batch) == then


async def test_a_batch_is_ready_beside_a_host_at_rest(pool: AsyncConnectionPool, world: World) -> None:
    batch = world.batch(None, None)
    world.set_item(batch, 1, state="prepared")
    world.set_item(batch, 2, wait_until=datetime.now(UTC) + timedelta(hours=20))

    async with pool.connection() as connection:
        assert await settle(connection, Batch(batch, world.who, "preparing")) == "ready"


async def test_no_state_is_reached_past_the_tables(pool: AsyncConnectionPool, world: World) -> None:
    batch = Batch(world.batch(None), world.who, "preparing")
    async with pool.connection() as connection:
        for was, after in ITEM_NEXT.items():
            for state in ITEM_NEXT.keys() - after:
                with pytest.raises(ValueError, match="no source"):
                    await move(connection, batch, 1, was, state)
        for was_batch, after_batch in BATCH_NEXT.items():
            for state_batch in BATCH_NEXT.keys() - after_batch:
                with pytest.raises(ValueError, match="no batch"):
                    await set_state(connection, Batch(batch.id, world.who, was_batch), state_batch)

    assert world.states(batch.id) == [("waiting", None)]


async def test_two_beats_at_once_start_each_step_once(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(*(world.entry(file=position % 2 == 0) for position in range(8)))

    await asyncio.gather(*(beat(pool, settings, LLM) for _ in range(4)))
    await beat(pool, settings, LLM)

    assert len(world.jobs()) == 8
    assert {row["job_id"] for row in world.rows("SELECT job_id FROM batch_item")} == {
        job["id"] for job in world.jobs()
    }
    assert {state for state, _ in world.states(batch)} == {"fetching", "converting"}


async def test_another_beat_running_does_it_all(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry())

    async with pool.connection() as connection, connection.transaction():
        assert await take_beat(connection)
        assert await beat(pool, settings, LLM) == 0

    assert world.states(batch) == [("waiting", None)]


@pytest.mark.parametrize("file", [False, True], ids=["fetch", "conversion"])
async def test_a_beat_cut_off_leaves_nothing_half_done(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    file: bool,
) -> None:
    # between the job enqueued and the source noted: the worker is killed there
    batch = world.batch(world.entry(file=file))

    async def cut_off(*_: Any, **__: Any) -> None:
        raise asyncio.CancelledError

    with monkeypatch.context() as patched:
        patched.setattr(prepare, "move", cut_off)
        with pytest.raises(asyncio.CancelledError):
            await beat(pool, settings, LLM)
    assert (world.states(batch), world.jobs()) == ([("waiting", None)], [])
    assert world.rows("SELECT FROM conversion") == []

    await beat(pool, settings, LLM)
    assert len(world.jobs()) == 1


async def test_one_source_refused_does_not_undo_the_others(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    refused = world.entry()
    world.file(refused, mime="text/csv", name="lp.csv")
    batch = world.batch(world.entry(), refused, world.entry(url=None), world.entry(file=True))

    await beat(pool, settings, LLM)

    assert world.states(batch) == [
        ("fetching", None),
        ("failed", "not_pdf"),
        ("failed", "no_address"),
        ("converting", None),
    ]


class Coded(Exception):
    code = "too_strange"


PASSING = [
    psycopg.errors.LockNotAvailable("invented"),
    psycopg.errors.DeadlockDetected("invented"),
    RateLimited(3),
    TooManyJobs(5),
    OpenJob(UUID(int=1)),
]


@pytest.mark.parametrize(
    ("error", "code"),
    [(error, None) for error in PASSING] + [(Coded(), "too_strange"), (RuntimeError("Physik"), "unexpected")],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else str(value),
)
async def test_a_refusal_that_passes_is_tried_again_and_a_final_one_ends_the_source(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    code: str | None,
) -> None:
    batch = world.batch(world.entry())

    async def refuse(*_: Any, **__: Any) -> UUID:
        raise error

    with monkeypatch.context() as patched:
        patched.setattr(prepare, "begin_fetch", refuse)
        await beat(pool, settings, LLM)

    if code is None:
        assert (world.states(batch), world.state(batch)) == ([("waiting", None)], "preparing")
        await beat(pool, settings, LLM)
        assert world.states(batch) == [("fetching", None)]
    else:
        assert (world.states(batch), world.state(batch)) == ([("failed", code)], "done")
    assert "Physik" not in caplog.text


async def test_the_limits_of_a_minute_are_the_account_s(
    pool: AsyncConnectionPool, world: World, database_url: str
) -> None:
    limited = make_settings(
        database_url=database_url, batch_jobs_at_once=50, url_imports_per_minute=2, conversions_per_minute=1
    )
    batch = world.batch(*(world.entry() for _ in range(4)), *(world.entry(file=True) for _ in range(3)))

    await beat(pool, limited, LLM)

    # what waits for the fetches' limit holds up no conversion, and the other way round
    assert sorted(job["kind"] for job in world.jobs()) == ["source.convert"] + ["source.fetch_listed"] * 2
    assert [state for state, _ in world.states(batch)].count("waiting") == 4


async def test_a_limit_of_fetches_holds_up_no_conversion_however_many_wait(
    pool: AsyncConnectionPool, world: World, database_url: str
) -> None:
    limited = make_settings(database_url=database_url, batch_jobs_at_once=50, url_imports_per_minute=1)
    batch = world.batch(*(world.entry() for _ in range(25)), world.entry(file=True))

    await beat(pool, limited, LLM)

    assert world.states(batch)[25] == ("converting", None)
    assert sorted(job["kind"] for job in world.jobs()) == ["source.convert", "source.fetch_listed"]


async def test_a_step_without_a_job_waits_for_no_place(
    pool: AsyncConnectionPool, settings: Settings, world: World, database_url: str
) -> None:
    narrow = make_settings(database_url=database_url)
    there, failed = world.entry(file=True), world.entry(file=True)
    first = world.batch(there, failed)
    await beat(pool, settings, LLM)
    for position, code in ((1, None), (2, "timed_out")):
        world.converted(world.item(first, position)["conversion_id"], code=code)
    world.rows("UPDATE batch SET state = 'done'")
    world.batch(world.entry())
    await beat(pool, narrow, LLM)
    assert len(world.jobs()) == 1  # the only place is taken

    later = world.batch(there, failed)
    await beat(pool, narrow, LLM)

    # the conversion done is taken; the failed one, to be begun anew, waits for the place
    assert world.states(later) == [("converting", None), ("waiting", None)]
    assert len(world.jobs()) == 1


async def test_a_conversion_gone_as_it_is_taken_starts_none_without_a_place(
    pool: AsyncConnectionPool, world: World, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # it was there as the page was read, and failed before the source was taken on
    batch = world.batch(world.entry(), world.entry(file=True))
    narrow = make_settings(database_url=database_url)
    await beat(pool, narrow, LLM)

    async def read_before(connection: Any, of: Batch, _: Any, *, limit: int) -> Any:
        return await batches.startable(connection, of, file=True, limit=limit)

    monkeypatch.setattr(prepare, "converted", read_before)
    await beat(pool, narrow, LLM)

    assert world.states(batch) == [("fetching", None), ("waiting", None)]
    assert len(world.jobs()) == 1


async def test_a_beat_moves_few_sources_in_a_transaction_and_all_in_the_end(
    pool: AsyncConnectionPool, settings: Settings, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = [world.entry(file=position >= 60) for position in range(180)]
    batch = world.batch(*sources)
    world.rows("UPDATE batch_item SET state = 'fetching'")
    moved = []
    look_after = beat_module._look_after

    async def counted(*args: Any, **values: Any) -> Any:
        found = await look_after(*args, **values)
        moved.append(found[0])
        return found

    monkeypatch.setattr(beat_module, "_look_after", counted)
    async with pool.connection() as other, other.transaction():
        # those in front are held by somebody else: they take no place of those behind
        await other.execute("SELECT FROM source WHERE file_id IS NULL FOR UPDATE")
        await beat(pool, make_settings(database_url=world.url, conversions_per_minute=1), LLM)

    assert max(moved) <= 50
    states = [state for state, _ in world.states(batch)]
    assert states[:60] == ["fetching"] * 60
    assert states[60:] == ["converting"] + ["waiting"] * 119


async def test_a_beat_says_in_one_line_what_it_did(
    pool: AsyncConnectionPool, world: World, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    limited = make_settings(database_url=database_url, batch_jobs_at_once=50, url_imports_per_minute=1)
    world.batch(*(world.entry() for _ in range(6)))

    with caplog.at_level("INFO", "app.batches.beat"):
        await beat(pool, limited, LLM)
        [line] = [record.getMessage() for record in caplog.records]
        assert "1 source(s) went on, 1 job(s) started" in line and "RateLimited: 1" in line
        caplog.clear()
        world.rows("UPDATE batch SET state = 'done'")
        await beat(pool, limited, LLM)
        assert not caplog.records  # nothing to say


async def test_the_unforeseen_is_logged_with_its_step_and_place(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    world.batch(world.entry())

    async def breaks(*_: Any, **__: Any) -> UUID:
        raise RuntimeError("Physik")

    monkeypatch.setattr(prepare, "begin_fetch", breaks)
    await beat(pool, settings, LLM)

    [warning] = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert "from waiting" in warning and "RuntimeError at test_beat.py:" in warning
    assert "Physik" not in caplog.text


async def test_the_time_of_the_last_beat_moves_only_when_one_came_through(
    pool: AsyncConnectionPool, settings: Settings, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def last() -> float:
        return REGISTRY.get_sample_value("curricarta_beat_timestamp_seconds") or 0.0

    started = time.time()
    await beat(pool, settings, LLM)
    came_through = last()
    assert started <= came_through <= time.time()

    async with pool.connection() as connection, connection.transaction():
        assert await take_beat(connection)  # another's, which may be stuck
        await beat(pool, settings, LLM)

    async def away(*_: Any) -> None:
        raise psycopg.OperationalError("invented")

    monkeypatch.setattr(beat_module, "next_batch", away)
    with pytest.raises(psycopg.OperationalError):
        await beat(pool, settings, LLM)
    assert last() == came_through


async def test_a_batch_takes_no_more_room_than_it_is_given(
    pool: AsyncConnectionPool, world: World, database_url: str
) -> None:
    narrow = make_settings(database_url=database_url)
    first, second = (world.batch(*(world.entry() for _ in range(3))) for _ in range(2))
    began = []

    for _ in range(6):
        await beat(pool, narrow, LLM)
        [job] = world.jobs()  # one of both together
        [row] = world.rows("SELECT batch_id FROM batch_item WHERE job_id = %s", job["id"])
        began.append(row["batch_id"])
        world.end(job["id"], "failed", code="robots_forbidden")
    await beat(pool, narrow, LLM)

    assert began == [first, second] * 3  # they take turns
    assert (world.state(first), world.state(second)) == ("done", "done")


async def test_a_host_that_rests_holds_no_other_source(
    pool: AsyncConnectionPool, settings: Settings, world: World, database_url: str
) -> None:
    batch = world.batch(world.entry(), world.entry(), world.entry(host="anderswo.example"))
    one = make_settings(database_url=database_url)
    await beat(pool, one, LLM)
    [job] = world.jobs()
    world.end(job["id"], "failed", code="host_resting", host=HOST)

    await beat(pool, settings, LLM)

    # the second of the same host was not even asked: it would have met the rest as well
    assert world.states(batch) == [
        ("waiting", "host_resting"),
        ("waiting", "host_resting"),
        ("fetching", None),
    ]
    assert len(world.jobs()) == 1
    waits = world.rows(
        "SELECT rests, wait_until - now() AS wait FROM batch_item WHERE code IS NOT NULL ORDER BY position"
    )
    # the host named no time: ten minutes at the least; it counts for the one that was refused
    assert [row["rests"] for row in waits] == [1, 0]
    assert timedelta(minutes=9) < waits[0]["wait"] <= timedelta(minutes=10)
    assert timedelta(minutes=9) < waits[1]["wait"] <= timedelta(minutes=10)


async def test_a_host_that_says_how_long_it_rests_is_left_alone_as_long(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry())
    await beat(pool, settings, LLM)
    world.rows("INSERT INTO host_throttle (host, next_at) VALUES (%s, now() + interval '20 hours')", HOST)
    world.end(world.jobs()[0]["id"], "failed", code="host_resting", host=HOST)

    await beat(pool, settings, LLM)

    [row] = world.rows("SELECT wait_until - now() AS wait FROM batch_item")
    assert timedelta(hours=19) < row["wait"] <= timedelta(hours=20)
    assert world.states(batch) == [("waiting", "host_resting")]


async def test_a_rest_seen_late_lasts_ten_minutes_all_the_same(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    # no worker ran for a while after the fetch met its host at rest
    batch = world.batch(world.entry())
    await beat(pool, settings, LLM)
    world.end(world.jobs()[0]["id"], "failed", code="host_resting", host=HOST)
    world.rows("UPDATE job SET finished_at = finished_at - interval '11 minutes'")

    await beat(pool, settings, LLM)

    [row] = world.rows("SELECT wait_until - now() AS wait FROM batch_item")
    assert timedelta(minutes=9) < row["wait"] <= timedelta(minutes=10)
    assert world.states(batch) == [("waiting", "host_resting")]


async def test_a_source_whose_host_rests_goes_on_when_it_may(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry())
    for rested in range(1, 6):
        await beat(pool, settings, LLM)
        [job] = world.jobs()
        world.end(job["id"], "failed", code="host_resting", host=HOST)
        await beat(pool, settings, LLM)
        assert (world.item(batch)["rests"], world.jobs()) == (rested, [])
        # the time passes
        minutes = timedelta(minutes=1 + 10 * 2 ** (rested - 1))
        world.rows("UPDATE job SET finished_at = finished_at - %s", minutes)
        world.rows("UPDATE batch_item SET wait_until = wait_until - %s", minutes)

    # five times met at rest: enough
    assert (world.states(batch), world.state(batch)) == ([("failed", "host_resting")], "done")


async def test_a_retry_counts_the_rests_anew(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry(), None, state="held", held_code="cap_reached", cap_tokens=5)
    world.set_item(batch, 1, state="failed", code="host_resting", rests=5)
    world.set_item(batch, 2, state="failed", code="lost")

    async with pool.connection() as connection:
        assert await retry_batch(connection, batch)

    item = world.item(batch)
    assert (item["state"], item["code"], item["rests"], item["wait_until"]) == ("waiting", None, 0, None)
    # without an entry and a document there is nothing to go on from
    assert world.states(batch)[1] == ("failed", "lost")
    [row] = world.rows("SELECT state, held_code, cap_tokens FROM batch")
    assert row == {"state": "preparing", "held_code": None, "cap_tokens": None}


async def test_a_retry_goes_on_from_the_last_step_finished(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(*(world.entry(file=True) for _ in range(4)))
    await beat(pool, settings, LLM)
    for position in (1, 2, 4):
        world.converted(world.item(batch, position)["conversion_id"])
    world.converted(world.item(batch, 3)["conversion_id"], code="timed_out")
    world.set_item(batch, 1, document_id=world.document(batch, 1), expected_tokens=7)
    for position in range(1, 5):
        world.set_item(batch, position, state="failed", code="crashed")
    world.file(world.item(batch, 4)["source_id"])  # the entry holds another file now
    world.rows("UPDATE batch SET state = 'done'")

    async with pool.connection() as connection:
        assert await retry_batch(connection, batch)

    assert [state for state, _ in world.states(batch)] == ["prepared", "converting", "waiting", "waiting"]
    assert world.item(batch, 1)["expected_tokens"] == 7
    assert [world.item(batch, position)["conversion_id"] is None for position in range(1, 5)] == [
        False,
        False,
        True,
        True,
    ]
    # a failed conversion is asked anew, and what is converted is reckoned for the settings of now
    await beat(pool, settings, LLM)
    assert sorted(job["kind"] for job in world.jobs()) == ["batch.reckon"] * 2 + ["source.convert"] * 2


@pytest.mark.parametrize("state", ["preparing", "running", "cancelled"])
async def test_a_batch_under_way_or_cancelled_takes_no_retry(
    pool: AsyncConnectionPool, world: World, state: str
) -> None:
    batch = world.batch(world.entry(), state=state, cap_tokens=5)
    world.set_item(batch, state="failed", code="crashed")

    async with pool.connection() as connection:
        assert not await retry_batch(connection, batch)

    assert (world.states(batch), world.state(batch)) == ([("failed", "crashed")], state)


async def test_a_conversion_read_before_is_not_paid_for_again(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    sources = [world.entry(file=True) for _ in range(3)]
    batch = world.batch(*sources)
    await beat(pool, settings, LLM)
    for position in range(1, 4):
        world.converted(world.item(batch, position)["conversion_id"])
    world.document(batch, 1, read=True)
    world.document(batch, 2)  # begun, never checked to its end
    world.document(batch, 3, read=True, mem_iri="https://example.org/mem/plan-1")

    await beat(pool, settings, LLM)
    # a batch later: the conversion is there, nothing is started for it
    later = world.batch(sources[0])
    await beat(pool, settings, LLM)

    assert world.states(batch) == [("skipped", "has_document"), ("reckoning", None), ("reckoning", None)]
    assert world.states(later) == [("skipped", "has_document")]
    assert {job["kind"] for job in world.jobs()} == {"batch.reckon"}
    assert world.state(later) == "done"


async def test_a_conversion_another_asked_for_is_followed(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    source = world.entry(file=True)
    first = world.batch(source)
    await beat(pool, settings, LLM)
    second = world.batch(source)
    await beat(pool, settings, LLM)

    assert len(world.jobs()) == 1
    assert world.item(second)["conversion_id"] == world.item(first)["conversion_id"]
    assert world.item(second)["job_id"] is None  # not the second's to cancel

    world.converted(world.item(first)["conversion_id"], code="needs_ocr")
    await beat(pool, settings, LLM)
    assert world.states(first) == world.states(second) == [("failed", "needs_ocr")]


async def test_what_a_beat_reads_of_a_batch_at_rest_does_not_grow_with_it(
    pool: AsyncConnectionPool, settings: Settings, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    batch = world.batch(*(None for _ in range(250)), state="ready")
    source = world.entry()
    world.rows("UPDATE batch_item SET state = 'skipped' WHERE position > 1")
    world.set_item(batch, 1, source_id=source, wait_until=datetime.now(UTC) + timedelta(days=1))
    read: list[int] = []
    original = batches.items_of
    monkeypatch.setattr(batches, "items_of", lambda *a, **v: _counting(original, read, *a, **v))

    assert await beat(pool, settings, LLM) == 0

    assert sum(read) == 0


async def _counting(original: Any, read: list[int], *args: Any, **values: Any) -> Any:
    found = await original(*args, **values)
    read.append(len(found))
    return found
