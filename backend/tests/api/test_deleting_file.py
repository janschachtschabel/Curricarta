"""An editor takes a wrong file off an entry of no account (DELETE /api/v1/sources/{id}/file, plan M4v B1):
the entry is a candidate again, its fetch may start anew, and how the file came stays on record. Never beside
a document made of the entry or an open job of it; the file's object leaves the store with the next sweep,
unless another entry holds the same bytes. Fixtures: test_deleting_sources.py."""

import hashlib
import re
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import deleting
from app.core.storage import FileSystemStorage
from app.sources import convert_start
from tests.api.test_deleting_beside import failed_conversion, held_at, in_thread, other
from tests.api.test_deleting_sources import DIGEST, KEY, made, path, stored, swept
from tests.api.test_sources_edit import until_waiting
from tests.api.test_sources_upload import PDF, client, migrated, owner, rows, store, upload
from tests.db.l1 import add_document, add_entity
from tests.db.retention_rows import add_job
from tests.support import seed_account

pytestmark = pytest.mark.pg
__all__ = ["client", "made", "migrated", "other", "owner", "store"]  # the fixtures, taken over

BACKUP_DOC = Path(__file__).resolve().parents[3] / "docs" / "uebergabe" / "sicherung.md"
URL = "https://lehrplaene.example/plan.pdf"
CHAIN = [URL, "https://dateien.example/plan.pdf?signature=abc"]
Account = tuple[UUID, dict[str, str]]


@pytest.fixture
def editor(migrated: str) -> Account:
    return seed_account(migrated, "Redaktion", ["redaktion"])


@pytest.fixture
def listed(migrated: str, made: dict[str, Any]) -> dict[str, Any]:
    """The entry of no account, its file fetched from its address."""
    with psycopg.connect(migrated, autocommit=True) as connection:
        connection.execute(
            "UPDATE source SET owner_id = NULL, provenance = 'laenderrecherche', url = %s WHERE id = %s",
            (URL, made["source"]),
        )
        connection.execute(
            "UPDATE acquisition SET method = 'url', account_id = NULL, chain = to_jsonb(%s::text[])"
            " WHERE source_id = %s",
            (CHAIN, made["source"]),
        )
    return made


def take(client: TestClient, source: Any, who: Account) -> Any:
    return client.delete(f"{path(source)}/file", headers=who[1])


def entry(client: TestClient, source: Any, who: Account) -> dict[str, Any]:
    found: dict[str, Any] = client.get(path(source), headers=who[1]).json()
    return found


def test_an_editor_takes_a_file_off_and_the_entry_is_a_candidate_again(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account, store: Path
) -> None:
    before = entry(client, listed["source"], editor)
    assert before["file_removable"] is True

    answer = take(client, listed["source"], editor)

    assert (answer.status_code, answer.content) == (204, b""), answer.text
    after = entry(client, listed["source"], editor)
    assert (after["file"], after["register_status"], after["file_removable"]) == (None, "unchecked", False)
    assert after["fetch"] == {"job_id": None, "error_code": None, "rests_until": None}
    # how the file came stays, and what came with it: its hash
    assert after["acquisitions"] == before["acquisitions"] and before["acquisitions"][0]["chain"] == CHAIN
    kept = "SELECT f.sha256 FROM acquisition a JOIN source_file f ON f.id = a.file_id"
    assert rows(migrated, kept) == [(DIGEST,)]
    assert rows(migrated, "SELECT count(*) FROM conversion") == [(0,)]
    assert (
        client.get("/api/v1/sources", headers=editor[1], params={"candidates": "true"}).json()["total"] == 1
    )
    assert client.post(f"{path(listed['source'])}/fetch", headers=editor[1]).status_code == 202

    # the object goes as an entry's does, once: a later sweep finds nothing left to do
    assert rows(migrated, "SELECT prefix FROM storage_garbage") == [(KEY,)]
    first = swept(migrated, store)
    assert (first.objects, first.files, stored(store)) == (1, 0, [])
    again = swept(migrated, store)
    assert (again.objects, again.files) == (0, 0)


@pytest.mark.parametrize(
    ("outcome", "status"),
    [("robots", "unreachable"), ("server_error", "unreachable"), ("throttled", "unchecked")],
)
def test_the_entry_has_the_status_its_check_gave(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account, outcome: str, status: str
) -> None:
    with psycopg.connect(migrated, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO url_check (url_sha256, url, outcome)"
            " VALUES (sha256(convert_to(%(url)s, 'UTF8')), %(url)s, %(outcome)s)",
            {"url": URL, "outcome": outcome},
        )

    assert take(client, listed["source"], editor).status_code == 204

    assert entry(client, listed["source"], editor)["register_status"] == status


