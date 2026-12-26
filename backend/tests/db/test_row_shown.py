"""Which nodes and statements others are shown, asked over many documents at once (plan M4 A3;
app/db/access.py, ``row_shown``): the same as ``SHOWN`` tells of one."""

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from app.db.access import SHOWN, row_shown
from app.db.migrate import migrate
from app.db.source_queries import Reader
from tests.db.l1 import (
    CV,
    add_conversion,
    add_document,
    add_node,
    add_statement,
    publish,
    seed_vocabulary,
)

pytestmark = pytest.mark.pg

REJECTED = CV + "rev_rejected"
ACROSS = f"""
SELECT n.id FROM node n WHERE {row_shown("n", "id")}
UNION ALL SELECT s.id FROM statement s WHERE {row_shown("s")}
"""  # noqa: S608 - fixed parts


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_vocabulary(opened)
        yield opened


def test_across_documents_the_rows_of_each_are_shown_as_by_itself(connection: psycopg.Connection) -> None:
    made = add_conversion(connection)
    shown: set[uuid.UUID] = set()
    documents = []
    for number, rejects in enumerate((True, False), start=1):
        document = add_document(connection, made, iri=f"https://example.org/doc/{number}")
        documents.append(document)
        status = REJECTED if rejects else CV + "rev_proposed"
        top = add_node(connection, document)
        side = add_node(connection, document, position=2)
        gone = add_node(connection, document, top, review_status_iri=status)
        below = add_node(connection, document, gone)
        under = add_node(connection, document, below)
        rows = [add_statement(connection, document, node) for node in (top, side, gone, below, under)]
        # a statement rejected by itself, in a document with a rejected node and in one without
        add_statement(connection, document, side, position=2, review_status_iri=REJECTED)
        shown |= {top, side, *rows[:2]}
        if not rejects:
            shown |= {gone, below, under, *rows[2:]}

    assert {row for (row,) in connection.execute(ACROSS)} == shown

    by_themselves: set[uuid.UUID] = set()
    stranger = Reader(uuid.uuid4(), sees_all=False)
    for document in documents:
        connection.execute("UPDATE document SET frozen_at = now() WHERE id = %s", (document,))
        publish(connection, document)
        found = connection.execute(
            f"WITH RECURSIVE {SHOWN} SELECT id FROM shown",  # noqa: S608 - fixed parts
            stranger.binds() | {"document": document},
        )
        by_themselves |= {row for (row,) in found}
    assert by_themselves == shown


def test_the_way_up_is_gone_in_a_document_with_a_rejected_node_alone(connection: psycopg.Connection) -> None:
    made = add_conversion(connection)
    plans = []
    for number, status in enumerate((REJECTED, CV + "rev_proposed"), start=1):
        document = add_document(connection, made, iri=f"https://example.org/doc/{number}")
        top = add_node(connection, document)
        add_statement(connection, document, top)
        add_node(connection, document, position=2, review_status_iri=status)
        plans.append(document)
    connection.execute("SET enable_seqscan = off")  # a table of four rows is read whole else

    told = []
    for document in plans:
        lines = connection.execute(
            "EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF) SELECT FROM statement s"
            f" WHERE s.document_id = %s AND {row_shown('s')}",
            (document,),
        ).fetchall()
        plan = [line for (line,) in lines]
        assert any("node_rejected" in line for line in plan), "the index of the rejected nodes alone"
        [start] = [line for line in plan if "on node own_node" in line]
        told.append("never executed" not in start)

    assert told == [True, False]


@pytest.mark.parametrize("alias", ["over", "up", "u", "r", "at", "above", "node"])
def test_no_name_a_query_gives_its_rows_is_one_of_the_rule_s_own(
    connection: psycopg.Connection, alias: str
) -> None:
    document = add_document(connection, add_conversion(connection))
    gone = add_node(connection, document, review_status_iri=REJECTED)
    add_statement(connection, document, gone)
    shown = add_node(connection, document, position=2)
    said = add_statement(connection, document, shown)

    nodes = connection.execute(
        f"SELECT {alias}.id FROM node {alias} WHERE {row_shown(alias, 'id')}"  # noqa: S608 - fixed parts
    )
    statements = connection.execute(
        f"SELECT {alias}.id FROM statement {alias} WHERE {row_shown(alias)}"  # noqa: S608 - fixed parts
    )

    assert (nodes.fetchall(), statements.fetchall()) == ([(shown,)], [(said,)])
