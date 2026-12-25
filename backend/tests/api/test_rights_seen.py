"""A change of a register entry that names the rights status its sender was shown (``rights_status_seen``) is
refused where the entry has another by now, and nothing of it is written."""

import threading
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from tests.api.test_sources_edit import (
    PUBLIC,
    client,
    migrated,
    row,
    store,
    terms_of,
    until_waiting,
    world,
)
from tests.support import lock_held, make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["client", "migrated", "store", "world"]  # the fixtures, shared
OFFICIAL = {"rights_status": "amtlich", "rights_evidence": "Amtsblatt"}


def audited(url: str) -> list[Any]:
    with psycopg.connect(url) as connection:
        return [
            details
            for (details,) in connection.execute(
                "SELECT details FROM audit_log WHERE action = 'source.edit' ORDER BY id"
            )
        ]


def test_a_change_made_on_another_rights_status_is_refused(
    client: TestClient, migrated: str, world: dict[str, Any]
) -> None:
    before = row(migrated, world["seed"])

    refused = client.patch(
        f"/api/v1/sources/{world['seed']}",
        headers=world["editor"],
        json=OFFICIAL | {"title": "Neu", "rights_status_seen": "geschuetzt"},
    )

    assert (refused.status_code, refused.json().get("code")) == (409, "rights_changed")
    assert (row(migrated, world["seed"]), audited(migrated)) == (before, [])


def test_it_is_asked_before_the_terms_are_checked_against_what_the_sender_did_not_see(
    client: TestClient, world: dict[str, Any]
) -> None:
    refused = client.patch(
        f"/api/v1/sources/{world['seed']}",
        headers=world["editor"],
        json={"rights_status": "amtlich", "rights_status_seen": "geschuetzt"},
    )

    assert (refused.status_code, refused.json().get("code")) == (409, "rights_changed")


def test_a_change_made_on_the_rights_status_as_it_stands_is_written_and_what_was_seen_is_not(
    client: TestClient, migrated: str, world: dict[str, Any]
) -> None:
    url = f"/api/v1/sources/{world['seed']}"

    changed = client.patch(url, headers=world["editor"], json=OFFICIAL | {"rights_status_seen": "unklar"})
    untold = client.patch(url, headers=world["editor"], json={"title": "Neu", "rights_status_seen": None})

    assert (changed.status_code, changed.json()["rights_status"]) == (200, "amtlich")
    assert (untold.status_code, untold.json()["title"]) == (200, "Neu")
    assert audited(migrated) == [
        {"fields": ["rights_evidence", "rights_status"], "rights_status": "amtlich"},
        {"fields": ["title"]},
    ]


@pytest.mark.parametrize("seen", ["unklar", "geschuetzt", None])
def test_what_was_seen_is_no_change_by_itself(
    client: TestClient, world: dict[str, Any], seen: str | None
) -> None:
    refused = client.patch(
        f"/api/v1/sources/{world['seed']}", headers=world["editor"], json={"rights_status_seen": seen}
    )

    assert (refused.status_code, refused.json().get("code")) == (422, "nothing_to_change")


def test_who_may_not_change_the_entry_is_not_told_that_its_rights_changed(
    client: TestClient, world: dict[str, Any]
) -> None:
    change = {"title": "Neu", "rights_status_seen": "amtlich"}

    answers = [
        client.patch(f"/api/v1/sources/{world[entry]}", headers=world["other"], json=change).status_code
        for entry in ("own", "seed")
    ]

    assert answers == [404, 403]


def test_of_two_changes_on_the_same_status_at_once_the_second_is_refused(
    migrated: str, store: Path, world: dict[str, Any]
) -> None:
    # decided under the row's lock: the first waits, its entry written, for a lock on the audit log; the
    # second, which was shown the same status, comes to wait behind it
    url = f"/api/v1/sources/{world['seed']}"
    answers: dict[str, int] = {}

    def send(name: str, change: dict[str, Any]) -> None:
        app = create_app(make_settings(database_url=migrated, storage_dir=store))
        with selector_client(app, base_url=PUBLIC, raise_server_exceptions=False) as sender:
            sent = change | {"rights_status_seen": "unklar"}
            answers[name] = sender.patch(url, headers=world["editor"], json=sent).status_code

    first = threading.Thread(target=send, args=("first", OFFICIAL))
    second = threading.Thread(
        target=send, args=("second", {"rights_status": "geschuetzt", "rights_evidence": "Impressum"})
    )
    with lock_held(migrated, "LOCK TABLE audit_log IN SHARE ROW EXCLUSIVE MODE", at_most_s=30):
        first.start()
        until_waiting(migrated, 1)
        second.start()
        until_waiting(migrated, 2)
    first.join(30)
    second.join(30)

    assert answers == {"first": 200, "second": 409}
    assert terms_of(migrated, world["seed"]) == ("amtlich", "Amtsblatt")


def test_the_spec_names_the_refusal() -> None:
    spec = create_app(make_settings()).openapi()

    conflict = spec["paths"]["/api/v1/sources/{source_id}"]["patch"]["responses"]["409"]
    seen = spec["components"]["schemas"]["SourceChange"]["properties"]["rights_status_seen"]
    assert "rights_changed" in conflict["description"]
    assert "rights_changed" in seen["description"]