def test_the_same_bytes_at_another_entry_stay(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account, owner: Account, store: Path
) -> None:
    with psycopg.connect(migrated, autocommit=True) as connection:
        held = add_entity(connection, "source")
        connection.execute(
            "INSERT INTO source (id, owner_id, provenance, register_status, file_id, file_name, mime)"
            " VALUES (%s, %s, 'upload', 'acquired', %s, 'plan.pdf', 'application/pdf')",
            (held, owner[0], listed["file"]),
        )

    assert take(client, listed["source"], editor).status_code == 204

    assert rows(migrated, "SELECT count(*) FROM conversion") == [(1,)]
    assert rows(migrated, "SELECT count(*) FROM storage_garbage") == [(0,)]
    swept(migrated, store)
    assert stored(store) == [KEY]

    # the last entry that holds them goes: so do they, though the record of the fetch names them still
    assert client.delete(path(held), headers=owner[1]).status_code == 204
    assert rows(migrated, "SELECT count(*) FROM conversion") == [(0,)]
    swept(migrated, store)
    assert stored(store) == []


@pytest.mark.parametrize("was_converted", [True, False], ids=["converted", "never-converted"])
def test_a_request_broken_after_the_last_entry_went_leaves_the_object_to_the_sweep(
    client: TestClient,
    migrated: str,
    listed: dict[str, Any],
    editor: Account,
    owner: Account,
    store: Path,
    monkeypatch: pytest.MonkeyPatch,
    was_converted: bool,
) -> None:
    # the row the record keeps is no orphan: its conversion leads the sweep to it, or the note
    with psycopg.connect(migrated, autocommit=True) as connection:
        held = add_entity(connection, "source")
        connection.execute(
            "INSERT INTO source (id, owner_id, provenance, register_status, file_id, file_name, mime)"
            " VALUES (%s, %s, 'upload', 'acquired', %s, 'plan.pdf', 'application/pdf')",
            (held, owner[0], listed["file"]),
        )
    if not was_converted:
        with psycopg.connect(migrated, autocommit=True) as connection:
            connection.execute("DELETE FROM conversion")
    assert take(client, listed["source"], editor).status_code == 204

    async def broken(*_: Any) -> None:
        raise psycopg.OperationalError

    monkeypatch.setattr(deleting, "drop_orphan_file", broken)
    assert client.delete(path(held), headers=owner[1]).status_code == 204
    assert stored(store) == [KEY]

    swept(migrated, store)

    assert stored(store) == []
    assert rows(migrated, "SELECT count(*) FROM conversion") == [(0,)]


def test_the_same_bytes_come_again_after_they_were_taken_off(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account, owner: Account, store: Path
) -> None:
    digest = hashlib.sha256(PDF).digest()
    key = f"sources/{digest.hex()}"
    with psycopg.connect(migrated, autocommit=True) as connection:
        connection.execute("UPDATE source_file SET sha256 = %s, storage_key = %s", (digest, key))
    assert take(client, listed["source"], editor).status_code == 204
    swept(migrated, store)

    assert upload(client, owner[1]).status_code == 201

    swept(migrated, store)
    assert FileSystemStorage(store).get(key) == PDF


def test_an_entry_in_use_keeps_its_file(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account
) -> None:
    admin = seed_account(migrated, "Admin", ["admin"])
    source = listed["source"]
    with psycopg.connect(migrated, autocommit=True) as connection:
        document = add_document(connection, listed)
    documents = take(client, source, editor)
    with psycopg.connect(migrated, autocommit=True) as connection:
        connection.execute("DELETE FROM document WHERE id = %s", (document,))
        fetching = add_job(connection, status="running")
        connection.execute(
            "UPDATE job SET kind = 'source.fetch_listed', payload = jsonb_build_object('source_id', %s::text)"
            " WHERE id = %s",
            (source, fetching),
        )
    fetched, by_admin = take(client, source, editor), take(client, source, admin)
    with psycopg.connect(migrated, autocommit=True) as connection:
        connection.execute("DELETE FROM job")
        connection.execute(
            "UPDATE conversion SET status = 'pending', pages = NULL, printed_pages = NULL, finished_at = NULL"
        )
    converted = take(client, source, editor)

    assert (documents.status_code, documents.json()["code"]) == (409, "has_documents")
    assert documents.json()["details"] == {"documents": 1}
    # whose job it is the editors are not told, as with the taking away of an entry
    assert (fetched.status_code, fetched.json()["code"], fetched.json()["details"]) == (409, "job_open", {})
    assert by_admin.json()["details"] == {"job_id": str(fetching)}
    assert (converted.status_code, converted.json()["code"]) == (409, "job_open")
    assert rows(migrated, "SELECT register_status, file_id FROM source") == [("acquired", listed["file"])]
    assert rows(migrated, "SELECT count(*) FROM audit_log WHERE action = 'source.file.delete'") == [(0,)]


