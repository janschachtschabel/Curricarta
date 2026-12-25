"""What Wikipedia's articles say of Wikidata's items (app/db/introductions.py; plan M3d B3), read by the item
from the active release alone. Every article is invented."""

from collections.abc import AsyncIterator
from datetime import date

import psycopg
import pytest

from app.db import introductions
from app.db.authority import Entry
from app.db.introductions import Introduction, introductions_of
from app.db.migrate import migrate
from tests.db.authority_rows import entry, release
from tests.db.test_authority_search import led_by

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
FIRST, SECOND, THIRD = "Q900000001", "Q900000002", "Q900000003"


@pytest.fixture
async def connection(database_url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    migrate(database_url)
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as opened:
        yield opened


def article(item: str, title: str, text: str | None = "Erfunden.") -> Entry:
    return entry(item, title, kind="article", description=text)


async def test_the_items_asked_have_their_introductions(connection: psycopg.AsyncConnection) -> None:
    await release(connection, "wikidata", entry(SECOND, "Folge", description="Kein Artikel."))
    await release(
        connection, "wikipedia", article(FIRST, "Folge (Glimmer)", "Es glimmt."), article(THIRD, "Kette")
    )

    # an item without an article has none, one named twice has one, and nobody asked for the third
    assert await introductions_of(connection, [FIRST, SECOND, FIRST]) == {
        FIRST: Introduction("Folge (Glimmer)", "Es glimmt.", date(2026, 12, 1))
    }
    assert await introductions_of(connection, []) == {}


async def test_the_active_release_alone_is_read(connection: psycopg.AsyncConnection) -> None:
    assert await introductions_of(connection, [FIRST]) == {}  # none loaded
    await release(connection, "wikipedia", article(FIRST, "Folge"), article(SECOND, "Reihe"))
    await release(connection, "wikipedia", article(FIRST, "Folge", "Neu gesagt."), version="2027-01-01")

    found = await introductions_of(connection, [FIRST, SECOND])

    assert {item: each.text for item, each in found.items()} == {FIRST: "Neu gesagt."}


async def test_an_article_that_says_nothing_has_no_introduction(connection: psycopg.AsyncConnection) -> None:
    await release(connection, "wikipedia", article(FIRST, "Folge", None))

    assert await introductions_of(connection, [FIRST]) == {}


async def test_each_item_is_looked_up_by_itself(connection: psycopg.AsyncConnection) -> None:
    many = [f"Q{900000000 + number}" for number in range(20_000)]
    await release(connection, "wikipedia", *(article(item, "Folge") for item in many))

    # before the server has counted the rows, as after a load, and after
    for _ in range(2):
        for asked in (many[:1], many[:50]):
            assert await led_by(connection, (introductions._OF_ITEMS, {"items": asked})) == {
                "authority_source_pkey", "authority_release_id_source_key", "authority_entry_pkey",
            }  # fmt: skip
        await connection.execute("ANALYZE authority_entry")
