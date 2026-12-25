"""Up to which cap a batch is released: a count, and enough for one source at the least (plan M4v B4)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.batch_client import (
    BATCHES,
    PRICE,
    Editor,
    a_job_over,
    an_editor,
    client_for,
    detail,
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


def test_a_cap_too_low_for_the_smallest_source_is_refused(client: TestClient, editor: Editor) -> None:
    # as the beat begins one: what is expected of it and its room beside what the batch spent
    world, who = editor
    batch = world.prepared(500, 100, 300, room=50, state="held", held_code="cap_reached", cap_tokens=50)
    job = a_job_over(world, batch)
    world.spend(job, 70)
    world.reserve(job, 30)

    answer = release(client, batch, who, 249)

    assert refused(answer) == (422, "cap_too_low")
    assert answer.json()["details"] == {"least_tokens": 250}
    assert released(world, batch)["cap_tokens"] == 50
    assert release(client, batch, who, 250).status_code == 200
    run_beat(world)
    assert [state for state, _ in world.states(batch)] == ["prepared", "extracting", "prepared"]


def test_the_cap_proposed_is_never_too_low(client: TestClient, editor: Editor) -> None:
    # what a job whose worker died still holds is not in the proposal
    world, who = editor
    batch = world.prepared(100, state="held", held_code="cap_reached", cap_tokens=50)
    job = a_job_over(world, batch)
    world.reserve(job, 5_000)

    assert release(client, batch, who).status_code == 200


@pytest.mark.parametrize("cap", [0, -1, 10**15 + 1, "850", True, None, 1.5])
def test_a_cap_is_a_count(client: TestClient, editor: Editor, cap: Any) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")
    body = {"cap_tokens": cap, "shown_rest_tokens": 200, "price": PRICE}

    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json=body)

    assert refused(answer) == (422, "validation_failed")


def test_a_cap_too_low_beside_a_fallen_proposal_is_told_as_that(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")

    answer = release(client, batch, who, 99, shown_rest_tokens=5_000)

    assert refused(answer) == (422, "cap_too_low")


def test_a_source_read_whole_but_not_checked_needs_no_more_of_the_cap(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    batch = world.prepared(100, room=50, state="held", held_code="cap_reached", cap_tokens=50)
    document = world.document(batch)
    world.set_item(batch, document_id=document)
    world.read_in_part(document, 3, 3)
    world.spend(a_job_over(world, batch), 50)

    assert detail(client, batch, who)["proposal"] == {"tokens": 50, "rest_tokens": 0, "price": PRICE}
    assert release(client, batch, who).status_code == 200
    run_beat(world)
    assert world.states(batch) == [("extracting", None)]


def test_a_cap_that_only_lets_a_source_read_whole_be_checked_holds(
    client: TestClient, editor: Editor
) -> None:
    world, who = editor
    batch = world.prepared(100, 100, room=50, state="held", held_code="cap_reached", cap_tokens=50)
    document = world.document(batch)
    world.set_item(batch, document_id=document)
    world.read_in_part(document, 3, 3)
    world.spend(a_job_over(world, batch), 50)

    assert release(client, batch, who, 50).status_code == 200
    run_beat(world)
    assert [state for state, _ in world.states(batch)] == ["extracting", "prepared"]
