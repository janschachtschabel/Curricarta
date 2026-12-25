"""A large tree goes to the database in one pipeline, not a round trip for each row (app/db/nodes.py; plan
M4v C1): its rows and the error of a bad one are those of the writer without the pipeline, which each test
writes beside it, with the same ids."""

import itertools
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.nodes import append_statements, write_subtree
from app.domain.l1 import NodeDraft, StatementDraft
from tests.db.test_nodes import CV, SCHOOL, anchor, connection, document, node, statement, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_nodes

TABLES = ("entity", "node", "statement", "statement_addressee", "anchor", "anchor_block")
Write = Callable[[psycopg.AsyncConnection], Awaitable[Any]]


@pytest.fixture
def same_ids(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """Called, the ids of the rows written from then on begin anew."""

    def begin() -> None:
        numbers = itertools.count(1)
        monkeypatch.setattr("app.db.anchors.new_id", lambda: uuid.UUID(int=next(numbers)))

    return begin


@asynccontextmanager
async def without_pipeline(connection: psycopg.AsyncConnection) -> AsyncIterator[list[None]]:
    """The writer as it was: a round trip for each row. Yields one entry for each pipeline it asked for."""
    asked: list[None] = []

    @asynccontextmanager
    async def none() -> AsyncIterator[None]:
        asked.append(None)
        yield

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(connection, "pipeline", none)
        yield asked


def large(bad: StatementDraft | None = None) -> NodeDraft:
    """Two levels of 12 parts with 20 statements each, ``bad`` in the midst of them."""
    parts = []
    for part in range(12):
        statements = [
            statement(
                f"Die Lernenden prüfen den Versuch {part}.{place}.",
                subkind=SCHOOL + "Kompetenzerwartung" if place % 2 else None,
                addressees=(CV + "addr_learner", CV + "addr_educator")[: 1 + place % 2],
                anchors=(anchor("p1-b1"), anchor("p1-b1", "p2-b1"))[: 1 + place % 2],
                details={"place": place},
            )
            for place in range(20)
        ]
        if bad is not None and part == 6:
            statements.insert(10, bad)
        parts.append(
            node("fn_unit", code=str(part), anchors=(anchor("p1-b1"),), statements=tuple(statements))
        )
    return node(original_title="Versuche", children=tuple(parts))


async def rows(connection: psycopg.AsyncConnection) -> dict[str, list[Any]]:
    """Every row of the tables a tree is written to, but for when it was written."""
    found = {}
    for table in TABLES:
        cursor = await connection.execute(
            f"SELECT to_jsonb(t) - 'created_at' - 'updated_at' FROM {table} t ORDER BY t::text"  # noqa: S608
        )
        found[table] = sorted((row for (row,) in await cursor.fetchall()), key=repr)
    return found


async def test_a_large_tree_is_written_as_before(
    connection: psycopg.AsyncConnection, document: Any, same_ids: Callable[[], None]
) -> None:
    same_ids()
    async with without_pipeline(connection) as asked, connection.transaction(force_rollback=True):
        before_id = await write_subtree(connection, document.id, large())
        before = await rows(connection)
    assert len(asked) == 1  # one for the whole tree

    same_ids()
    assert await write_subtree(connection, document.id, large()) == before_id

    assert await rows(connection) == before
    assert (len(before["node"]), len(before["statement"])) == (13, 240)


async def test_statements_added_are_written_as_before(
    connection: psycopg.AsyncConnection, document: Any, same_ids: Callable[[], None]
) -> None:
    top = await write_subtree(connection, document.id, node())
    added = large().children[0].statements
    same_ids()
    async with without_pipeline(connection) as asked, connection.transaction(force_rollback=True):
        ids = await append_statements(connection, document.id, top, added, first_position=5)
        before = await rows(connection)
    assert len(asked) == 1

    same_ids()
    assert await append_statements(connection, document.id, top, added, first_position=5) == ids

    assert await rows(connection) == before


BAD = {
    # two foreign keys, a trigger that raises, and a value the client itself refuses to send; what each names
    "no such block": (statement("Falsch.", anchors=(anchor("p9-b9"),)), errors.ForeignKeyViolation, "p9-b9"),
    "a marker of no scheme": (
        statement("Falsch.", layout_markers=(CV + "mark_nowhere",)),
        errors.CheckViolation,
        "no layout marker",
    ),
    "a kind of no scheme": (
        statement("Falsch.", kind=CV + "kind_nowhere"),
        errors.ForeignKeyViolation,
        "kind_nowhere",
    ),
    "a zero byte": (statement("Falsch.\x00"), psycopg.DataError, "NUL"),
}


def seen(error: psycopg.Error) -> tuple[Any, ...]:
    """What a caller can tell an error by."""
    said = error.diag
    return (type(error), str(error), error.sqlstate, said.message_primary, said.constraint_name, said.context)


@pytest.mark.parametrize("case", BAD)
async def test_the_error_of_a_bad_row_is_the_same(
    connection: psycopg.AsyncConnection, document: Any, same_ids: Callable[[], None], case: str
) -> None:
    bad, kind, named = BAD[case]
    top = await write_subtree(connection, document.id, node())
    writes: tuple[Write, ...] = (
        lambda connection: write_subtree(connection, document.id, large(bad)),
        lambda connection: append_statements(
            connection, document.id, top, large(bad).children[6].statements, first_position=1
        ),
    )
    for write in writes:
        same_ids()
        async with without_pipeline(connection):
            with pytest.raises(kind, match=named) as before:
                await write(connection)
        same_ids()
        with pytest.raises(kind, match=named) as now:
            await write(connection)

        assert seen(now.value) == seen(before.value)


async def test_a_large_tree_that_fails_leaves_nothing(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    nothing = await rows(connection)
    bad, kind, named = BAD["a marker of no scheme"]
    async with connection.transaction():  # the caller's own, which goes on
        kept = await write_subtree(connection, document.id, node(original_title="Bleibt"))
        with pytest.raises(kind, match=named):
            await write_subtree(connection, document.id, large(bad))
        after = await write_subtree(connection, document.id, node(original_title="Danach"))

    left = await rows(connection)
    assert {row["id"] for row in left["node"]} == {str(kept), str(after)}
    assert len(left["entity"]) == len(nothing["entity"]) + 2
    assert [left[table] for table in TABLES[2:]] == [[], [], [], []]
