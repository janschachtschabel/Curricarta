"""The numbers a document is counted by on the map (plan M4 A3, app/db/document_measures.py): of what others
are shown of it, told as it is frozen."""

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg import errors
from psycopg.types.json import Jsonb

from app.db.document_measures import MARKER_SIGNS, write_measures
from app.db.freezing import freeze
from app.db.source_queries import Reader
from app.db.tree import read_tree, walk
from app.domain.map_rules import MAP_RULES
from tests.db.l1 import CV, add_node, add_statement, publish
from tests.db.test_editing import document
from tests.db.test_freeze import BASE, REJECTED, ready
from tests.db.test_nodes import connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

OUTCOME, CONTENT = CV + "kind_learningOutcome", CV + "kind_content"


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


def measures(sync: psycopg.Connection, document_id: Any) -> dict[tuple[str, str], int]:
    found = sync.execute(
        "SELECT measure, key, value, rule_version FROM document_measure WHERE document_id = %s",
        (document_id,),
    ).fetchall()
    assert {row[3] for row in found} <= {MAP_RULES}
    return {(measure, key): value for measure, key, value, _ in found}


def marked(*markers: Any) -> Jsonb:
    return Jsonb({"crossCuttingMarkers": list(markers)})


async def test_a_freeze_counts_what_others_are_shown(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)  # two nodes, one under the other, and three statements, one rejected
    assert measures(sync, document.id) == {}

    await freeze(connection, document.id, BASE, accept_violations=False)

    told = measures(sync, document.id)
    assert told == {("nodes", ""): 2, ("depth", ""): 2, ("statements", ""): 2, ("kind", OUTCOME): 2}
    # as many as any other account is told once it is published; its owner is told the rejected one too
    publish(sync, document.id)
    stranger = await read_tree(connection, Reader(uuid.uuid4(), sees_all=False), document.id)
    editor = await read_tree(connection, Reader(document.owner_id, sees_all=False), document.id)
    assert stranger is not None
    assert editor is not None
    shown = [[len(node.statements) for node in walk(tree)] for tree in (stranger, editor)]
    assert shown == [[2, 0], [3, 0]]


async def test_nothing_below_a_rejected_node_is_counted(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = add_node(sync, document.id)
    add_statement(sync, document.id, top, details=marked("L BNE"))
    add_node(sync, document.id, add_node(sync, document.id, top, position=2))  # shown, the third level
    gone = add_node(sync, document.id, top, review_status_iri=REJECTED)
    below = add_node(sync, document.id, add_node(sync, document.id, gone))
    add_statement(sync, document.id, gone, details=marked("L BNE"))
    add_statement(sync, document.id, below, details=marked("MD3"), statement_kind_iri=CONTENT)

    await write_measures(connection, document.id)

    assert measures(sync, document.id) == {
        ("nodes", ""): 3, ("depth", ""): 3, ("statements", ""): 1, ("kind", OUTCOME): 1,
        ("marker", "L BNE"): 1,
    }  # fmt: skip


async def test_a_document_that_holds_nothing_says_nought(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await write_measures(connection, document.id)

    assert measures(sync, document.id) == {("nodes", ""): 0, ("depth", ""): 0, ("statements", ""): 0}


async def test_a_marker_counts_the_statements_that_carry_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = add_node(sync, document.id)
    long = "\U0001f331" * 1500  # its key would be too long for the index, and the freeze would fail of it
    for position, details in enumerate(
        (
            marked("L BNE", "MD3"), marked("L BNE", " L BNE ", ""), marked(long, None),
            Jsonb({"crossCuttingMarkers": "L BNE"}), Jsonb({"levelText": "Klasse 5"}),
        ),
        start=1,
    ):  # fmt: skip
        add_statement(sync, document.id, top, position=position, details=details)

    await write_measures(connection, document.id)

    told = {
        key: value for (measure, key), value in measures(sync, document.id).items() if measure == "marker"
    }
    assert told == {"L BNE": 2, "MD3": 1, long[:MARKER_SIGNS]: 1}


async def test_counted_again_what_is_gone_is_gone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = add_node(sync, document.id)
    made = add_statement(sync, document.id, top, details=marked("L BNE"))
    await write_measures(connection, document.id)

    sync.execute("UPDATE statement SET review_status_iri = %s WHERE id = %s", (REJECTED, made))
    await write_measures(connection, document.id)

    assert measures(sync, document.id) == {("nodes", ""): 1, ("depth", ""): 1, ("statements", ""): 0}


@pytest.mark.parametrize(
    ("columns", "constraint"),
    [
        ("measure = 'erfunden'", "document_measure_measure_check"),
        ("value = -1", "document_measure_value_check"),
        ("rule_version = 0", "document_measure_rule_version_check"),
        ("key = repeat('x', 2001)", "document_measure_key_check"),
    ],
)
async def test_the_table_takes_no_other_numbers(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    columns: str,
    constraint: str,
) -> None:
    await write_measures(connection, document.id)

    with pytest.raises(errors.CheckViolation) as refused:
        sync.execute(f"UPDATE document_measure SET {columns} WHERE measure = 'nodes'")  # noqa: S608

    assert refused.value.diag.constraint_name == constraint
