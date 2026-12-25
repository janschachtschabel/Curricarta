"""The release of a batch: an editor's consent to spend (plan M4v B4) - who may, and for which
figures; up to which cap: test_batch_cap.py."""

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.batch_client import (
    BATCHES,
    PRICE,
    Editor,
    a_job_over,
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
from tests.support import seed_account

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def test_a_batch_waits_for_its_release_and_asks_no_model_before(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 300, room=50, state="ready")
    run_beat(world)
    assert extractions(world) == 0

    shown = detail(client, batch, who)
    assert shown["proposal"] == {"tokens": 850, "rest_tokens": 850, "price": PRICE}
    answer = release(client, batch, who)

    assert answer.status_code == 200, answer.text
    assert (answer.json()["state"], answer.json()["spending"]["cap_tokens"]) == ("running", 850)
    assert released(world, batch) == {
        "state": "running",
        "held_code": None,
        "cap_tokens": 850,
        "released_for": PRICE,
        "released_by": world.who,
    }
    [audit] = world.rows("SELECT * FROM audit_log WHERE action = 'batch.release'")
    assert (audit["actor_id"], audit["subject"]) == (world.who, f"batch:{batch}")
    assert audit["details"] == {
        "cap_tokens": 850,
        "shown_rest_tokens": 850,
        "rest_tokens": 850,
        "proposed_tokens": 850,
        "expected_tokens": 400,
        "unfavourable_tokens": 800,
        "price": PRICE,
    }
    run_beat(world)
    assert extractions(world) == 2


def test_only_the_account_that_pays_releases(client: TestClient, editor: Editor) -> None:
    world, _ = editor
    _, admin = seed_account(world.url, "Admin", ["admin"])
    _, another = seed_account(world.url, "Andere", ["redaktion"])
    ready, done = world.prepared(100, state="ready"), world.prepared(100, state="done")
    world.set_item(done, state="failed", code="crashed")

    assert refused(release(client, ready, admin)) == (403, "not_payer")
    assert refused(act(client, done, "retry", admin)) == (403, "not_payer")
    body = {"cap_tokens": 200, "shown_rest_tokens": 200, "price": PRICE}
    asked = client.post(f"{BATCHES}/{ready}/release", headers=another, json=body)
    assert refused(asked) == (404, "no_batch")
    assert (world.state(ready), world.state(done)) == ("ready", "done")


@pytest.mark.parametrize("state", ["preparing", "running", "done", "cancelled"])
def test_only_a_batch_ready_or_held_is_released(client: TestClient, editor: Editor, state: str) -> None:
    world, who = editor
    batch = world.prepared(100, state=state, cap_tokens=5)
    body = {"cap_tokens": 200, "shown_rest_tokens": 200, "price": PRICE}

    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json=body)

    assert refused(answer) == (409, "not_ready")
    assert answer.json()["details"] == {"state": state}
    assert (released(world, batch)["cap_tokens"], released(world, batch)["released_by"]) == (5, None)


@pytest.mark.parametrize(
    "changed",
    [
        {"shown_rest_tokens": 199},
        {"price": "openai|gpt-6-luna|0.1|9"},
    ],
)
def test_a_release_holds_for_what_was_shown_alone(
    client: TestClient, editor: Editor, changed: dict[str, Any]
) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")

    answer = release(client, batch, who, **changed)

    assert refused(answer) == (409, "figures_changed")
    # what it would have to consent to now
    assert answer.json()["details"] == {"tokens": 200, "rest_tokens": 200, "price": PRICE}
    assert released(world, batch)["state"] == "ready"


def test_figures_reckoned_anew_meanwhile_are_not_released(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")
    shown = detail(client, batch, who)["proposal"]
    dearer = "openai|gpt-6-luna|0.1|9"
    world.set_item(batch, price=dearer, reckoned_for=f"{dearer}|16000")

    body = {"cap_tokens": 999, "shown_rest_tokens": shown["rest_tokens"], "price": shown["price"]}
    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json=body)

    assert refused(answer) == (409, "figures_changed")
    assert release(client, batch, who).status_code == 200
    assert released(world, batch)["released_for"] == dearer


