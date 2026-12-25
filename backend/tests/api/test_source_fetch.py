"""An editor has the file of a listed entry fetched (plan M4v, B1): the start, its refusals, and how the
fetch stands at the entry. The job itself: tests/sources/test_fetch_listed.py."""

import asyncio
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.api.app import create_app
from app.core.ids import new_id
from app.db.migrate import migrate
from tests.support import make_settings, seed_account, selector_client

pytestmark = pytest.mark.pg

PUBLIC = "http://testserver:8000"
URL = "https://lehrplaene.example/medien/Physik.pdf"
SEED = "vergleichsdatensatz-v62.493"
Account = tuple[UUID, dict[str, str]]


@pytest.fixture
def migrated(database_url: str) -> str:
    migrate(database_url)
    return database_url


def client_for(url: str, store: Path, **settings: Any) -> TestClient:
    app = create_app(make_settings(database_url=url, storage_dir=store, **settings))
    return selector_client(app, base_url=PUBLIC)


@pytest.fixture
def client(migrated: str, tmp_path: Path) -> Iterator[TestClient]:
    with client_for(migrated, tmp_path) as test_client:
        yield test_client


@pytest.fixture
def editor(migrated: str) -> Account:
    return seed_account(migrated, "Redaktion", ["redaktion"])


def add_entry(database: str, **columns: Any) -> UUID:
    source_id = new_id()
    values = {"provenance": SEED, "url": URL, **columns}
    names, marks = ", ".join(values), ", ".join(["%s"] * len(values))
    with psycopg.connect(database) as connection:
        connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'source')", (source_id,))
        connection.execute(
            f"INSERT INTO source (id, {names}) VALUES (%s, {marks})",  # noqa: S608 - the test's own names
            (source_id, *values.values()),
        )
    return source_id


def add_file(url: str) -> dict[str, Any]:
    file_id = new_id()
    with psycopg.connect(url) as connection:
        connection.execute(
            "INSERT INTO source_file (id, sha256, size_bytes, storage_key) VALUES (%s, %s, 4, %s)",
            (file_id, new_id().bytes * 2, f"sources/{file_id}"),
        )
    return {
        "file_id": file_id,
        "file_name": "lp.pdf",
        "mime": "application/pdf",
        "register_status": "acquired",
    }


def rows(url: str, query: str, *values: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(url) as connection:
        return connection.execute(query, values).fetchall()


def end(url: str, job_id: str, code: str, progress: dict[str, Any] | None = None) -> None:
    with psycopg.connect(url) as connection:
        connection.execute(
            "UPDATE job SET status = 'failed', finished_at = now(), error = %s, progress = %s WHERE id = %s",
            (Jsonb({"code": code, "message": ""}), Jsonb(progress) if progress else None, job_id),
        )


def rest(url: str, host: str, seconds: float) -> None:
    with psycopg.connect(url) as connection:
        connection.execute(
            "INSERT INTO host_throttle (host, next_at) VALUES (%s, now() + make_interval(secs => %s))",
            (host, seconds),
        )


def start(client: TestClient, source_id: UUID, who: Account) -> Any:
    return client.post(f"/api/v1/sources/{source_id}/fetch", headers=who[1])


def fetch_at(client: TestClient, source_id: UUID, who: Account) -> Any:
    return client.get(f"/api/v1/sources/{source_id}", headers=who[1]).json()["fetch"]


def test_an_editor_starts_the_fetch_as_a_job(client: TestClient, migrated: str, editor: Account) -> None:
    source_id = add_entry(migrated)

    answer = start(client, source_id, editor)

    assert answer.status_code == 202
    job = answer.json()
    assert (job["kind"], job["status"]) == ("source.fetch_listed", "queued")
    assert rows(migrated, "SELECT id, lane, payload, unique_key FROM job") == [
        (UUID(job["id"]), str(editor[0]), {"source_id": str(source_id)}, f"source.fetch:{source_id}")
    ]
    # ids alone: an address may say more than the audit is to keep
    assert rows(
        migrated, "SELECT actor_id, subject, details FROM audit_log WHERE action = 'source.fetch'"
    ) == [(editor[0], f"source:{source_id}", {"job": job["id"]})]
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=editor[1]).status_code == 200


def test_only_editors_fetch_a_candidate(client: TestClient, migrated: str) -> None:
    source_id = add_entry(migrated)
    reader = seed_account(migrated, "Lehrkraft", ["nutzer"])
    admin = seed_account(migrated, "Admin", ["admin"])

    assert client.post(f"/api/v1/sources/{source_id}/fetch").status_code == 401
    assert start(client, source_id, reader).status_code == 403
    assert rows(migrated, "SELECT count(*) FROM job") == [(0,)]
    # nor is a reader told how the fetch stands
    assert fetch_at(client, source_id, reader) is None
    assert start(client, source_id, admin).status_code == 202


def test_a_second_start_gives_the_first_back(client: TestClient, migrated: str, editor: Account) -> None:
    source_id = add_entry(migrated)
    another = seed_account(migrated, "Andere Redaktion", ["redaktion"])
    first = start(client, source_id, editor)

    again, others = start(client, source_id, editor), start(client, source_id, another)

    assert [answer.status_code for answer in (again, others)] == [200, 200]
    assert again.json()["id"] == others.json()["id"] == first.json()["id"]
    assert rows(migrated, "SELECT count(*) FROM job") == [(1,)]
    assert rows(migrated, "SELECT count(*) FROM audit_log WHERE action = 'source.fetch'") == [(1,)]
    # a fetch that has ended stands in nobody's way
    end(migrated, first.json()["id"], "download_refused")
    assert start(client, source_id, another).status_code == 202


