"""Ids are UUIDv7 (RFC 9562): time-ordered, so an index on them stays compact."""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.ids import new_id


def test_an_id_is_a_version_7_uuid_of_the_rfc_variant() -> None:
    value = new_id()

    assert isinstance(value, uuid.UUID)
    assert value.version == 7
    assert value.variant == uuid.RFC_4122


def test_an_id_carries_the_current_time_in_milliseconds() -> None:
    before = time.time_ns() // 1_000_000
    value = new_id()
    after = time.time_ns() // 1_000_000

    assert before <= value.int >> 80 <= after


def test_ids_made_later_sort_later() -> None:
    first = new_id()
    time.sleep(0.002)
    second = new_id()

    assert first < second


def test_ids_made_at_once_differ() -> None:
    assert len({new_id() for _ in range(10_000)}) == 10_000


def test_ids_made_in_one_millisecond_sort_as_they_were_made(monkeypatch: pytest.MonkeyPatch) -> None:
    # A statement's anchors are written at once and read back by their ids (app/db/anchors.py)
    monkeypatch.setattr(time, "time_ns", lambda: 1_700_000_000_000_000_000)

    made = [new_id() for _ in range(10_000)]

    assert made == sorted(made)
    assert len(set(made)) == 10_000
    assert {value.int >> 80 for value in made} == {1_700_000_000_000}
    assert {(value.version, value.variant) for value in made} == {(7, uuid.RFC_4122)}


def test_ids_made_by_threads_at_once_sort_in_each_as_they_were_made(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "time_ns", lambda: 1_700_000_001_000_000_000)

    with ThreadPoolExecutor(8) as threads:
        each = list(threads.map(lambda _: [new_id() for _ in range(2_000)], range(8)))

    assert all(made == sorted(made) for made in each)
    assert len({value for made in each for value in made}) == 16_000
