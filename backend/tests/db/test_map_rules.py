"""What the map holds of frozen documents, written anew for a later state of its rules (plan M4 A3, R9;
``python -m app.db.map_rules``): until then a document stays where it is, and what a hand set stays after."""

import asyncio
import json
import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from app.db import document_measures, facets, map_rules
from app.db.draft_copy import copy_document
from app.db.facets import set_facets
from app.db.freezing import freeze
from app.db.map_rules import Renewed, not_counted, older_rules, renew_map
from app.db.nodes import lock_tree
from app.domain.map_rules import MAP_RULES
from tests.db.l1 import add_conversion, add_document, add_specification, publish
from tests.db.test_editing import document
from tests.db.test_freeze import BASE, ready
from tests.db.test_nodes import connection, url, waiting_for_a_lock
from tests.support import without_settings_variables

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

BACKEND = Path(__file__).resolve().parents[2]
STATES = """
SELECT rule_version FROM specification_facet UNION SELECT rule_version FROM document_measure ORDER BY 1
"""


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


@pytest.fixture
async def frozen(connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any) -> UUID:
    """The specification of a curriculum for physics, frozen and published."""
    made = add_specification(sync, document.id, title="Klassen 5\u20136", field_text="Physik")
    await ready(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    publish(sync, document.id)
    return made


@pytest.fixture
def next_rules(monkeypatch: pytest.MonkeyPatch) -> int:
    """The rules one state on."""
    for module in (facets, document_measures, map_rules):
        monkeypatch.setattr(module, "MAP_RULES", MAP_RULES + 1)
    return MAP_RULES + 1


def on_the_map(sync: psycopg.Connection) -> list[tuple[Any, ...]]:
    """Of each curriculum on the map its subject, whether older rules told of its document, and whether
    something of that is not counted."""
    return sync.execute(
        f"SELECT f.subject_key, {older_rules('m')}, {not_counted('m')}"  # noqa: S608 - fixed parts
        " FROM mapped_document m LEFT JOIN specification_facet f ON f.document_id = m.id"
    ).fetchall()


def states(sync: psycopg.Connection) -> list[int]:
    return [state for (state,) in sync.execute(STATES)]


async def test_a_document_of_older_rules_stays_in_its_cell_until_it_is_counted_anew(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, frozen: UUID, next_rules: int
) -> None:
    sync.execute("UPDATE specification_facet SET subject_key = 'chemie'")  # as the rules before told it
    assert on_the_map(sync) == [("chemie", True, False)]

    assert await renew_map(connection) == Renewed(documents=1, failed=0)

    assert on_the_map(sync) == [("physik", False, False)]
    assert states(sync) == [next_rules]
    assert await renew_map(connection) == Renewed(documents=0, failed=0)


async def test_what_a_hand_set_stays_and_counts_as_told_by_the_new_rules(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    frozen: UUID,
    document: Any,
    next_rules: int,
) -> None:
    sync.execute(
        "UPDATE specification_facet SET subject_key = 'chemie', subject_basis = 'human', grade_from = 1"
    )

    assert await renew_map(connection) == Renewed(documents=1, failed=0)

    found = sync.execute(
        "SELECT subject_key, subject_basis, grade_from, rule_version FROM specification_facet"
    ).fetchall()
    assert found == [("chemie", "human", 5, next_rules)]


async def test_older_rules_of_the_numbers_alone_are_told_too(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    frozen: UUID,
    document: Any,
    next_rules: int,
) -> None:
    # a hand sets a fact after the update: that row is of the new rules, the document's numbers are not
    [(revision,)] = sync.execute("SELECT revision FROM specification_facet").fetchall()
    await set_facets(connection, document.id, frozen, revision, {"subject": "chemie"})
    assert on_the_map(sync) == [("chemie", True, False)]

    assert await renew_map(connection) == Renewed(documents=1, failed=0)
    assert on_the_map(sync) == [("chemie", False, False)]


async def test_older_rules_of_a_curriculum_alone_are_told_too(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, frozen: UUID, next_rules: int
) -> None:
    sync.execute("UPDATE document_measure SET rule_version = %s", (next_rules,))
    assert on_the_map(sync) == [("physik", True, False)]

    assert await renew_map(connection) == Renewed(documents=1, failed=0)
    assert states(sync) == [next_rules]


@pytest.mark.parametrize("table", ["specification_facet", "document_measure"])
async def test_a_document_an_image_before_froze_is_counted_by_the_command(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, frozen: UUID, next_rules: int, table: str
) -> None:
    sync.execute(f"DELETE FROM {table}")  # noqa: S608 - the test's own names
    # told once: what of it older rules wrote is no second reason
    [(_, older, missing)] = on_the_map(sync)
    assert (older, missing) == (False, True)

    assert await renew_map(connection) == Renewed(documents=1, failed=0)

    assert on_the_map(sync) == [("physik", False, False)]
    [(numbers,)] = sync.execute("SELECT count(*) FROM document_measure").fetchall()
    assert numbers == 4  # nodes, depth, statements, one kind


async def test_a_draft_is_not_written_and_rows_of_later_rules_stay(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, frozen: UUID, document: Any
) -> None:
    sync.execute("UPDATE specification_facet SET rule_version = 77")
    sync.execute("UPDATE document_measure SET rule_version = 77")
    copy = await copy_document(connection, document.id)

    assert await renew_map(connection) == Renewed(documents=0, failed=0)

    assert states(sync) == [77]
    assert sync.execute("SELECT FROM document_measure WHERE document_id = %s", (copy,)).fetchall() == []


@pytest.mark.parametrize(
    ("later", "missing"),
    [("specification_facet", "document_measure"), ("document_measure", "specification_facet")],
)
async def test_a_document_later_rules_told_of_is_left_though_something_is_missing(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, frozen: UUID, later: str, missing: str
) -> None:
    # as where a newer image set a fact by hand meanwhile: its own command counts the rest
    sync.execute(f"UPDATE {later} SET rule_version = 77")  # noqa: S608 - the test's own names
    sync.execute(f"DELETE FROM {missing}")  # noqa: S608 - the test's own names

    assert await renew_map(connection) == Renewed(documents=0, failed=0)

    assert states(sync) == [77]


async def test_a_second_run_waits_for_the_first_and_finds_nothing_left(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, frozen: UUID, document: Any,
    next_rules: int,
) -> None:  # fmt: skip
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as second:
        async with connection.transaction():
            await lock_tree(connection, document.id)
            waiting = asyncio.create_task(renew_map(second))
            async with await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher:
                await waiting_for_a_lock(watcher, second.info.backend_pid)
            assert await renew_map(connection) == Renewed(documents=1, failed=0)
        assert await waiting == Renewed(documents=0, failed=0)

    assert states(sync) == [next_rules]


async def test_a_document_that_fails_holds_no_other_up_and_no_log_line_tells_its_words(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, frozen: UUID, document: Any,
    next_rules: int, caplog: pytest.LogCaptureFixture,
) -> None:  # fmt: skip
    # another frozen document, whose rows the database refuses
    broken = add_document(sync, add_conversion(sync, b"\x02" * 32), iri=BASE + "doc/broken")
    add_specification(sync, broken, title="Geheimer Wortlaut", field_text="Chemie")
    sync.execute("UPDATE document SET frozen_at = '2000-01-01' WHERE id = %s", (broken,))
    sync.execute(
        "ALTER TABLE specification_facet ADD CONSTRAINT refused CHECK (subject_key <> 'chemie') NOT VALID"
    )

    with caplog.at_level(logging.WARNING, logger="app.db.map_rules"):
        assert await renew_map(connection) == Renewed(documents=1, failed=1)

    assert states(sync) == [next_rules]
    [line] = [record.getMessage() for record in caplog.records]
    assert str(broken) in line
    assert "CheckViolation" in line
    assert "chemie" not in line.lower()
    assert "wortlaut" not in line.lower()


def run_command(database_url: str) -> subprocess.CompletedProcess[str]:
    with without_settings_variables():
        environment = {**os.environ, "DATABASE_URL": database_url, "LOG_FORMAT": "json"}
    return subprocess.run(  # this interpreter and a fixed module
        [sys.executable, "-m", "app.db.map_rules"],
        cwd=BACKEND, env=environment, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip


async def test_the_command_prints_counts_alone_and_says_by_its_code_whether_all_are_written(
    url: str, sync: psycopg.Connection, frozen: UUID
) -> None:
    sync.execute("DELETE FROM document_measure")

    done = run_command(url)
    assert done.returncode == 0, done.stderr
    assert [json.loads(line) for line in done.stdout.splitlines()] == [{"documents": 1, "failed": 0}]

    sync.execute("DELETE FROM document_measure")
    sync.execute("ALTER TABLE document_measure ADD CONSTRAINT refused CHECK (value < 0) NOT VALID")
    done = run_command(url)
    assert (done.returncode, json.loads(done.stdout)) == (1, {"documents": 0, "failed": 1})


async def test_a_database_gone_meanwhile_ends_the_run_and_counts_nothing(
    url: str, sync: psycopg.Connection, frozen: UUID
) -> None:
    sync.execute("DELETE FROM document_measure")
    sync.execute(
        "CREATE FUNCTION gone() RETURNS trigger LANGUAGE plpgsql AS"
        " $$ BEGIN PERFORM pg_terminate_backend(pg_backend_pid()); RETURN NEW; END $$"
    )
    sync.execute("CREATE TRIGGER gone BEFORE INSERT ON document_measure FOR EACH ROW EXECUTE FUNCTION gone()")

    done = run_command(url)

    assert (done.returncode, done.stdout) == (1, "")
    assert len(done.stderr.splitlines()) == 1
    assert "stopped" in done.stderr


async def test_what_the_database_says_as_it_ends_the_run_is_not_told(
    url: str, sync: psycopg.Connection, frozen: UUID
) -> None:
    sync.execute(
        "CREATE FUNCTION refuse() RETURNS boolean LANGUAGE plpgsql AS"
        " $$ BEGIN RAISE EXCEPTION 'Geheimer Wortlaut'; END $$"
    )
    sync.execute("ALTER TABLE document_measure RENAME TO moved")
    sync.execute("CREATE VIEW document_measure AS SELECT * FROM moved WHERE refuse()")

    done = run_command(url)

    assert (done.returncode, done.stdout) == (1, "")
    assert "counting for the map stopped: RaiseException P0001" in done.stderr
    assert "Wortlaut" not in done.stderr


def test_a_database_the_command_cannot_reach_ends_it_in_one_log_line() -> None:
    done = run_command("postgresql://nobody@127.0.0.1:1/none")

    assert (done.returncode, done.stdout) == (1, "")
    assert len(done.stderr.splitlines()) == 1
    assert "counting for the map stopped" in done.stderr
    assert "connection" in done.stderr, "the operator is told what is wrong"
