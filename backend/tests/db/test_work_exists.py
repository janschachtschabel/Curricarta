"""Two replicas asked for the same new work at once make it once (plan M4 A2): neither sees the other's before
it commits, so the second waits for the name's lock and looks then."""

import asyncio
from typing import Any

import psycopg
import pytest

from app.db.document_meta import NewWork, SetWork, set_work
from app.db.works import WorkExists
from tests.db.test_document_meta import another
from tests.db.test_editing import document
from tests.db.test_nodes import connection, owner, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing


async def test_of_two_making_the_same_work_at_once_the_second_is_refused(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    second = await another(connection, document)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        waiting: asyncio.Task[SetWork | None] | None = None
        try:
            async with other.transaction():
                made = await set_work(other, owner(document), document.id, NewWork("A", "DE-NW", "physik"))
                # one of another name does not wait
                await asyncio.wait_for(
                    set_work(connection, owner(document), second.id, NewWork("C", "DE-NW", "chemie")), 10
                )
                waiting = asyncio.create_task(
                    set_work(connection, owner(document), second.id, NewWork("B", "DE-NW", "physik"))
                )
                await waiting_for_a_lock(watcher, connection.info.backend_pid)
        finally:
            with pytest.raises(WorkExists) as refused:
                if waiting is not None:
                    await waiting

    assert refused.value.work is not None
    assert made is not None
    assert refused.value.work["id"] == str(made.work_id)
