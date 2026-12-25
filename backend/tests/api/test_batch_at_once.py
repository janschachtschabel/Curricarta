"""Two acts on a batch at once, or an act beside the beat: one wins, the other gets its code, and nothing
is spent twice (plan M4v B4)."""

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.batch_client import (
    Editor,
    act,
    an_editor,
    client_for,
    extractions,
    refused,
    release,
    released,
    run_beat,
)
from tests.batches.made import World

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def held_together(
    world: World, batch: UUID, *asked: Callable[[], Any], meanwhile: Callable[[], object] = lambda: None
) -> list[Any]:
    """The answers of ``asked``, each sent while another transaction holds the batch; it lets go once all of
    them wait and ``meanwhile`` is done."""

    async def run() -> list[Any]:
        async with await psycopg.AsyncConnection.connect(world.url) as holding:
            await holding.execute("SELECT FROM batch WHERE id = %s FOR UPDATE", (batch,))
            async with await psycopg.AsyncConnection.connect(world.url, autocommit=True) as look:
                sent = []
                for ask in asked:
                    sent.append(asyncio.create_task(asyncio.to_thread(ask)))
                    for _ in range(200):
                        cursor = await look.execute(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                            " AND wait_event_type = 'Lock'"
                        )
                        found = await cursor.fetchone()
                        if found is not None and found[0] == len(sent):
                            break
                        await asyncio.sleep(0.05)
                    else:
                        raise AssertionError("a request never waited for the batch")
            await asyncio.to_thread(meanwhile)
            await holding.rollback()
            return await asyncio.gather(*sent)

    return asyncio.run(run(), loop_factory=asyncio.SelectorEventLoop)


def test_of_two_releases_at_once_one_wins(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")

    answers = held_together(
        world, batch, *(lambda cap=cap: release(client, batch, who, cap) for cap in (200, 900))
    )

    assert sorted(answer.status_code for answer in answers) == [200, 409]
    [won] = [answer.json() for answer in answers if answer.status_code == 200]
    [lost] = [answer for answer in answers if answer.status_code == 409]
    assert lost.json()["code"] == "not_ready"
    assert released(world, batch)["cap_tokens"] == won["spending"]["cap_tokens"]
    assert len(world.rows("SELECT id FROM audit_log WHERE action = 'batch.release'")) == 1
    run_beat(world)
    assert extractions(world) == 1


@pytest.mark.parametrize("first", ["release", "cancel"])
def test_a_release_beside_a_cancel_spends_nothing_after_it(
    client: TestClient, editor: Editor, first: str
) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")
    acts: dict[str, Callable[[], Any]] = {
        "release": lambda: release(client, batch, who),
        "cancel": lambda: act(client, batch, "cancel", who),
    }
    order = [first, *(name for name in acts if name != first)]

    answers = dict(zip(order, held_together(world, batch, *(acts[name] for name in order)), strict=True))

    assert answers["cancel"].status_code == 200
    if first == "cancel":
        assert refused(answers["release"]) == (409, "not_ready")
    else:
        assert answers["release"].status_code == 200
    run_beat(world)
    assert (world.state(batch), extractions(world)) == ("cancelled", 0)


def test_of_two_retries_at_once_one_wins(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="done")
    world.set_item(batch, state="failed", code="crashed")

    answers = held_together(world, batch, *(lambda: act(client, batch, "retry", who) for _ in range(2)))

    assert sorted(answer.status_code for answer in answers) == [200, 409]
    assert len(world.rows("SELECT id FROM audit_log WHERE action = 'batch.retry'")) == 1


def test_a_retry_beside_the_beat_takes_each_step_once(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 100, state="held", held_code="cap_reached", cap_tokens=50)
    world.set_item(batch, 1, state="failed", code="crashed")

    async def both() -> list[Any]:
        return await asyncio.gather(
            *(asyncio.to_thread(run_beat, world) for _ in range(3)),
            asyncio.to_thread(act, client, batch, "retry", who),
        )

    answer = asyncio.run(both())[-1]
    run_beat(world)

    assert answer.status_code == 200
    assert [job["kind"] for job in world.jobs()] == ["batch.reckon"]
    assert (extractions(world), released(world, batch)["cap_tokens"]) == (0, None)


@pytest.mark.parametrize(
    "gone",
    [
        "DELETE FROM role_grant WHERE account_id = %s",
        "UPDATE account SET disabled_at = now() WHERE id = %s",
    ],
)
@pytest.mark.parametrize("what", ["release", "retry"])
def test_a_role_taken_away_meanwhile_releases_nothing(
    client: TestClient, editor: Editor, gone: str, what: str
) -> None:
    # signed in as an editor, and none any more once it is the request's turn
    world, who = editor
    batch = world.prepared(100, 100, state="ready")
    world.set_item(batch, 2, state="failed", code="crashed")

    acts = {"release": lambda: release(client, batch, who), "retry": lambda: act(client, batch, "retry", who)}

    [answer] = held_together(world, batch, acts[what], meanwhile=lambda: world.rows(gone, world.who))

    assert refused(answer) == (403, "not_editor")
    assert (released(world, batch)["state"], released(world, batch)["cap_tokens"]) == ("ready", None)