def test_an_account_s_entry_and_one_without_a_file_are_refused(
    client: TestClient, migrated: str, made: dict[str, Any], editor: Account
) -> None:
    assert entry(client, made["source"], editor)["file_removable"] is False
    private = take(client, made["source"], editor)
    with psycopg.connect(migrated, autocommit=True) as connection:
        bare = add_entity(connection, "source")
        connection.execute(
            "INSERT INTO source (id, provenance, url) VALUES (%s, 'laenderrecherche', %s)", (bare, URL)
        )
    empty = take(client, bare, editor)

    assert (private.status_code, private.json()["code"]) == (409, "private_entry")
    assert (empty.status_code, empty.json()["code"]) == (409, "no_file")
    assert take(client, uuid4(), editor).status_code == 404


def test_only_editors_take_a_file_off(client: TestClient, migrated: str, listed: dict[str, Any]) -> None:
    reader = seed_account(migrated, "Lehrkraft Zwei", ["nutzer"])
    admin = seed_account(migrated, "Admin", ["admin"])

    assert client.delete(f"{path(listed['source'])}/file").status_code == 401
    assert take(client, listed["source"], reader).status_code == 403
    assert entry(client, listed["source"], reader)["file_removable"] is False
    assert rows(migrated, "SELECT register_status FROM source") == [("acquired",)]
    assert take(client, listed["source"], admin).status_code == 204


def test_the_taking_off_is_audited_without_an_address(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account
) -> None:
    assert take(client, listed["source"], editor).status_code == 204

    assert rows(
        migrated, "SELECT actor_id, subject, details FROM audit_log WHERE action = 'source.file.delete'"
    ) == [(editor[0], f"source:{listed['source']}", {"sha256": DIGEST.hex()})]


@pytest.mark.parametrize(
    ("judged", "left"),
    [
        (("amtlich", "Amtsblatt", None), ("unklar", None, None)),
        (("offen_lizenziert", "Impressum", "CC BY 4.0"), ("unklar", None, None)),
        (("unklar", "Impressum", "CC BY 4.0"), ("unklar", None, None)),
        (("geschuetzt", "Impressum", "Alle Rechte"), ("geschuetzt", "Impressum", "Alle Rechte")),
    ],
    ids=["official", "open", "undecided", "protected"],
)
def test_the_rights_judged_by_the_file_go_with_it(
    client: TestClient,
    migrated: str,
    listed: dict[str, Any],
    editor: Account,
    judged: tuple[str, str, str | None],
    left: tuple[str, str | None, str | None],
) -> None:
    # the next file may be another work, and the status decides what other accounts read
    status, evidence, licence = judged
    change = {"title": "Physik", "rights_status": status, "rights_evidence": evidence, "license": licence}
    edited = client.patch(path(listed["source"]), headers=editor[1], json=change)
    assert edited.status_code == 200, edited.text

    assert take(client, listed["source"], editor).status_code == 204

    after = entry(client, listed["source"], editor)
    assert (after["rights_status"], after["rights_evidence"], after["license"]) == left
    assert after["title"] == "Physik"
    # who judged what stays on record, and what the taking off set back
    history = """SELECT action, details->>'rights_status' FROM audit_log
        WHERE action LIKE 'source.%%' ORDER BY id"""
    reset = status if status in ("amtlich", "offen_lizenziert") else None
    assert rows(migrated, history) == [("source.edit", status), ("source.file.delete", reset)]


def test_the_command_after_a_roll_back_brings_a_forgotten_object_to_the_sweep(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account, owner: Account, store: Path
) -> None:
    text = " ".join(BACKUP_DOC.read_text(encoding="utf-8").split())
    [command] = re.findall(r"`(INSERT INTO storage_garbage [^`]+)`", text)
    kept = upload(client, owner[1])
    assert kept.status_code == 201
    assert take(client, listed["source"], editor).status_code == 204
    with psycopg.connect(migrated, autocommit=True) as connection:
        connection.execute("DELETE FROM storage_garbage")  # as the older image's sweep forgets the note
    assert swept(migrated, store).objects == 0
    assert KEY in stored(store)

    with psycopg.connect(migrated, autocommit=True) as connection:
        noted = connection.execute(command.encode()).rowcount
        assert connection.execute(command.encode()).rowcount == 0  # twice is harmless

    assert noted == 1
    assert swept(migrated, store).objects == 1
    assert stored(store) == [f"sources/{hashlib.sha256(PDF).hexdigest()}"]  # an entry holds this one


