"""Who sees a batch of sources, and what they are told of it (plan M4v B4)."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import batch_answers
from app.db.batch_release import figures_of
from tests.api.batch_client import (
    BATCHES,
    SCHOOL,
    Editor,
    act,
    an_editor,
    client_for,
    detail,
    make,
    refused,
    run_beat,
)
from tests.support import seed_account

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def test_a_batch_is_the_editors_alone(client: TestClient, editor: Editor) -> None:
    world, _ = editor
    reader, who = seed_account(world.url, "Lehrkraft", ["nutzer"])
    batch = world.batch(world.entry(), who=reader)  # an editor's no longer

    asked = [
        client.get(BATCHES, headers=who),
        client.get(f"{BATCHES}/{batch}", headers=who),
        make(client, who, world.entry(**SCHOOL)),
        *(act(client, batch, what, who) for what in ("release", "retry", "cancel")),
    ]

    assert [refused(answer) for answer in asked] == [(403, "not_editor")] * 6
    assert client.get(BATCHES).status_code == 401


def test_a_batch_of_another_is_none(client: TestClient, editor: Editor) -> None:
    world, who = editor
    _, another = seed_account(world.url, "Andere", ["redaktion"])
    _, admin = seed_account(world.url, "Admin", ["admin"])
    batch = world.prepared(100, state="ready")
    body = {"cap_tokens": 1, "shown_rest_tokens": 1, "price": "x"}

    asked = [
        client.get(f"{BATCHES}/{batch}", headers=another),
        client.post(f"{BATCHES}/{batch}/release", headers=another, json=body),
        act(client, batch, "retry", another),
        act(client, batch, "cancel", another),
        client.get(f"{BATCHES}/{uuid4()}", headers=who),
    ]

    assert [refused(answer) for answer in asked] == [(404, "no_batch")] * 5
    assert client.get(BATCHES, headers=another).json()["batches"] == []
    assert world.state(batch) == "ready"
    # but an admin's to see
    [seen] = client.get(BATCHES, headers=admin).json()["batches"]
    assert (seen["id"], seen["mine"], seen["account_id"]) == (str(batch), False, str(world.who))
    assert detail(client, batch, admin)["proposal"] is not None


def test_the_batches_come_a_page_at_a_time_the_newest_first(client: TestClient, editor: Editor) -> None:
    world, who = editor
    made = [str(world.batch(world.entry(), None, title=f"Stapel {n}")) for n in range(3)]
    world.set_item(UUID(made[2]), 1, state="failed", code="crashed")

    first = client.get(BATCHES, headers=who, params={"limit": 2}).json()
    rest = client.get(BATCHES, headers=who, params={"limit": 2, "offset": 2}).json()

    assert [one["id"] for one in first["batches"] + rest["batches"]] == made[::-1]
    assert (first["total"], rest["total"], rest["limit"], rest["offset"]) == (3, 3, 2, 2)
    assert (first["batches"][0]["counts"]["failed"], first["batches"][0]["counts"]["waiting"]) == (1, 1)


def test_the_sources_come_by_state_a_page_at_a_time(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 200, 300, state="ready")
    world.set_item(batch, 2, state="failed", code="robots_forbidden")

    failed = detail(client, batch, who, state="failed")
    page = detail(client, batch, who, limit=1, offset=1)

    assert [(one["position"], one["code"]) for one in failed["items"]] == [(2, "robots_forbidden")]
    assert (failed["total"], failed["counts"]["prepared"]) == (1, 2)  # counted whatever the page shows
    assert ([one["position"] for one in page["items"]], page["total"]) == ([2], 3)
    assert client.get(f"{BATCHES}/{batch}?state=lost", headers=who).status_code == 422


def test_a_source_links_to_its_entry_its_document_and_its_job(client: TestClient, editor: Editor) -> None:
    world, who = editor
    world.quota(None)
    batch = world.prepared(100, 300, state="running", cap_tokens=150)
    run_beat(world)
    [job] = world.jobs()

    [reading, waiting] = detail(client, batch, who)["items"]

    item = world.item(batch)
    assert (reading["source_id"], reading["document_id"], reading["job_id"]) == (
        str(item["source_id"]),
        str(item["document_id"]),
        str(job["id"]),
    )
    assert (waiting["document_id"], waiting["job_id"]) == (None, None)
    assert (waiting["expected_tokens"], waiting["unfavourable_tokens"]) == (300, 600)
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=who).status_code == 200
    world.rows("DELETE FROM batch_job")
    world.rows("DELETE FROM job")  # retention: a link to it would lead nowhere
    assert detail(client, batch, who)["items"][0]["job_id"] is None


def test_the_answer_says_what_was_spent_and_what_the_cap_leaves(client: TestClient, editor: Editor) -> None:
    world, who = editor
    world.quota(5_000)
    batch = world.prepared(100, 300, state="running", cap_tokens=150)
    before = detail(client, world.prepared(100, state="ready"), who)
    assert before["spending"] == {
        "cap_tokens": None,
        "spent_tokens": 0,
        "reserved_tokens": 0,
        "left_tokens": None,
    }
    run_beat(world)
    [job] = [job for job in world.jobs() if job["kind"] == "batch.extract"]
    world.spend(job["id"], 90)
    world.reserve(job["id"], 40)

    found = detail(client, batch, who)

    assert found["spending"] == {
        "cap_tokens": 150,
        "spent_tokens": 90,
        "reserved_tokens": 40,
        "left_tokens": 20,
    }
    assert found["account_tokens_left"] == 5_000 - 130
    assert found["estimate"] == {"expected_tokens": 400, "unfavourable_tokens": 800, "sources_without": 0}
    assert (found["proposal"], found["waits_for"]) == (None, None)  # released: nothing to release
    [listed] = [one for one in client.get(BATCHES, headers=who).json()["batches"] if one["id"] == str(batch)]
    assert listed["spending"] == found["spending"]
    world.reserve(job["id"], 100)  # what a provider bills past its reservation
    assert detail(client, batch, who)["spending"]["left_tokens"] == 0


def test_a_source_begun_before_says_so_before_it_is_paid_for_again(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    first = world.prepared(100, state="held", held_code="cap_reached", cap_tokens=50)
    document = world.document(first)
    world.set_item(first, document_id=document)
    world.read_in_part(document, 10, 9)
    assert act(client, first, "cancel", who).status_code == 200
    run_beat(world)
    source, conversion = (world.item(first)[name] for name in ("source_id", "conversion_id"))
    again = world.prepared(100, 100, state="ready")
    world.set_item(again, 1, source_id=source, conversion_id=conversion)

    [begun, fresh] = detail(client, again, who)["items"]

    assert (begun["note"], begun["begun_document_id"]) == ("begun_before", str(document))
    assert (begun["document_id"], begun["code"]) == (None, None)
    assert (fresh["note"], fresh["begun_document_id"]) == (None, None)
    # its own batch's source goes on with that document, and is told as before
    [own] = detail(client, first, who)["items"]
    assert (own["document_id"], own["note"]) == (str(document), None)
    # nothing was paid for of one no unit was cut of, and one at its end is not paid for
    world.rows("DELETE FROM extraction_unit")
    world.rows("DELETE FROM extraction_run")
    assert detail(client, again, who)["items"][0]["note"] is None


def test_a_batch_is_told_as_it_was_at_one_moment(
    client: TestClient, editor: Editor, monkeypatch: pytest.MonkeyPatch
) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")
    asked = figures_of

    async def after_the_beat(*given: Any, **named: Any) -> Any:
        await asyncio.to_thread(world.rows, "UPDATE batch SET state = 'preparing' WHERE id = %s", batch)
        return await asked(*given, **named)

    monkeypatch.setattr(batch_answers, "figures_of", after_the_beat)

    found = detail(client, batch, who)

    assert (found["state"], found["proposal"] is None) == ("ready", False)
