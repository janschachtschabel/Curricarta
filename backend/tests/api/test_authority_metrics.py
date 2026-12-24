"""What /metrics says of the authority data (plan M3c B5): the day each source's active release was made, and
whether its last load failed. The loads are the command's own (app/authority/load.py), of invented files."""

import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest
from prometheus_client import REGISTRY

from app.api import internal as internal_api
from app.api.internal import READY_TIMEOUT_S
from app.authority import load
from app.authority.files import Dump
from app.db.authority import Source
from app.db.migrate import migrate
from tests.api.test_metrics import READS_FAILED, WITHOUT_A_DEADLINE_S, add_job, sample, scraping
from tests.authority.test_load import subjects
from tests.support import kept_logging, lock_held, without_settings_variables

pytestmark = pytest.mark.pg

RELEASED = "curricarta_authority_released_timestamp_seconds"
FAILED = "curricarta_authority_last_load_failed"
MADE_ON = datetime(2026, 1, 2, tzinfo=UTC).timestamp()  # as tests/authority/dumps.py says of each dump

Load = Callable[[dict[Source, Dump]], int]


@pytest.fixture(autouse=True)
def every_scrape_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(internal_api, "QUEUE_READ_EVERY_S", 0)


@pytest.fixture
def url(database_url: str) -> str:
    migrate(database_url)
    return database_url


@pytest.fixture
def loaded(url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Load]:
    """The load command on this database: its exit code."""

    def run(dumps: dict[Source, Dump]) -> int:
        monkeypatch.setenv("DATABASE_URL", url)
        return load.main([str(tmp_path)], dumps=dumps)

    with without_settings_variables(), kept_logging():
        yield run


def told(name: str) -> dict[str, float]:
    """What the last scrape says of each source, by ``name``."""
    return {
        found.labels["source"]: found.value
        for family in REGISTRY.collect()
        if family.name == name
        for found in family.samples
    }


def test_the_age_of_a_release_is_measured(url: str, loaded: Load, tmp_path: Path) -> None:
    assert loaded(subjects(tmp_path, "Wort")) == 0

    with scraping(url) as client:
        text = client.get("/metrics").text

    # the day its files were made, not the one they were loaded on
    assert told(RELEASED) == {"gnd": MADE_ON}
    assert told(FAILED) == {"gnd": 0}
    assert f'{RELEASED}{{source="gnd"}}' in text


def test_a_source_never_loaded_raises_no_alarm(url: str, loaded: Load, tmp_path: Path) -> None:
    assert loaded(subjects(tmp_path, "Wort")) == 0
    with scraping(url) as client:
        client.get("/metrics")
        assert told(RELEASED)
        # as after a backup restored without the authority data (docs/uebergabe/sicherung.md)
        with psycopg.connect(url) as connection:
            connection.execute("DELETE FROM authority_source")

        response = client.get("/metrics")

    # no series: a rule on either finds nothing, and no source reads as made in 1970
    assert response.status_code == 200
    assert (told(RELEASED), told(FAILED)) == ({}, {})


def test_a_failed_first_load_is_told_without_an_age(url: str, loaded: Load, tmp_path: Path) -> None:
    dumps = subjects(tmp_path, "Wort")
    (tmp_path / dumps["gnd"].files[0].path).unlink()
    assert loaded(dumps) == 1

    with scraping(url) as client:
        client.get("/metrics")

    assert (told(RELEASED), told(FAILED)) == ({}, {"gnd": 1})


def test_a_failed_load_shows_until_the_next_good_one(url: str, loaded: Load, tmp_path: Path) -> None:
    dumps = subjects(tmp_path, "Wort")
    file = tmp_path / dumps["gnd"].files[0].path
    content = file.read_bytes()
    assert loaded(dumps) == 0
    file.unlink()
    assert loaded(dumps) == 1

    with scraping(url) as client:
        client.get("/metrics")
        client.get("/metrics")
        # the release before is still read, and as old as it was
        assert (told(FAILED), told(RELEASED)) == ({"gnd": 1}, {"gnd": MADE_ON})

        file.write_bytes(content)
        assert loaded(dumps) == 0  # unchanged: as good as loaded
        client.get("/metrics")

    assert (told(FAILED), told(RELEASED)) == ({"gnd": 0}, {"gnd": MADE_ON})


def test_the_queue_is_told_where_the_authority_data_cannot_be_read(
    url: str, loaded: Load, tmp_path: Path
) -> None:
    assert loaded(subjects(tmp_path, "Wort")) == 0
    with scraping(url) as client:
        client.get("/metrics")
        add_job(url, "source.fetch")
        failed = sample(READS_FAILED)
        held = "LOCK TABLE authority_source IN ACCESS EXCLUSIVE MODE"
        with lock_held(url, held, at_most_s=WITHOUT_A_DEADLINE_S):
            started = time.monotonic()
            response = client.get("/metrics")
            elapsed = time.monotonic() - started
        add_job(url, "source.fetch")
        client.get("/metrics")  # the connection is good for the next read

    assert response.status_code == 200
    assert elapsed < 5 * READY_TIMEOUT_S
    assert 'curricarta_queue_jobs{kind="source.fetch",status="queued"} 1.0' in response.text
    assert f'{RELEASED}{{source="gnd"}}' in response.text  # the last values stand
    assert sample(READS_FAILED) == failed
    assert sample("curricarta_queue_jobs", kind="source.fetch", status="queued") == 2
