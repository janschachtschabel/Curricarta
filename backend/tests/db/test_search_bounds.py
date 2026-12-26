"""What one search in the wording may take, and the one moment it reads (plan M4 A5; app/db/search_bounds.py,
app/db/wording_search.py)."""

import asyncio
from typing import Any

import psycopg
import pytest

from app.db import search_bounds
from app.db.search_bounds import SearchTooLong
from app.db.source_queries import Reader
from app.db.wording_search import SearchFilters, SearchPage, search_wording
from tests.db.searched_plans import LIGHT, STRANGER, a_draft, a_plan, an_entry, numbers, search
from tests.db.test_wording_search import connection

pytestmark = pytest.mark.pg
__all__ = ["connection"]  # the fixture, shared


class Watched(psycopg.AsyncConnection[Any]):
    """A connection that does ``before`` ahead of each query of a search that reads sections."""

    before: Any = None

    async def execute(self, query: Any, params: Any = None, **options: Any) -> Any:
        if self.before is not None and isinstance(params, dict) and "query" in params:
            await self.before(super().execute)
        return await super().execute(query, params, **options)


def watched(
    connection: psycopg.Connection, before: Any, who: Any = STRANGER, options: str = ""
) -> SearchPage:
    async def asked() -> SearchPage:
        async with await Watched.connect(
            connection.info.dsn, password=connection.info.password, options=options
        ) as beside:
            beside.before = before
            reader = Reader(who, sees_all=False, verbatim="full", opened=True)
            page = await search_wording(beside, reader, "Brechung", SearchFilters(), limit=20, offset=0)
            shown = await (await beside.execute("SHOW transaction_isolation")).fetchone()
            assert shown == ("read committed",), "none of it is left to the connection's next use"
            return page

    return asyncio.run(asked(), loop_factory=asyncio.SelectorEventLoop)


def test_a_search_reads_one_moment(connection: psycopg.Connection) -> None:
    made = an_entry(connection)
    a_draft(connection, made, {"Thema": ["Sie beschreiben die Brechung."]})
    seen = 0

    async def then_gone(_: Any) -> None:
        nonlocal seen
        seen += 1
        if seen == 2:  # found, and not yet shown
            connection.execute("DELETE FROM statement")

    [found] = watched(connection, then_gone, made["owner"]).documents

    assert seen == 2
    assert [hit.excerpt is not None for hit in found.first] == [True]


@pytest.mark.parametrize(("configured", "most"), [("", 10_000), ("-c statement_timeout=8000", 8_000)])
def test_a_search_is_bounded_and_not_compiled(
    connection: psycopg.Connection, configured: str, most: int
) -> None:
    a_plan(connection, LIGHT)
    told: list[tuple[str, str, int]] = []

    async def look(execute: Any) -> None:
        cursor = await execute(
            "SELECT current_setting('jit'), current_setting('transaction_read_only'), setting::integer"
            " FROM pg_settings WHERE name = 'statement_timeout'"
        )
        told.append(await cursor.fetchone())

    watched(connection, look, options=configured)

    assert [(jit, read_only) for jit, read_only, _ in told] == [("off", "on")] * 2
    first, second = (timeout for *_, timeout in told)
    assert most - 5_000 < second <= first <= most, "what the queries before took is off the time left"


def test_a_search_that_takes_too_long_ends(
    connection: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_plan(connection, LIGHT)
    monkeypatch.setattr(search_bounds, "SECONDS", 0.5)

    with connection.transaction():
        connection.execute("LOCK TABLE section_words")
        connection.execute("SET LOCAL idle_in_transaction_session_timeout = '20s'")  # should it not end
        with pytest.raises(SearchTooLong):
            search(connection, "Brechung")


def test_drafts_are_searched_up_to_an_amount_of_text(
    connection: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = an_entry(connection)
    said = "Brechung " + "x" * 91  # 100 signs
    for age, (title, times) in enumerate({"neu": 3, "groß": 9, "alt": 5, "älter": 4}.items()):
        draft = a_draft(connection, made, {"T": [said] * times}, title=title)
        connection.execute(
            "UPDATE document SET edited_at = now() - make_interval(mins => %s) WHERE id = %s", (age, draft)
        )
    monkeypatch.setattr(search_bounds, "DRAFT_SIGNS", 900)

    page = search(connection, "Brechung", made["owner"])

    assert {found.title for found in page.documents} == {"neu", "alt"}, "one too large keeps none out"
    assert numbers(page) == (2, 0, 0, 2)
