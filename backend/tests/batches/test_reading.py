"""The beat takes a source from its conversion to its reckoning and, once the batch is released, to its
extraction (plan M4v B3): nothing starts past the cap, and what held a batch is told apart. The jobs are ended
by hand here; test_cap_runs.py and test_batch_whole.py run them."""

import asyncio
from typing import Any
from uuid import UUID

import pytest
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.settings import Settings
from app.db.batch_budget import Proposed, proposed_cap
from app.db.batch_state import cancel_batch
from app.db.nodes import lock_tree
from app.jobs.queue import account_lane, claim, enqueue
from app.pipeline.extraction import unique_key
from tests.batches.made import LLM, World
from tests.llm.test_client import llm_settings
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]


@pytest.fixture
def unlimited(world: World) -> None:
    world.quota(None)


def jobs_of(world: World, kind: str = "batch.extract") -> list[dict[str, Any]]:
    return [job for job in world.jobs() if job["kind"] == kind]


async def test_a_source_converted_is_reckoned_and_then_prepared(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.batch(world.entry(file=True))
    await beat(pool, settings, LLM)
    world.converted(world.item(batch)["conversion_id"])

    await beat(pool, settings, LLM)

    [job] = world.jobs()
    item = world.item(batch)
    assert (item["state"], item["job_id"], job["kind"]) == ("reckoning", job["id"], "batch.reckon")
    assert job["payload"] == {"batch_id": str(batch), "position": 1}
    assert job["lane"] == account_lane(world.who)

    world.reckoned(batch, code="reads_in_windows")
    world.end(job["id"])
    await beat(pool, settings, LLM)

    # its figures stand, and what they are not sure of; nothing is read before a release
    assert (world.states(batch), world.state(batch)) == ([("prepared", "reads_in_windows")], "ready")
    assert (world.item(batch)["expected_tokens"], world.jobs()) == (100, [])


async def test_a_reckoning_that_made_nothing_ends_its_source(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.prepared(100, 100)
    world.rows("UPDATE batch_item SET state = 'converting', expected_tokens = NULL")
    await beat(pool, settings, LLM)
    first, second = world.jobs()
    world.end(first["id"], "failed", code="unknown_sector")
    world.rows("DELETE FROM job WHERE id = %s", second["id"])

    await beat(pool, settings, LLM)

    assert world.states(batch) == [("failed", "unknown_sector"), ("failed", "lost")]


async def test_another_model_reckons_anew(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    ready, running = world.prepared(100, state="ready"), world.prepared(100, state="running", cap_tokens=999)
    dearer = llm_settings(llm_output_weight=9)

    await beat(pool, settings, dearer)

    # a release waits for the new figures: the batch is no longer ready; and the one released waits for
    # another: nobody released a token at this price
    assert (world.state(ready), world.state(running)) == ("preparing", "held")
    assert world.held(running) == "price_changed"
    assert {job["kind"] for job in world.jobs()} == {"batch.reckon"}
    for batch in (ready, running):
        item = world.item(batch)
        assert (item["state"], item["expected_tokens"], item["reckoned_for"]) == ("reckoning", None, None)
        assert item["conversion_id"] is not None


async def test_a_model_changed_under_a_running_batch_waits_for_a_new_release(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, 100, state="running", cap_tokens=999)
    await beat(pool, settings, LLM)
    [first, _] = jobs_of(world)
    dearer = llm_settings(llm_output_weight=9)
    world.set_item(batch, 2, state="prepared", job_id=None)

    await beat(pool, settings, dearer)
    assert (world.state(batch), world.held(batch)) == ("held", "price_changed")
    # the source under way goes to its end, and is not told to have run out of money
    world.read(world.item(batch)["document_id"])
    world.end(first["id"])
    await beat(pool, settings, dearer)
    assert [state for state, _ in world.states(batch)] == ["done", "reckoning"]
    assert (world.state(batch), world.held(batch)) == ("held", "price_changed")


async def test_a_batch_whose_release_names_no_price_begins_nothing(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, state="running", cap_tokens=999, released_for=None)

    await beat(pool, settings, LLM)

    assert (world.held(batch), world.jobs()) == ("price_changed", [])


async def test_no_source_is_read_by_stale_figures(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    unlimited: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # nor is its batch held by them, where its reckoning cannot begin yet
    async def none_begun(*_: object) -> tuple[int, bool]:
        return 0, False

    monkeypatch.setattr("app.batches.beat.reckon_next", none_begun)
    fits, too_dear = (world.prepared(tokens, state="running", cap_tokens=999) for tokens in (100, 5_000))
    world.rows("UPDATE batch_item SET reckoned_for = 'an earlier release of the vocabulary'")

    await beat(pool, settings, LLM)

    assert (world.state(fits), world.state(too_dear), world.jobs()) == ("running", "running", [])


async def test_a_new_release_of_the_vocabulary_reckons_anew(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    batch = world.prepared(100, state="ready")
    world.set_item(batch, reckoned_for="gpt-6-luna|0.1|5|16000|-1")

    await beat(pool, settings, LLM)

    assert world.states(batch) == [("reckoning", None)]


async def test_a_worker_with_a_smaller_pool_leaves_the_figures_as_they_are(
    pool: AsyncConnectionPool, database_url: str, world: World
) -> None:
    batch = world.prepared(100, state="ready")
    small = make_settings(database_url=database_url, batch_jobs_at_once=50, db_pool_max_size=2)

    await beat(pool, small, LLM)

    assert (world.states(batch), world.state(batch)) == ([("prepared", None)], "ready")


async def test_a_released_source_is_read_as_its_account_s_document(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, state="running", cap_tokens=1_000)
    world.set_item(batch, regions=["DE-NW"])

    await beat(pool, settings, LLM)

    [job], item = world.jobs(), world.item(batch)
    [document] = world.rows("SELECT * FROM document")
    assert (item["state"], item["job_id"], item["document_id"]) == ("extracting", job["id"], document["id"])
    assert (document["owner_id"], document["regions"]) == (world.who, ["DE-NW"])
    assert (document["source_id"], document["conversion_id"]) == (item["source_id"], item["conversion_id"])
    assert (job["kind"], job["unique_key"]) == ("batch.extract", unique_key(document["id"]))
    assert job["payload"] == {"document_id": str(document["id"])}
    assert world.rows("SELECT * FROM batch_job") == [{"job_id": job["id"], "batch_id": batch, "position": 1}]
    assert world.rows("SELECT * FROM publication") == []
    [audit] = world.rows("SELECT action, details FROM audit_log")
    assert (audit["action"], audit["details"]["batch"]) == ("document.create", str(batch))

    world.read(document["id"])
    world.end(job["id"])
    await beat(pool, settings, LLM)
    assert (world.states(batch), world.state(batch)) == ([("done", None)], "done")
    assert world.rows("SELECT * FROM publication") == []


async def test_nothing_starts_past_the_cap(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(1_001, 2_000, state="running", cap_tokens=1_000)

    await beat(pool, settings, LLM)

    assert (world.states(batch), world.jobs()) == ([("prepared", None)] * 2, [])
    assert (world.state(batch), world.held(batch)) == ("held", "cap_reached")
    assert world.rows("SELECT id FROM document") == []


async def test_a_source_is_begun_only_with_the_room_its_requests_hold(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    # its watch would end it after X1 was paid
    batch = world.prepared(600, room=401, state="running", cap_tokens=1_000)
    await beat(pool, settings, LLM)
    assert (world.held(batch), world.jobs()) == ("cap_reached", [])

    world.raise_cap(batch, 1_001)
    await beat(pool, settings, LLM)
    assert world.states(batch) == [("extracting", None)]


async def test_beside_a_source_under_way_its_room_is_left_free(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(300, 300, room=250, state="running", cap_tokens=1_000)

    await beat(pool, settings, LLM)

    assert [state for state, _ in world.states(batch)] == ["extracting", "prepared"]


async def test_what_a_source_s_requests_hold_already_is_not_kept_free_twice(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(300, 300, room=250, state="running", cap_tokens=1_000)
    await beat(pool, settings, LLM)
    [first] = jobs_of(world)
    world.reserve(first["id"], 200)
    world.raise_cap(batch, 1_100)

    await beat(pool, settings, LLM)
    # 900 are left; the first needs 300 and 50 more of room, the second 550
    assert [state for state, _ in world.states(batch)] == ["extracting", "extracting"]


async def proposed(pool: AsyncConnectionPool, batch: UUID) -> int | None:
    async with pool.connection() as connection:
        found = await proposed_cap(connection, batch)
    return None if found is None else found.tokens


async def stopped(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    *,
    spent: int,
    read: tuple[int, int] | None,
    whole: int = 0,
) -> UUID:
    """A batch of one source, 300 expected, 600 at its dearest, 50 of room, that its cap stopped after it
    ``spent`` so much and ``read`` so many units, the second done."""
    batch = world.prepared(300, room=50, state="running", cap_tokens=400)
    world.set_item(batch, whole_tokens=whole)
    await beat(pool, settings, LLM)
    [job] = jobs_of(world)
    world.spend(job["id"], spent)
    if read is not None:
        world.read_in_part(world.item(batch)["document_id"], *read)
    world.end(job["id"], "failed", code="batch_cap")
    await beat(pool, settings, LLM)
    assert (world.held(batch), world.states(batch)) == ("cap_reached", [("prepared", "batch_cap")])
    return batch


@pytest.mark.parametrize(
    ("spent", "read", "whole", "expected", "dearest"),
    [
        (200, (3, 2), 0, 100, 200),  # as reckoned: what was read counts once
        (900, (3, 2), 0, 100, 200),  # far dearer than reckoned: what is open counts all the same
        (900, (3, 2), 70, 170, 270),  # the first requests of the new job read the document whole again
        (900, (3, 2), 500, 300, 600),  # never more than the source anew
        (900, (3, 3), 70, 0, 0),
        (200, None, 0, 300, 600),  # nobody knows yet how much is open
        (900, (3, 0), 0, 300, 600),
    ],
)
async def test_the_open_units_of_a_source_count_whatever_it_spent(
    pool: AsyncConnectionPool,
    settings: Settings,
    world: World,
    unlimited: None,
    spent: int,
    read: tuple[int, int] | None,
    whole: int,
    expected: int,
    dearest: int,
) -> None:
    batch = await stopped(pool, settings, world, spent=spent, read=read, whole=whole)

    room = 50 if dearest else 0  # nothing is asked any more of one read whole
    assert await proposed(pool, batch) == spent + dearest + room

    # the foresight begins it only where as much is left
    if expected:
        world.raise_cap(batch, spent + expected + room - 1)
        await beat(pool, settings, LLM)
        assert (world.held(batch), jobs_of(world)) == ("cap_reached", [])
    world.raise_cap(batch, spent + expected + room)
    await beat(pool, settings, LLM)
    assert world.states(batch) == [("extracting", None)]


@pytest.mark.parametrize(
    "missing",
    [
        {"state": "waiting", "expected_tokens": None, "unfavourable_tokens": None, "reckoned_for": None},
        {"unfavourable_tokens": None},
        {"room_tokens": None},
        {"whole_tokens": None},
        {"price": None},
        {"reckoned_for": None},
        {"price": "openai|another|0.1|5", "reckoned_for": "openai|another|0.1|5|16000"},
        {"reckoned_for": "openai|gpt-6-luna|0.1|5|an earlier release of the vocabulary"},
    ],
)
async def test_no_cap_is_proposed_while_a_source_is_without_figures(
    pool: AsyncConnectionPool, world: World, missing: dict[str, Any]
) -> None:
    batch = world.prepared(300, 500, state="ready")
    assert await proposed(pool, batch) == 1_600
    world.set_item(batch, 2, **missing)
    assert await proposed(pool, batch) is None

    # one at its end needs none
    world.set_item(batch, 2, state="failed", code="lost")
    assert await proposed(pool, batch) == 600


async def test_the_cap_is_proposed_for_the_price_the_worker_wrote(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(300, state="ready")
    world.set_item(batch, price="as the worker wrote it")
    async with pool.connection() as connection:
        assert await proposed_cap(connection, batch) == Proposed(600, 600, "as the worker wrote it")
        world.set_item(batch, state="skipped")
        assert await proposed_cap(connection, batch) is None  # nothing left to release


async def test_the_cap_proposed_reaches_for_each_source_at_its_dearest(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(300, 500, state="ready")
    world.set_item(batch, 1, room_tokens=90)
    world.set_item(batch, 2, room_tokens=70)
    cap = await proposed(pool, batch)
    assert cap == 600 + 1_000 + 90

    world.raise_cap(batch, cap)
    for position, spends in ((1, 600), (2, 1_000)):
        await beat(pool, settings, LLM)
        assert world.states(batch)[position - 1] == ("extracting", None)
        [job] = jobs_of(world)[:1]
        world.spend(job["id"], spends)
        world.read(world.item(batch, position)["document_id"])
        world.end(job["id"])
        if position == 1:  # over the batch's life: what is spent stays in it
            await beat(pool, settings, LLM)
            assert await proposed(pool, batch) == 600 + 1_000 + 70
    await beat(pool, settings, LLM)
    assert world.state(batch) == "done"


async def test_a_document_deleted_while_its_batch_goes_on_waits_for_no_beat(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    # reckoned anew with its document, the source goes on to "prepared" and then is read: in two transactions,
    # or the beat would hold the source's row and wait for the document's tree, the deletion the other way
    # round
    batch = world.prepared(100, state="running", cap_tokens=999)
    document = world.document(batch)
    world.set_item(batch, state="reckoning", document_id=document)
    async with pool.connection() as connection, connection.transaction():
        await lock_tree(connection, document)
        beating = asyncio.create_task(beat(pool, settings, LLM))
        async with asyncio.timeout(10):
            while not world.rows(
                "SELECT pid FROM pg_stat_activity WHERE wait_event_type = 'Lock'"
                " AND datname = current_database()"
            ):
                await asyncio.sleep(0.01)
        await connection.execute("SET LOCAL lock_timeout = '500ms'")
        await connection.execute("DELETE FROM document WHERE id = %s", (document,))
    await beating


async def test_a_smaller_one_goes_before_a_batch_is_held(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(900, 700, 300, state="running", cap_tokens=1_000)

    await beat(pool, settings, LLM)
    # what the first under way is still expected to spend is taken: the third does not fit beside, 100 would
    assert [state for state, _ in world.states(batch)] == ["extracting", "prepared", "prepared"]
    [first] = jobs_of(world)
    world.spend(first["id"], 600)
    world.read(world.item(batch, 1)["document_id"])
    world.end(first["id"])

    await beat(pool, settings, LLM)
    # 400 are left: the second waits, the smaller third goes, and the batch is not held beside it
    assert [state for state, _ in world.states(batch)] == ["done", "prepared", "extracting"]
    assert world.state(batch) == "running"
    [third] = jobs_of(world)
    world.spend(third["id"], 200)
    world.read(world.item(batch, 3)["document_id"])
    world.end(third["id"])

    await beat(pool, settings, LLM)
    assert (world.state(batch), world.held(batch)) == ("held", "cap_reached")
    assert world.states(batch)[1] == ("prepared", None)


async def test_two_documents_are_not_begun_together_where_the_cap_holds_one(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(600, 600, 400, state="running", cap_tokens=1_000)

    await beat(pool, settings, LLM)

    assert [state for state, _ in world.states(batch)] == ["extracting", "prepared", "extracting"]


async def test_a_batch_waits_for_what_is_still_under_way_before_it_is_held(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(2_000, 100, state="running", cap_tokens=1_000)
    world.set_item(batch, 2, state="converting", reckoned_for=None, expected_tokens=None)

    await beat(pool, settings, LLM)
    assert (world.state(batch), world.states(batch)[1]) == ("running", ("reckoning", None))

    world.reckoned(batch, 2)
    world.end(world.jobs()[0]["id"])
    await beat(pool, settings, LLM)
    assert (world.state(batch), world.states(batch)[1]) == ("running", ("extracting", None))


@pytest.mark.parametrize(
    ("code", "held"),
    [
        ("batch_cap", "cap_reached"),
        ("budget_exhausted", "no_budget"),
        ("run_over_budget", "no_budget"),
        ("price_changed", "price_changed"),
    ],
)
async def test_a_cap_raised_goes_on_with_the_same_document(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None, code: str, held: str
) -> None:
    batch = world.prepared(500, 100, state="running", cap_tokens=550)
    await beat(pool, settings, LLM)
    [job] = world.jobs()
    document = world.item(batch)["document_id"]
    world.spend(job["id"], 450)
    world.read_in_part(document, 10, 9)
    world.end(job["id"], "failed", code=code)

    await beat(pool, settings, LLM)
    # held at once: the second, which would still fit, is not begun
    assert (world.state(batch), world.held(batch)) == ("held", held)
    assert (world.states(batch), world.jobs()) == ([("prepared", code), ("prepared", None)], [])

    # 200 are left then: enough for the 50 still expected of the first, not for its 500 anew
    world.raise_cap(batch, 650)
    await beat(pool, settings, LLM)
    again, other = jobs_of(world)
    assert again["payload"] == {"document_id": str(document)}
    assert again["unique_key"] == unique_key(document)
    assert world.item(batch)["document_id"] == document
    assert other["id"] != again["id"]
    # both attempts are the batch's to pay
    assert [row["position"] for row in world.rows("SELECT position FROM batch_job ORDER BY position")] == [
        1,
        1,
        2,
    ]


async def test_an_account_without_budget_holds_the_batch_and_makes_no_document(
    pool: AsyncConnectionPool, settings: Settings, world: World
) -> None:
    world.quota(0)
    batch = world.prepared(100, state="running", cap_tokens=1_000)

    await beat(pool, settings, LLM)

    assert (world.state(batch), world.held(batch)) == ("held", "no_budget")
    assert (world.states(batch), world.jobs()) == ([("prepared", None)], [])
    assert world.rows("SELECT id FROM document") == []


async def test_as_many_starts_as_an_account_may_make_and_the_rest_wait(
    pool: AsyncConnectionPool, world: World, database_url: str, unlimited: None
) -> None:
    few = make_settings(database_url=database_url, batch_jobs_at_once=50, max_jobs_in_flight=2)
    batch = world.prepared(10, 10, 10, state="running", cap_tokens=1_000)

    await beat(pool, few, LLM)

    assert [state for state, _ in world.states(batch)] == ["extracting", "extracting", "prepared"]
    assert world.state(batch) == "running"


async def test_an_older_worker_takes_no_extraction_of_a_batch(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    # it would reserve without asking the cap; the kinds it knows are those before this one
    world.prepared(100, state="running", cap_tokens=1_000)
    await beat(pool, settings, LLM)

    async with pool.connection() as connection:
        old = ["extract.run", "extract.repair", "source.convert"]
        assert await claim(connection, "older", old, 60) is None
        assert await claim(connection, "newer", ["batch.extract"], 60) is not None


async def test_a_document_read_meanwhile_is_not_paid_for_again(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, state="running", cap_tokens=1_000)
    world.document(batch, read=True)

    await beat(pool, settings, LLM)

    assert (world.states(batch), world.jobs()) == ([("skipped", "has_document")], [])


async def test_a_document_of_the_batch_someone_extracts_by_hand_is_waited_for(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, state="running", cap_tokens=1_000)
    document = world.document(batch)
    world.set_item(batch, document_id=document)
    async with pool.connection() as connection:
        lane = account_lane(world.who)
        payload = {"document_id": str(document)}
        job = await enqueue(connection, "extract.run", lane, payload, unique_key=unique_key(document))

    await beat(pool, settings, LLM)
    assert (world.states(batch), jobs_of(world)) == ([("prepared", None)], [])
    assert world.state(batch) == "running"

    world.read(document)
    world.end(job)
    await beat(pool, settings, LLM)
    assert world.states(batch) == [("done", None)]


async def test_one_file_of_two_entries_is_read_once(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, 100, state="running", cap_tokens=1_000)
    [file] = world.rows("SELECT file_id FROM source WHERE id = %s", world.item(batch, 1)["source_id"])
    world.rows(
        "UPDATE source SET file_id = %s WHERE id = %s", file["file_id"], world.item(batch, 2)["source_id"]
    )
    world.set_item(batch, 2, conversion_id=world.item(batch, 1)["conversion_id"])

    await beat(pool, settings, LLM)
    assert [state for state, _ in world.states(batch)] == ["extracting", "prepared"]
    [job] = world.jobs()
    world.read(world.item(batch, 1)["document_id"])
    world.end(job["id"])
    await beat(pool, settings, LLM)

    assert world.states(batch) == [("done", None), ("skipped", "has_document")]
    assert len(world.rows("SELECT id FROM document")) == 1


async def test_a_batch_cancelled_while_it_is_read_starts_nothing_more(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, 2_000, state="running", cap_tokens=1_000)
    await beat(pool, settings, LLM)
    [job] = world.jobs()
    async with pool.connection() as connection:
        assert await cancel_batch(connection, batch)

    await beat(pool, settings, LLM)

    assert (world.states(batch), world.jobs()) == ([("skipped", "cancelled")] * 2, [])
    [row] = world.rows("SELECT status FROM job WHERE id = %s", job["id"])
    assert row["status"] == "cancelled"
    assert len(world.rows("SELECT id FROM document")) == 1  # it stays, with what is done


async def test_a_document_that_cannot_be_read_ends_its_source_alone(
    pool: AsyncConnectionPool, settings: Settings, world: World, unlimited: None
) -> None:
    batch = world.prepared(100, 100, state="running", cap_tokens=1_000)
    world.set_item(batch, 1, sector="nirgends")
    draft: UUID = world.document(batch, 2, frozen_at="2026-01-01", iri="https://example.org/doc/1")
    world.set_item(batch, 2, document_id=draft)

    await beat(pool, settings, LLM)

    assert world.states(batch) == [("failed", "unknown_sector"), ("failed", "frozen")]
    assert (world.jobs(), world.state(batch)) == ([], "done")
