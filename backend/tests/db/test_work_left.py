"""Two editors at once, of whom one leaves the work the other takes or leaves (plan M4): the work goes with
its last document and never from under one, and neither waits for the other for good."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from uuid import UUID

import psycopg
import pytest

from app.db.document_meta import ExistingWork, NewWork, set_work
from app.db.documents import DocumentError
from tests.db.test_document_meta import another
from tests.db.test_editing import document
from tests.db.test_nodes import connection, owner, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing
type Step = Callable[[psycopg.AsyncConnection], Awaitable[object]]


@pytest.fixture
async def second(url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as other:
        yield other


async def waits(watcher: psycopg.AsyncConnection, connection: psycopg.AsyncConnection) -> None:
    """Until the session waits for a lock: the row's holder, or the one who waits for that already."""
    query = "SELECT FROM pg_stat_activity WHERE pid = %s AND wait_event_type = 'Lock'"
    async with asyncio.timeout(20):
        while await (await watcher.execute(query, (connection.info.backend_pid,))).fetchone() is None:
            await asyncio.sleep(0.05)


async def in_turn(
    url: str, one: psycopg.AsyncConnection, first: Step, other: psycopg.AsyncConnection, then: Step
) -> object:
    """``then`` begun while ``first`` is done and not committed: it waits for that, and what it says."""
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher:
        async with one.transaction():
            await first(one)
            waiting = asyncio.ensure_future(then(other))
            await waits(watcher, other)
        [said] = await asyncio.wait_for(asyncio.gather(waiting, return_exceptions=True), 20)
        return said


async def titles(connection: psycopg.AsyncConnection) -> list[str]:
    rows = await (await connection.execute("SELECT title FROM work ORDER BY title")).fetchall()
    return [title for (title,) in rows]


async def test_a_work_taken_while_it_is_left_is_there_or_told_gone(
    url: str, connection: psycopg.AsyncConnection, second: psycopg.AsyncConnection, document: Any
) -> None:
    reader, beside = owner(document), await another(connection, document)
    for leaves_first in (True, False):
        name = f"w-{leaves_first}".lower()
        held = await set_work(connection, reader, document.id, NewWork(name, "DE-NW", name))
        assert held is not None
        work = held.work_id

        async def leave(at: psycopg.AsyncConnection, name: str = name) -> object:
            return await set_work(at, reader, document.id, NewWork(f"{name}-neu", "DE-NW", f"{name}-neu"))

        async def take(at: psycopg.AsyncConnection, work: UUID = work) -> object:
            return await set_work(at, reader, beside.id, ExistingWork(work))

        first, then = (leave, take) if leaves_first else (take, leave)
        said = await in_turn(url, connection, first, second, then)

        if leaves_first:
            assert isinstance(said, DocumentError)
            assert said.code == "no_work"
        else:
            assert not isinstance(said, BaseException)
        assert (name in await titles(connection)) is not leaves_first


async def test_of_two_leaving_a_work_at_once_the_last_takes_it_away(
    url: str, connection: psycopg.AsyncConnection, second: psycopg.AsyncConnection, document: Any
) -> None:
    reader, beside = owner(document), await another(connection, document)
    held = await set_work(connection, reader, document.id, NewWork("alt", "DE-NW", "alt"))
    assert held is not None
    await set_work(connection, reader, beside.id, ExistingWork(held.work_id))

    said = await in_turn(
        url,
        connection,
        lambda at: set_work(at, reader, document.id, NewWork("a", "DE-NW", "a")),
        second,
        lambda at: set_work(at, reader, beside.id, NewWork("b", "DE-NW", "b")),
    )

    assert not isinstance(said, BaseException)
    assert await titles(connection) == ["a", "b"]


async def test_two_changing_places_do_not_wait_for_each_other_for_good(
    url: str, connection: psycopg.AsyncConnection, second: psycopg.AsyncConnection, document: Any
) -> None:
    # each leaves what the other takes: the works are locked by their ids, whichever is which
    reader, beside = owner(document), await another(connection, document)
    ours = await set_work(connection, reader, document.id, NewWork("a", "DE-NW", "a"))
    theirs = await set_work(connection, reader, beside.id, NewWork("b", "DE-NW", "b"))
    assert ours is not None
    assert theirs is not None
    low, high = sorted([ours.work_id, theirs.work_id])

    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as holder,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with holder.transaction():
            await holder.execute("SELECT FROM work WHERE id = %s FOR UPDATE", (low,))
            both = [
                asyncio.ensure_future(
                    set_work(connection, reader, document.id, ExistingWork(theirs.work_id))
                ),
                asyncio.ensure_future(set_work(second, reader, beside.id, ExistingWork(ours.work_id))),
            ]
            for each in (connection, second):
                await waits(watcher, each)
            # neither holds the other's yet
            await holder.execute("SELECT FROM work WHERE id = %s FOR UPDATE NOWAIT", (high,))
        said = await asyncio.wait_for(asyncio.gather(*both, return_exceptions=True), 20)

    refused = [each for each in said if isinstance(each, BaseException)]
    assert [getattr(each, "code", each) for each in refused] == ["no_work"]
    assert len(await titles(connection)) == 1