def test_two_takings_off_at_once_take_it_once(
    client: TestClient,
    other: TestClient,
    migrated: str,
    listed: dict[str, Any],
    editor: Account,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with held_at(monkeypatch, deleting, "audit") as began:
        first, firsts = in_thread(lambda: take(client, listed["source"], editor))
        assert began.wait(10)
        second, seconds = in_thread(lambda: take(other, listed["source"], editor))
        until_waiting(migrated, 1)
    first.join(30)
    second.join(30)

    assert sorted(answer.status_code for answer in (*firsts, *seconds)) == [204, 409]
    assert rows(migrated, "SELECT count(*) FROM audit_log WHERE action = 'source.file.delete'") == [(1,)]


def test_a_conversion_asked_beside_the_taking_off_finds_no_file(
    client: TestClient,
    other: TestClient,
    migrated: str,
    listed: dict[str, Any],
    editor: Account,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failed_conversion(migrated, listed)
    source = listed["source"]
    with held_at(monkeypatch, deleting, "audit") as began:
        taking, taken = in_thread(lambda: take(other, source, editor))
        assert began.wait(10)
        asking, asked = in_thread(lambda: client.post(f"{path(source)}/conversions", headers=editor[1]))
        until_waiting(migrated, 1)
    taking.join(30)
    asking.join(30)

    assert taken[0].status_code == 204, taken[0].text
    assert (asked[0].status_code, asked[0].json()["code"]) == (404, "no_file")
    assert rows(migrated, "SELECT (SELECT count(*) FROM conversion), (SELECT count(*) FROM job)") == [(0, 0)]


def test_a_conversion_asked_first_keeps_the_file(
    client: TestClient,
    other: TestClient,
    migrated: str,
    listed: dict[str, Any],
    editor: Account,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failed_conversion(migrated, listed)
    source = listed["source"]
    with held_at(monkeypatch, convert_start, "record_audit") as began:
        asking, asked = in_thread(lambda: client.post(f"{path(source)}/conversions", headers=editor[1]))
        assert began.wait(10)
        taking, taken = in_thread(lambda: take(other, source, editor))
        until_waiting(migrated, 1)
    asking.join(30)
    taking.join(30)

    assert asked[0].status_code == 202, asked[0].text
    assert (taken[0].status_code, taken[0].json()["code"]) == (409, "job_open")


def test_two_entries_of_the_same_bytes_let_go_at_once_leave_none(
    client: TestClient,
    other: TestClient,
    migrated: str,
    listed: dict[str, Any],
    editor: Account,
    store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with psycopg.connect(migrated, autocommit=True) as connection:
        twin = add_entity(connection, "source")
        connection.execute(
            "INSERT INTO source (id, provenance, register_status, url, file_id, file_name, mime)"
            " VALUES (%s, 'laenderrecherche', 'acquired', %s, %s, 'plan.pdf', 'application/pdf')",
            (twin, URL, listed["file"]),
        )
    with held_at(monkeypatch, deleting, "audit") as began:
        first, firsts = in_thread(lambda: take(client, listed["source"], editor))
        assert began.wait(10)
        second, seconds = in_thread(lambda: take(other, twin, editor))
        until_waiting(migrated, 1)
    first.join(30)
    second.join(30)

    assert [answer.status_code for answer in (*firsts, *seconds)] == [204, 204]
    swept(migrated, store)
    assert stored(store) == []


def test_a_reader_is_told_the_entry_s_address_alone(
    client: TestClient, migrated: str, listed: dict[str, Any], editor: Account
) -> None:
    # a redirect's address may be a signed link: the editors' alone
    reader = seed_account(migrated, "Lehrkraft Zwei", ["nutzer"])

    def chain(who: Account) -> list[str]:
        [acquisition] = entry(client, listed["source"], who)["acquisitions"]
        return list(acquisition["chain"])

    assert (chain(editor), chain(reader)) == (CHAIN, [URL])
    assert "signature" not in client.get(path(listed["source"]), headers=reader[1]).text


def test_an_owner_reads_every_address_of_their_own_import(
    client: TestClient, migrated: str, listed: dict[str, Any], owner: Account
) -> None:
    with psycopg.connect(migrated, autocommit=True) as connection:
        connection.execute("UPDATE source SET owner_id = %s, provenance = 'url'", (owner[0],))

    assert entry(client, listed["source"], owner)["acquisitions"][0]["chain"] == CHAIN


def test_the_route_names_the_refusals_it_gives(client: TestClient) -> None:
    spec: dict[str, Any] = client.get("/openapi.json").json()

    answers = spec["paths"]["/api/v1/sources/{source_id}/file"]["delete"]["responses"]

    assert set(answers) >= {"204", "404", "409"}
    for code in ("private_entry", "no_file", "has_documents", "job_open"):
        assert code in answers["409"]["description"]
