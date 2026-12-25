"""A batch asked for again is the one made then (plan M4v B7): a browser repeats a request whose answer was
lost, and by the key the request carries the server knows it."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.batch_client import SCHOOL, Editor, act, an_editor, client_for, make, refused, run_beat
from tests.support import seed_account

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def test_a_request_repeated_makes_no_second_batch(client: TestClient, editor: Editor) -> None:
    world, who = editor
    sources, key = [world.entry(**SCHOOL), world.entry(file=True)], str(uuid4())
    asked = {"sector": "school", "regions": ["DE-NW"], "request_key": key}

    first = make(client, who, *sources, **asked)
    run_beat(world)
    begun = world.jobs()
    again = [make(client, who, *sources, **asked) for _ in range(2)]
    run_beat(world)

    assert first.status_code == 201, first.text
    assert [answer.status_code for answer in again] == [200, 200]
    assert {answer.json()["id"] for answer in again} == {first.json()["id"]}
    assert [one["state"] for one in again[0].json()["items"]] == ["fetching", "converting"]  # as it is now
    assert len(world.rows("SELECT id FROM batch")) == 1
    assert len(world.rows("SELECT id FROM audit_log WHERE action = 'batch.create'")) == 1
    assert world.jobs() == begun


def test_a_request_repeated_is_answered_whatever_became_of_its_batch(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    source, key = world.entry(**SCHOOL), str(uuid4())
    made = make(client, who, source, request_key=key).json()["id"]
    for _ in range(2):
        assert make(client, who, world.entry(**SCHOOL)).status_code == 201

    # with three open, and no fourth to be had
    assert make(client, who, source, request_key=key).status_code == 200
    assert refused(make(client, who, source)) == (409, "too_many_batches")
    # stopped since, and its entry gone
    assert act(client, made, "cancel", who).status_code == 200
    world.rows("DELETE FROM source WHERE id = %s", source)
    answer = make(client, who, source, request_key=key)

    assert (answer.status_code, answer.json()["id"]) == (200, made)
    assert answer.json()["state"] == "cancelled"


@pytest.mark.parametrize("field", ["title", "source_ids", "sector", "regions"])
def test_a_key_stands_for_one_batch_alone(client: TestClient, editor: Editor, field: str) -> None:
    world, who = editor
    one, two = world.entry(**SCHOOL), world.entry(**SCHOOL)
    other: dict[str, Any] = {
        "title": "Chemie", "source_ids": [str(one)], "sector": "school", "regions": ["DE-NW"],
    }  # fmt: skip
    key = str(uuid4())
    assert make(client, who, one, two, request_key=key).status_code == 201

    answer = make(client, who, one, two, **{"request_key": key, field: other[field]})

    assert refused(answer) == (409, "key_taken")
    assert len(world.rows("SELECT id FROM batch")) == 1


def test_another_account_s_key_is_told_to_nobody(client: TestClient, editor: Editor) -> None:
    world, who = editor
    _, theirs = seed_account(world.url, "Andere", ["redaktion"])
    _, admin = seed_account(world.url, "Admin", ["admin"])
    source, key = world.entry(**SCHOOL), str(uuid4())
    made = [make(client, who, source, request_key=key)]

    # the same contents, and others: as if nobody had used it
    made.append(make(client, theirs, source, request_key=key))
    made.append(make(client, admin, source, title="Chemie", request_key=key))

    assert [answer.status_code for answer in made] == [201, 201, 201]
    assert len({answer.json()["id"] for answer in made}) == 3


def test_a_refused_request_leaves_its_key_free(client: TestClient, editor: Editor) -> None:
    world, who = editor
    key, source = str(uuid4()), world.entry()
    assert refused(make(client, who, source, request_key=key)) == (422, "sector_missing")

    assert make(client, who, source, sector="school", request_key=key).status_code == 201


@pytest.mark.parametrize("key", [None, "", "1"])
def test_a_request_without_a_key_makes_nothing(client: TestClient, editor: Editor, key: str | None) -> None:
    world, who = editor

    assert refused(make(client, who, world.entry(**SCHOOL), request_key=key)) == (422, "validation_failed")
    assert world.rows("SELECT id FROM batch") == []


def test_two_at_once_are_one(client: TestClient, editor: Editor) -> None:
    world, who = editor
    source, key = world.entry(**SCHOOL), str(uuid4())
    lock = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"  # app/db/batch_making.py

    async def both() -> list[Any]:
        """Each asked while neither may go on, so that both have come before either has made its batch."""
        async with await psycopg.AsyncConnection.connect(world.url) as holding:
            await holding.execute(lock, (f"batches:{world.who}",))
            sent = [
                asyncio.create_task(asyncio.to_thread(make, client, who, source, request_key=key))
                for _ in range(2)
            ]
            async with await psycopg.AsyncConnection.connect(world.url, autocommit=True) as look:
                for _ in range(200):
                    cursor = await look.execute(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                        " AND wait_event_type = 'Lock'"
                    )
                    found = await cursor.fetchone()
                    if found is not None and found[0] == 2:
                        break
                    await asyncio.sleep(0.05)
                else:
                    raise AssertionError("the two never waited for each other")
            await holding.rollback()
            return await asyncio.gather(*sent)

    answers = asyncio.run(both(), loop_factory=asyncio.SelectorEventLoop)

    assert sorted(answer.status_code for answer in answers) == [200, 201]
    assert len({answer.json()["id"] for answer in answers}) == 1
    assert len(world.rows("SELECT id FROM audit_log WHERE action = 'batch.create'")) == 1
