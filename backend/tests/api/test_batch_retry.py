"""A batch's failed sources taken up again, which leads to another release (plan M4v B4)."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.batch_client import (
    Editor,
    act,
    an_editor,
    client_for,
    detail,
    extractions,
    refused,
    release,
    released,
    run_beat,
)

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def test_a_retry_goes_on_where_it_failed(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 100, 100, state="held", held_code="cap_reached", cap_tokens=300)
    world.set_item(batch, 1, state="failed", code="crashed", document_id=world.document(batch, 1))
    world.set_item(batch, 2, state="failed", code="timed_out")

    answer = act(client, batch, "retry", who)

    assert (answer.status_code, answer.json()["state"]) == (200, "preparing")
    assert [state for state, _ in world.states(batch)] == ["prepared", "converting", "prepared"]
    [audit] = world.rows("SELECT actor_id, details FROM audit_log WHERE action = 'batch.retry'")
    assert audit == {"actor_id": world.who, "details": {"sources": 2}}


def test_a_retry_asks_for_a_new_release(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")
    assert release(client, batch, who).status_code == 200
    run_beat(world)
    [job] = world.jobs()
    world.spend(job["id"], 60)
    world.end(job["id"], "failed", code="crashed")
    run_beat(world)
    assert world.state(batch) == "done"

    again = act(client, batch, "retry", who).json()
    run_beat(world)

    assert again["spending"] == {
        "cap_tokens": None,
        "spent_tokens": 60,
        "reserved_tokens": 0,
        "left_tokens": None,
    }
    assert (world.state(batch), extractions(world)) == ("ready", 1)
    # the cap counts over the batch's whole life: what it spent is in the proposal
    assert detail(client, batch, who)["proposal"]["tokens"] == 260
    assert release(client, batch, who).status_code == 200
    run_beat(world)
    assert extractions(world) == 2


@pytest.mark.parametrize("state", ["preparing", "running", "cancelled"])
def test_a_batch_under_way_is_not_retried(client: TestClient, editor: Editor, state: str) -> None:
    world, who = editor
    batch = world.prepared(100, state=state, cap_tokens=5)
    world.set_item(batch, state="failed", code="crashed")

    assert refused(act(client, batch, "retry", who)) == (409, "not_ready")
    assert world.states(batch) == [("failed", "crashed")]


def test_a_batch_is_not_retried_while_one_of_its_sources_is_read(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 100, state="held", held_code="cap_reached", cap_tokens=300)
    world.set_item(batch, 1, state="failed", code="crashed")
    world.set_item(batch, 2, state="extracting")

    assert refused(act(client, batch, "retry", who)) == (409, "still_reading")
    assert released(world, batch)["cap_tokens"] == 300


def test_a_retry_with_nothing_to_take_up_leaves_the_release(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 100, state="held", held_code="cap_reached", cap_tokens=300)
    world.set_item(batch, 1, state="failed", code="lost", source_id=None)

    assert refused(act(client, batch, "retry", who)) == (409, "nothing_to_retry")
    assert (released(world, batch)["state"], released(world, batch)["cap_tokens"]) == ("held", 300)


def test_a_batch_done_is_not_opened_again_beside_three_open_ones(client: TestClient, editor: Editor) -> None:
    world, who = editor
    done = [world.prepared(100, state="done") for _ in range(2)]
    for batch in done:
        world.set_item(batch, state="failed", code="crashed")
    for _ in range(2):
        world.batch(world.entry())

    async def together() -> list[Any]:
        return await asyncio.gather(*(asyncio.to_thread(act, client, batch, "retry", who) for batch in done))

    answers = asyncio.run(together())

    assert sorted(answer.status_code for answer in answers) == [200, 409]
    [refusal] = [answer for answer in answers if answer.status_code == 409]
    assert refused(refusal) == (409, "too_many_batches")
    assert sorted(world.state(batch) for batch in done) == ["done", "preparing"]
    # one of the three open ones is no fourth
    [again] = [batch for batch in done if world.state(batch) == "preparing"]
    world.rows("UPDATE batch SET state = 'ready' WHERE id = %s", again)
    world.set_item(again, state="failed", code="crashed")
    assert act(client, again, "retry", who).status_code == 200
