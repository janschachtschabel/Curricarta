"""An editor makes a batch of sources, reads how it stands, and stops it (plan M4v B4). Its release and its
retry: test_batch_release.py; what the beat makes of it: tests/batches."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.db.migrate import migrate
from app.vocab.lookup import REGIONS
from tests.api.batch_client import BATCHES, Headers, act, client_for, detail, refused, run_beat
from tests.batches.made import World, seed_names
from tests.db.l1 import CV
from tests.support import seed_account

pytestmark = pytest.mark.pg

SCHOOL: dict[str, Any] = {"sector_scheme": CV + "EducationSectors", "sector_iri": CV + "sec_school"}


@pytest.fixture
def editor(database_url: str) -> tuple[World, Headers]:
    migrate(database_url)
    seed_names(database_url)
    account, headers = seed_account(database_url, "Redaktion", ["redaktion"])
    return World(database_url, account), headers


@pytest.fixture
def client(editor: Any, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def make(client: TestClient, who: Headers, *sources: UUID, **more: Any) -> Any:
    body = {"title": "Physik NRW", "source_ids": [str(source) for source in sources], **more}
    return client.post(BATCHES, headers=who, json=body)


def test_an_editor_makes_a_batch(client: TestClient, editor: tuple[World, Headers]) -> None:
    world, who = editor
    named = world.entry(**SCHOOL, country="DE-NW", title="Kernlehrplan")
    unnamed = world.entry(file=True, country="AT")

    answer = make(client, who, named, unnamed, named, sector="school", regions=["DE-NW", "DE-NW"])

    assert answer.status_code == 201, answer.text
    made = answer.json()
    assert (made["title"], made["state"], made["mine"], made["total"]) == ("Physik NRW", "preparing", True, 2)
    assert made["counts"]["waiting"] == 2 and sum(made["counts"].values()) == 2
    first, second = made["items"]
    assert (first["source_id"], first["source_title"], first["state"]) == (
        str(named),
        "Kernlehrplan",
        "waiting",
    )
    assert [one["position"] for one in made["items"]] == [1, 2]
    # "AT" is no region the vocabulary knows: the body's
    assert [(one["sector"], one["regions"]) for one in (first, second)] == [("school", ["DE-NW"])] * 2
    [audit] = world.rows("SELECT * FROM audit_log WHERE action = 'batch.create'")
    assert (audit["actor_id"], audit["subject"], audit["details"]) == (
        world.who,
        f"batch:{made['id']}",
        {"sources": 2},
    )
    run_beat(world)
    assert {job["kind"] for job in world.jobs()} == {"source.fetch_listed", "source.convert"}


def test_the_entry_s_own_sector_and_region_go_before_the_body_s(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    for iri, scheme, notation in (
        (CV + "sec_higher", SCHOOL["sector_scheme"], "higher"),
        ("https://w3id.org/wlo/curriculum/region/DE", REGIONS, "DE"),
    ):
        world.rows(
            "INSERT INTO vocab_concept (iri, scheme_iri, notation, types, pref_labels, alt_labels,"
            " definitions, broader, properties) VALUES (%s, %s, %s, '{}', '{}', '{}', '{}', '{}', '{}')",
            iri, scheme, notation,
        )  # fmt: skip
    named, unnamed = world.entry(**SCHOOL, country="DE-NW"), world.entry()

    made = make(client, who, named, unnamed, sector="higher", regions=["DE"]).json()

    assert [(one["sector"], one["regions"]) for one in made["items"]] == [
        ("school", ["DE-NW"]),
        ("higher", ["DE"]),
    ]


def test_an_entry_without_a_sector_is_told_before_anything_starts(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    without = [world.entry(), world.entry(file=True)]

    answer = make(client, who, world.entry(**SCHOOL), *without)

    assert refused(answer) == (422, "sector_missing")
    assert answer.json()["details"] == {"source_ids": [str(source) for source in without]}
    assert world.rows("SELECT id FROM batch") == world.rows("SELECT id FROM job") == []


def test_a_retired_sector_of_an_entry_is_none(client: TestClient, editor: tuple[World, Headers]) -> None:
    # no document could be made in it: the source would fail once everything before was done
    world, who = editor
    [loaded] = world.rows(
        "INSERT INTO vocab_release (content_hash, files) VALUES (repeat('0', 64), '{}') RETURNING id"
    )
    world.rows("UPDATE vocab_concept SET retired_in = %s WHERE iri = %s", loaded["id"], CV + "sec_school")

    assert refused(make(client, who, world.entry(**SCHOOL))) == (422, "sector_missing")


def test_a_failed_import_of_one_s_own_is_told_at_once(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    failed = world.entry(**SCHOOL, provenance="url", owner_id=world.who)
    nowhere = world.entry(**SCHOOL, url=None)
    own = world.entry(**SCHOOL, file=True, provenance="url", owner_id=world.who)

    answer = make(client, who, own, failed, nowhere)

    assert refused(answer) == (422, "no_way_to_fetch")
    assert answer.json()["details"] == {"source_ids": [str(failed), str(nowhere)]}
    assert make(client, who, own).status_code == 201


@pytest.mark.parametrize(
    ("more", "code"),
    [
        ({"sector": "astrology"}, "unknown_sector"),
        ({"regions": ["DE-XX"]}, "unknown_region"),
        ({"title": " "}, "validation_failed"),
        ({"title": "x" * 201}, "validation_failed"),
        ({"title": chr(0xFB2C) * 100}, "validation_failed"),  # 300 signs in its one spelling
        ({"source_ids": []}, "validation_failed"),
        ({"source_ids": [str(uuid4()) for _ in range(201)]}, "validation_failed"),
        ({"cap_tokens": 5}, "validation_failed"),
    ],
)
def test_what_names_nothing_is_refused(
    client: TestClient, editor: tuple[World, Headers], more: dict[str, Any], code: str
) -> None:
    world, who = editor

    assert refused(make(client, who, world.entry(**SCHOOL), **more)) == (422, code)
    assert world.rows("SELECT id FROM batch") == []


def test_an_entry_there_is_not_is_named(client: TestClient, editor: tuple[World, Headers]) -> None:
    world, who = editor
    gone = uuid4()

    answer = make(client, who, world.entry(**SCHOOL), gone)

    assert refused(answer) == (422, "unknown_source")
    assert answer.json()["details"] == {"source_ids": [str(gone)]}


def test_an_account_has_three_open_batches_at_the_most(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    source = world.entry(**SCHOOL)
    ended = [world.batch(source, state=state) for state in ("done", "cancelled")]
    others, _ = seed_account(world.url, "Andere", ["redaktion"])
    world.batch(source, who=others)

    async def together() -> list[Any]:
        return await asyncio.gather(*(asyncio.to_thread(make, client, who, source) for _ in range(5)))

    answers = asyncio.run(together())

    assert sorted(answer.status_code for answer in answers) == [201, 201, 201, 409, 409]
    assert {answer.json()["code"] for answer in answers if answer.status_code == 409} == {"too_many_batches"}
    world.rows(
        "UPDATE batch SET state = 'cancelled' WHERE id <> ALL(%s) AND account_id = %s", ended, world.who
    )
    assert make(client, who, source).status_code == 201


def test_a_batch_is_the_editors_alone(client: TestClient, editor: tuple[World, Headers]) -> None:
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


def test_a_batch_of_another_is_none(client: TestClient, editor: tuple[World, Headers]) -> None:
    world, who = editor
    _, another = seed_account(world.url, "Andere", ["redaktion"])
    _, admin = seed_account(world.url, "Admin", ["admin"])
    batch = world.prepared(100, state="ready")
    body = {"cap_tokens": 1, "shown_tokens": 1, "price": "x"}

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


def test_the_batches_come_a_page_at_a_time_the_newest_first(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    made = [str(world.batch(world.entry(), None, title=f"Stapel {n}")) for n in range(3)]
    world.set_item(UUID(made[2]), 1, state="failed", code="crashed")

    first = client.get(BATCHES, headers=who, params={"limit": 2}).json()
    rest = client.get(BATCHES, headers=who, params={"limit": 2, "offset": 2}).json()

    assert [one["id"] for one in first["batches"] + rest["batches"]] == made[::-1]
    assert (first["total"], rest["total"], rest["limit"], rest["offset"]) == (3, 3, 2, 2)
    assert (first["batches"][0]["counts"]["failed"], first["batches"][0]["counts"]["waiting"]) == (1, 1)


def test_the_sources_come_by_state_a_page_at_a_time(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    batch = world.prepared(100, 200, 300, state="ready")
    world.set_item(batch, 2, state="failed", code="robots_forbidden")

    failed = detail(client, batch, who, state="failed")
    page = detail(client, batch, who, limit=1, offset=1)

    assert [(one["position"], one["code"]) for one in failed["items"]] == [(2, "robots_forbidden")]
    assert (failed["total"], failed["counts"]["prepared"]) == (1, 2)  # counted whatever the page shows
    assert ([one["position"] for one in page["items"]], page["total"]) == ([2], 3)
    assert client.get(f"{BATCHES}/{batch}?state=lost", headers=who).status_code == 422


def test_a_source_links_to_its_entry_its_document_and_its_job(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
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


def test_the_answer_says_what_was_spent_and_what_the_cap_leaves(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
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


def test_a_cancel_stops_the_batch_and_may_be_said_again(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    batch = world.batch(world.entry(), world.entry(file=True))
    run_beat(world)

    answers = [act(client, batch, "cancel", who) for _ in range(2)]

    assert [(answer.status_code, answer.json()["state"]) for answer in answers] == [(200, "cancelled")] * 2
    assert world.jobs() == []
    assert world.rows("SELECT actor_id, details FROM audit_log WHERE action = 'batch.cancel'") == [
        {"actor_id": world.who, "details": {}}
    ]
    run_beat(world)
    assert world.states(batch) == [("skipped", "cancelled")] * 2


def test_an_admin_cancels_another_s_batch_and_nobody_one_done(
    client: TestClient, editor: tuple[World, Headers]
) -> None:
    world, who = editor
    _, admin = seed_account(world.url, "Admin", ["admin"])
    done = world.batch(world.entry(), state="done")

    assert act(client, world.batch(world.entry()), "cancel", admin).status_code == 200
    assert refused(act(client, done, "cancel", who)) == (409, "batch_done")
    assert world.state(done) == "done"


def test_no_log_line_and_no_audit_names_a_title_or_an_address(
    client: TestClient, editor: tuple[World, Headers], caplog: pytest.LogCaptureFixture
) -> None:
    world, who = editor
    caplog.set_level("DEBUG", logger="app")
    source = world.entry(**SCHOOL, title="Verborgener Titel", url="https://geheim.example/a.pdf?key=1")

    batch = make(client, who, source, title="Stapeltitel").json()["id"]
    act(client, batch, "cancel", who)

    said = caplog.text + str(world.rows("SELECT * FROM audit_log"))
    assert not [word for word in ("Verborgener", "geheim", "Stapeltitel") if word in said]