def test_two_starts_at_once_make_one_fetch(client: TestClient, migrated: str, editor: Account) -> None:
    source_id = add_entry(migrated)

    async def both() -> list[Any]:
        return await asyncio.gather(*(asyncio.to_thread(start, client, source_id, editor) for _ in range(4)))

    answers = asyncio.run(both())

    assert sorted(answer.status_code for answer in answers) == [200, 200, 200, 202]
    assert len({answer.json()["id"] for answer in answers}) == 1
    assert rows(migrated, "SELECT count(*) FROM job") == [(1,)]


def test_what_cannot_be_fetched_is_refused_by_name(
    client: TestClient, migrated: str, editor: Account
) -> None:
    owner = seed_account(migrated, "Lehrkraft", ["nutzer"])
    entries = {
        "has_file": add_entry(migrated, **add_file(migrated)),
        "no_address": add_entry(migrated, url=None),
        "private_entry": add_entry(migrated, provenance="url", owner_id=owner[0]),
    }

    answers = {code: start(client, source_id, editor) for code, source_id in entries.items()}

    assert {code: (answer.status_code, answer.json()["code"]) for code, answer in answers.items()} == {
        code: (409, code) for code in entries
    }
    assert start(client, uuid4(), editor).status_code == 404
    assert rows(migrated, "SELECT count(*) FROM job") == [(0,)]
    assert [fetch_at(client, source_id, editor) for source_id in entries.values()] == [None] * 3


def test_a_fetch_counts_as_an_import_by_address(migrated: str, tmp_path: Path, editor: Account) -> None:
    first, second = add_entry(migrated), add_entry(migrated)
    with client_for(migrated, tmp_path, url_imports_per_minute=1) as client:
        assert start(client, first, editor).status_code == 202
        assert start(client, first, editor).status_code == 200  # the one there: it makes none
        refused = start(client, second, editor)
        imported = client.post("/api/v1/sources/import", headers=editor[1], json={"url": URL})

    assert (refused.status_code, refused.json()["code"]) == (429, "too_many_imports")
    assert 1 <= int(refused.headers["Retry-After"]) <= 60
    assert imported.status_code == 429  # one count for both
    assert rows(migrated, "SELECT count(*) FROM job") == [(1,)]


def test_starts_at_once_at_the_limit_follow_the_one_that_was_made(
    migrated: str, tmp_path: Path, editor: Account
) -> None:
    # each looks for a fetch before the first is there, and then waits for the count: the limit it meets is
    # the first one's, whose job there is to follow
    source_id = add_entry(migrated)

    async def together(limited: TestClient) -> list[Any]:
        return await asyncio.gather(*(asyncio.to_thread(start, limited, source_id, editor) for _ in range(4)))

    with client_for(migrated, tmp_path, url_imports_per_minute=1) as limited:
        answers = asyncio.run(together(limited))

    assert sorted(answer.status_code for answer in answers) == [200, 200, 200, 202]
    assert len({answer.json()["id"] for answer in answers}) == 1


def test_the_entry_says_how_its_fetch_stands(client: TestClient, migrated: str, editor: Account) -> None:
    source_id = add_entry(migrated)
    another = seed_account(migrated, "Andere Redaktion", ["redaktion"])
    nothing = {"job_id": None, "error_code": None, "rests_until": None}

    before = fetch_at(client, source_id, editor)
    job_id = start(client, source_id, editor).json()["id"]
    running = fetch_at(client, source_id, another)
    end(migrated, job_id, "robots_forbidden")

    assert before == nothing
    assert running == {**nothing, "job_id": job_id}
    assert fetch_at(client, source_id, another) == {**nothing, "error_code": "robots_forbidden"}


def test_the_entry_says_from_when_on_its_host_may_be_asked(
    client: TestClient, migrated: str, editor: Account
) -> None:
    source_id = add_entry(migrated)
    rest(migrated, "lehrplaene.example", 60)  # a turn a job waits for: no rest
    assert fetch_at(client, source_id, editor)["rests_until"] is None
    rest(migrated, "dateien.example", 3600)
    job_id = start(client, source_id, editor).json()["id"]

    # the address led on to another host, and that one rests
    end(migrated, job_id, "host_resting", {"code": "host_resting", "params": {"host": "dateien.example"}})

    found = fetch_at(client, source_id, editor)
    assert found["error_code"] == "host_resting"
    [(until,)] = rows(migrated, "SELECT next_at FROM host_throttle WHERE host = 'dateien.example'")
    assert datetime.fromisoformat(found["rests_until"]) == until


def test_a_host_held_off_by_the_check_is_said_before_any_fetch(
    client: TestClient, migrated: str, editor: Account
) -> None:
    source_id = add_entry(migrated, url="https://LEHRPLAENE.example:8443/a.pdf")
    rest(migrated, "lehrplaene.example", 3600)

    assert fetch_at(client, source_id, editor)["rests_until"] is not None


def test_the_entry_s_own_host_at_rest_is_said_where_the_one_met_rests_no_longer(
    client: TestClient, migrated: str, editor: Account
) -> None:
    source_id = add_entry(migrated)
    job_id = start(client, source_id, editor).json()["id"]
    end(migrated, job_id, "host_resting", {"code": "host_resting", "params": {"host": "dateien.example"}})
    rest(migrated, "lehrplaene.example", 3600)

    first = fetch_at(client, source_id, editor)["rests_until"]
    rest(migrated, "dateien.example", 7200)  # both at rest: the later time, as the way asks both
    both = fetch_at(client, source_id, editor)["rests_until"]

    times = dict(rows(migrated, "SELECT host, next_at FROM host_throttle"))
    assert first is not None and datetime.fromisoformat(first) == times["lehrplaene.example"]
    assert datetime.fromisoformat(both) == times["dateien.example"]
