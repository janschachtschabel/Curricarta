"""The words a frozen document is searched by (plan M4 A5; app/db/section_words.py): written as it is frozen,
and by ``python -m app.db.map_rules`` for one that was frozen before."""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from app.db.freezing import freeze
from app.db.map_rules import Renewed, renew_map
from app.db.map_writing import write_map
from app.db.section_words import write_section_words
from tests.db.l1 import add_node, add_statement
from tests.db.test_editing import document
from tests.db.test_freeze import BASE, REJECTED, ready
from tests.db.test_nodes import connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


def stored(sync: psycopg.Connection) -> list[tuple[str, str]]:
    return sync.execute(
        "SELECT title_words::text, words::text FROM section_words JOIN node ON id = node_id"
        " ORDER BY original_title DESC"
    ).fetchall()


async def test_a_freeze_writes_the_words_of_what_others_are_shown(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)  # "Optik" with three statements, one rejected, and "Licht" beneath
    assert stored(sync) == []

    await freeze(connection, document.id, BASE, accept_violations=False)

    # stems without their places: how often and where they stand is not kept
    assert stored(sync) == [("'optik'", "'mess' 'optik' 'pruf'"), ("'licht'", "'licht'")]


async def test_a_document_frozen_before_gets_its_words_by_the_command(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    before = stored(sync)
    assert await renew_map(connection) == Renewed(documents=0, failed=0)
    sync.execute("DELETE FROM section_words")

    assert await renew_map(connection) == Renewed(documents=1, failed=0)

    assert stored(sync) == before != []
    assert await renew_map(connection) == Renewed(documents=0, failed=0)


async def test_a_document_without_a_section_is_not_due_for_good(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    sync.execute("UPDATE node SET review_status_iri = %s", (REJECTED,))
    await freeze(connection, document.id, BASE, accept_violations=False)

    assert stored(sync) == []
    assert await renew_map(connection) == Renewed(documents=0, failed=0)


async def test_written_again_what_is_gone_is_gone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = add_node(sync, document.id, original_title="Optik")
    below = add_node(sync, document.id, top, original_title="Licht")
    add_statement(sync, document.id, below, verbatim="Sie messen.")
    await write_map(connection, document.id)
    assert len(stored(sync)) == 2

    sync.execute("UPDATE node SET review_status_iri = %s WHERE id = %s", (REJECTED, below))
    await write_map(connection, document.id)
    assert stored(sync) == [("'optik'", "'optik'")]

    sync.execute("DELETE FROM node")
    assert stored(sync) == [], "nor do they outlive their section"


async def test_a_section_of_more_words_than_a_vector_holds_does_not_refuse_the_freeze(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = add_node(sync, document.id, original_title="Alles")
    for place in range(30):
        words = " ".join(f"x{place * 2500 + n:05}" for n in range(2500))
        add_statement(sync, document.id, top, position=place + 1, verbatim=words)

    await write_section_words(connection, document.id)

    [(kept,)] = sync.execute("SELECT length(words) FROM section_words").fetchall()
    assert kept > 30_000
