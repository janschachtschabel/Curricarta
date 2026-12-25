"""An editor makes a batch of sources, and stops it (plan M4v B4). How it is shown:
test_batch_shown.py; its release and its retry: test_batch_release.py, test_batch_retry.py; what the beat
makes of it: tests/batches."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.vocab.lookup import REGIONS
from tests.api.batch_client import (
    SCHOOL,
    Editor,
    act,
    an_editor,
    client_for,
    make,
    refused,
    run_beat,
)
from tests.db.l1 import CV
from tests.support import seed_account

pytestmark = pytest.mark.pg


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.fixture
def client(editor: Editor, database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(database_url, tmp_path) as opened:
        yield opened


def test_an_editor_makes_a_batch(client: TestClient, editor: Editor) -> None:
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


def test_the_entry_s_own_sector_and_region_go_before_the_body_s(client: TestClient, editor: Editor) -> None:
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


def test_an_entry_without_a_sector_is_told_before_anything_starts(client: TestClient, editor: Editor) -> None:
    world, who = editor
    without = [world.entry(), world.entry(file=True)]

    answer = make(client, who, world.entry(**SCHOOL), *without)

    assert refused(answer) == (422, "sector_missing")
    assert answer.json()["details"] == {"source_ids": [str(source) for source in without]}
    assert world.rows("SELECT id FROM batch") == world.rows("SELECT id FROM job") == []


def test_a_retired_sector_of_an_entry_is_none(client: TestClient, editor: Editor) -> None:
    # no document could be made in it: the source would fail once everything before was done
    world, who = editor
    [loaded] = world.rows(
        "INSERT INTO vocab_release (content_hash, files) VALUES (repeat('0', 64), '{}') RETURNING id"
    )
    world.rows("UPDATE vocab_concept SET retired_in = %s WHERE iri = %s", loaded["id"], CV + "sec_school")

    assert refused(make(client, who, world.entry(**SCHOOL))) == (422, "sector_missing")


def test_a_failed_import_of_one_s_own_is_told_at_once(client: TestClient, editor: Editor) -> None:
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
    client: TestClient, editor: Editor, more: dict[str, Any], code: str
) -> None:
    world, who = editor

    assert refused(make(client, who, world.entry(**SCHOOL), **more)) == (422, code)
    assert world.rows("SELECT id FROM batch") == []


def test_an_entry_there_is_not_is_named(client: TestClient, editor: Editor) -> None:
    world, who = editor
    gone = uuid4()

    answer = make(client, who, world.entry(**SCHOOL), gone)

    assert refused(answer) == (422, "unknown_source")
    assert answer.json()["details"] == {"source_ids": [str(gone)]}


def test_an_account_has_three_open_batches_at_the_most(client: TestClient, editor: Editor) -> None:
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


def test_a_cancel_stops_the_batch_and_may_be_said_again(client: TestClient, editor: Editor) -> None:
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


def test_an_admin_cancels_another_s_batch_and_nobody_one_done(client: TestClient, editor: Editor) -> None:
    world, who = editor
    _, admin = seed_account(world.url, "Admin", ["admin"])
    done = world.batch(world.entry(), state="done")

    assert act(client, world.batch(world.entry()), "cancel", admin).status_code == 200
    assert refused(act(client, done, "cancel", who)) == (409, "batch_done")
    assert world.state(done) == "done"


def test_no_log_line_and_no_audit_names_a_title_or_an_address(
    client: TestClient, editor: Editor, caplog: pytest.LogCaptureFixture
) -> None:
    world, who = editor
    caplog.set_level("DEBUG", logger="app")
    source = world.entry(**SCHOOL, title="Verborgener Titel", url="https://geheim.example/a.pdf?key=1")

    batch = make(client, who, source, title="Stapeltitel").json()["id"]
    act(client, batch, "cancel", who)

    said = caplog.text + str(world.rows("SELECT * FROM audit_log"))
    assert not [word for word in ("Verborgener", "geheim", "Stapeltitel") if word in said]
