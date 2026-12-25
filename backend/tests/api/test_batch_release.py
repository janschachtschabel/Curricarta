"""The release of a batch - an editor's consent to spend - and the retry that leads to another (plan M4v B4):
who may, for which figures, up to which cap, and what becomes of two acts at once."""

import asyncio
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db.migrate import migrate
from app.llm.client import price_of
from tests.api.batch_client import BATCHES, Headers, act, client_for, detail, refused, release, run_beat
from tests.batches.made import LLM, World, seed_names
from tests.support import seed_account

pytestmark = pytest.mark.pg
Editor = tuple[World, Headers]
PRICE = price_of(LLM)


@pytest.fixture
def editor(database_url: str) -> Editor:
    migrate(database_url)
    seed_names(database_url)
    account, headers = seed_account(database_url, "Redaktion", ["redaktion"])
    world = World(database_url, account)
    world.quota(None)
    return world, headers


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def released(world: World, batch: UUID) -> dict[str, Any]:
    [row] = world.rows(
        "SELECT state, held_code, cap_tokens, released_for, released_by FROM batch WHERE id = %s", batch
    )
    return row


def a_job_over(world: World, batch: UUID) -> UUID:
    """An extraction of the batch's first source that failed."""
    world.rows("INSERT INTO job_lane (lane) VALUES (%s) ON CONFLICT DO NOTHING", str(world.who))
    [job] = world.rows(
        "INSERT INTO job (id, kind, lane, payload) VALUES (gen_random_uuid(), 'batch.extract', %s, '{}')"
        " RETURNING id",
        str(world.who),
    )
    world.rows("INSERT INTO batch_job (job_id, batch_id, position) VALUES (%s, %s, 1)", job["id"], batch)
    world.end(job["id"], "failed", code="batch_cap")
    return UUID(str(job["id"]))


def extractions(world: World) -> int:
    return len(world.rows("SELECT id FROM job WHERE kind = 'batch.extract'"))


def test_a_batch_waits_for_its_release_and_asks_no_model_before(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 300, room=50, state="ready")
    run_beat(world)
    assert extractions(world) == 0

    shown = detail(client, batch, who)
    assert shown["proposal"] == {"tokens": 850, "price": PRICE}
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
    body = {"cap_tokens": 200, "shown_tokens": 200, "price": PRICE}
    asked = client.post(f"{BATCHES}/{ready}/release", headers=another, json=body)
    assert refused(asked) == (404, "no_batch")
    assert (world.state(ready), world.state(done)) == ("ready", "done")


@pytest.mark.parametrize("state", ["preparing", "running", "done", "cancelled"])
def test_only_a_batch_ready_or_held_is_released(client: TestClient, editor: Editor, state: str) -> None:
    world, who = editor
    batch = world.prepared(100, state=state, cap_tokens=5)
    body = {"cap_tokens": 200, "shown_tokens": 200, "price": PRICE}

    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json=body)

    assert refused(answer) == (409, "not_ready")
    assert answer.json()["details"] == {"state": state}
    assert (released(world, batch)["cap_tokens"], released(world, batch)["released_by"]) == (5, None)


@pytest.mark.parametrize(
    "changed",
    [
        {"shown_tokens": 201},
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
    assert answer.json()["details"] == {"tokens": 200, "price": PRICE}
    assert released(world, batch)["state"] == "ready"


def test_figures_reckoned_anew_meanwhile_are_not_released(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")
    shown = detail(client, batch, who)["proposal"]
    dearer = "openai|gpt-6-luna|0.1|9"
    world.set_item(batch, price=dearer, reckoned_for=f"{dearer}|16000")

    body = {"cap_tokens": 999, "shown_tokens": shown["tokens"], "price": shown["price"]}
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
    body = {"cap_tokens": cap, "shown_tokens": 200, "price": PRICE}

    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json=body)

    assert refused(answer) == (422, "validation_failed")


def test_a_release_without_what_was_shown_is_none(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, state="ready")

    answer = client.post(f"{BATCHES}/{batch}/release", headers=who, json={"cap_tokens": 200})

    assert refused(answer) == (422, "validation_failed")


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

    assert refused(act(client, batch, "retry", who)) == (409, "not_ready")
    assert released(world, batch)["cap_tokens"] == 300


def test_a_retry_with_nothing_to_take_up_leaves_the_release(client: TestClient, editor: Editor) -> None:
    world, who = editor
    batch = world.prepared(100, 100, state="held", held_code="cap_reached", cap_tokens=300)
    world.set_item(batch, 1, state="failed", code="lost", source_id=None)

    assert refused(act(client, batch, "retry", who)) == (409, "nothing_to_retry")
    assert (released(world, batch)["state"], released(world, batch)["cap_tokens"]) == ("held", 300)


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