NO_FIGURES = {
    "expected_tokens": None, "unfavourable_tokens": None, "room_tokens": None, "whole_tokens": None,
    "price": None, "reckoned_for": None,
}  # fmt: skip


@pytest.mark.parametrize(
    ("second", "code"),
    [
        ({"state": "reckoning"} | NO_FIGURES, "figures_pending"),
        ({"state": "converting"} | NO_FIGURES, "figures_pending"),
        ({"state": "waiting"} | NO_FIGURES, "figures_pending"),
        (NO_FIGURES, "figures_missing"),
        ({"reckoned_for": "an earlier release of the vocabulary"}, "figures_missing"),
    ],
)
def test_why_there_is_nothing_to_release_yet_is_told_apart(
    client: TestClient, editor: Editor, second: dict[str, Any], code: str
) -> None:
    world, who = editor
    batch = world.prepared(100, 100, state="ready")
    world.set_item(batch, 2, **second)

    found = detail(client, batch, who)
    answer = release(client, batch, who)

    assert (found["proposal"], found["waits_for"]) == (None, {"code": code, "rests_until": None})
    assert refused(answer) == (409, code)
    assert released(world, batch)["state"] == "ready"


def test_a_source_whose_host_rests_says_until_when(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")
    world.rows("UPDATE batch SET state = 'ready' WHERE id = %s", batch)
    for position, hours in ((2, 1), (3, 2)):
        world.rows(
            "INSERT INTO batch_item (batch_id, position, source_id, sector, code, wait_until)"
            " VALUES (%s, %s, %s, 'school', 'host_resting', now() + make_interval(hours => %s))",
            batch, position, world.entry(), hours,
        )  # fmt: skip
    [last] = world.rows("SELECT max(wait_until) AS until FROM batch_item")

    waits = detail(client, batch, who)["waits_for"]
    answer = release(client, batch, who)

    assert waits["code"] == "host_rests"
    assert refused(answer) == (409, "host_rests")
    for said in (waits["rests_until"], answer.json()["details"]["rests_until"]):
        assert datetime.fromisoformat(said) == last["until"]
    # one whose file came meanwhile waits for no host
    for position in (2, 3):
        world.file(world.item(batch, position)["source_id"])
    assert detail(client, batch, who)["waits_for"]["code"] == "figures_pending"


def test_with_nothing_left_to_read_there_is_no_release(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="held", held_code="cap_reached", cap_tokens=50)
    world.set_item(batch, state="failed", code="crashed")

    assert refused(release(client, batch, who)) == (409, "nothing_to_read")
    assert detail(client, batch, who)["waits_for"] == {"code": "nothing_to_read", "rests_until": None}


def test_a_release_without_what_was_shown_is_none(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")

    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json={"cap_tokens": 200})

    assert refused(answer) == (422, "validation_failed")


def test_a_release_holds_while_no_more_is_left_to_spend_than_was_shown(
    client: TestClient, editor: Editor
) -> None:
    # money is booked before the unit it paid for counts: the cap proposed rises and falls, the rest does not
    world, who = editor
    batch = world.prepared(100, 300, room=50, state="held", held_code="cap_reached", cap_tokens=50)
    job = a_job_over(world, batch)
    shown = detail(client, batch, who)["proposal"]
    world.spend(job, 10)
    assert detail(client, batch, who)["proposal"] == {**shown, "tokens": shown["tokens"] + 10}
    world.set_item(batch, 2, unfavourable_tokens=580)
    body = {"cap_tokens": 860, "shown_rest_tokens": shown["rest_tokens"], "price": shown["price"]}

    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json=body)

    assert answer.status_code == 200, answer.text
    [audit] = world.rows("SELECT details FROM audit_log WHERE action = 'batch.release'")
    # what was shown, and what stood there by then
    told = {name: audit["details"][name] for name in ("shown_rest_tokens", "rest_tokens", "proposed_tokens")}
    assert told == {"shown_rest_tokens": 850, "rest_tokens": 830, "proposed_tokens": 840}


def test_a_price_no_database_could_hold_is_no_price(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")

    for price in ("a\x00b", "a\nb", "a\x7fb"):
        assert refused(release(client, batch, who, price=price)) == (422, "validation_failed")
