"""What /metrics says of the batches (plan M4v B2): the sources of those under way by state, read beside the
queue and apart from it."""

import time

import psycopg
import pytest

from app.api import internal as internal_api
from app.api.internal import READY_TIMEOUT_S
from app.core.ids import new_id
from app.db.migrate import migrate
from tests.api.test_metrics import READS_FAILED, WITHOUT_A_DEADLINE_S, add_job, sample, scraping
from tests.support import lock_held

pytestmark = pytest.mark.pg


def add_batch(url: str, state: str, items: list[str]) -> None:
    batch, account = new_id(), new_id()
    with psycopg.connect(url) as connection:
        connection.execute(
            "INSERT INTO account (id, name) VALUES (%s, %s)", (account, f"konto-{account.hex}")
        )
        connection.execute(
            "INSERT INTO batch (id, account_id, title, request_key, request_digest, state)"
            " VALUES (%s, %s, 'Physik', gen_random_uuid(), sha256(''), %s)",
            (batch, account, state),
        )
        for position, item in enumerate(items, start=1):
            connection.execute(
                "INSERT INTO batch_item (batch_id, position, sector, state) VALUES (%s, %s, 'school', %s)",
                (batch, position, item),
            )


def told(state: str) -> float | None:
    return sample("curricarta_batch_items", state=state)


def test_the_sources_of_the_batches_under_way_are_counted_by_state(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(internal_api, "QUEUE_READ_EVERY_S", 0)  # every scrape reads
    migrate(database_url)
    add_batch(database_url, "preparing", ["waiting", "waiting", "fetching"])
    add_batch(database_url, "ready", ["waiting", "prepared"])
    add_batch(database_url, "done", ["done", "failed"])
    add_batch(database_url, "cancelled", ["skipped", "converting"])

    with scraping(database_url) as client:
        client.get("/metrics")

        states = ("waiting", "fetching", "prepared", "converting", "done", "failed", "skipped")
        assert [told(state) for state in states] == [3, 1, 1, 0, 0, 0, 0]

        # a state without a source reads zero, not its last value
        with psycopg.connect(database_url) as connection:
            connection.execute("UPDATE batch SET state = 'done'")
        client.get("/metrics")
        assert (told("waiting"), told("prepared")) == (0, 0)


def test_how_long_a_batch_stands_is_told_and_goes_back_to_zero(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(internal_api, "QUEUE_READ_EVERY_S", 0)
    migrate(database_url)
    add_batch(database_url, "preparing", ["waiting"])
    with psycopg.connect(database_url) as connection:
        connection.execute("UPDATE batch SET created_at = now() - interval '2 hours'")
        connection.execute("UPDATE batch_item SET changed_at = now() - interval '2 hours'")

    with scraping(database_url) as client:
        client.get("/metrics")
        assert 7200 <= sample("curricarta_batch_standing_seconds") < 7300

        with psycopg.connect(database_url) as connection:
            connection.execute("UPDATE batch SET state = 'cancelled'")
        client.get("/metrics")
        assert sample("curricarta_batch_standing_seconds") == 0


def test_the_queue_is_told_where_the_batches_cannot_be_read(database_url: str) -> None:
    migrate(database_url)
    add_job(database_url, "source.fetch")
    with scraping(database_url) as client:
        failed = sample(READS_FAILED)
        with lock_held(
            database_url, "LOCK TABLE batch IN ACCESS EXCLUSIVE MODE", at_most_s=WITHOUT_A_DEADLINE_S
        ):
            started = time.monotonic()
            response = client.get("/metrics")
            elapsed = time.monotonic() - started

    assert response.status_code == 200
    assert elapsed < 5 * READY_TIMEOUT_S
    assert 'curricarta_queue_jobs{kind="source.fetch",status="queued"} 1.0' in response.text
    assert sample(READS_FAILED) == failed
