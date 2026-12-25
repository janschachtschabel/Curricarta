"""What the queries of the batches look at (plan M4v B4): how much is open of a source is counted once, though
several figures take their share of it; and a page of batches sums up its own alone."""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from app.db.batch_budget import PROPOSED
from app.db.batch_reading import _PAGE
from app.db.batch_release import _FACTS
from app.db.batch_steps import _AHEAD
from tests.api.batch_client import Editor, an_editor

pytestmark = pytest.mark.pg


def nodes(url: str, query: str, values: dict[str, Any], *, run: bool = False) -> Iterator[dict[str, Any]]:
    """The steps of the query's plan."""
    with psycopg.connect(url) as connection:
        explain = f"EXPLAIN (FORMAT JSON{', ANALYZE' if run else ''}) {query}"
        [(plan,)] = connection.execute(explain.encode(), values).fetchall()
    left = [plan[0]["Plan"]]
    while left:
        node = left.pop()
        left.extend(node.get("Plans", []))
        yield node


@pytest.fixture
def editor(database_url: str) -> Editor:
    return an_editor(database_url)


@pytest.mark.parametrize(
    ("query", "times"),
    [(PROPOSED, 1), (_AHEAD, 1), (_FACTS, 2)],  # the last holds the first beside its own sums
    ids=["proposed", "ahead", "facts"],
)
def test_what_is_open_of_a_source_is_counted_once(
    database_url: str, editor: Editor, query: str, times: int
) -> None:
    batch = editor[0].prepared(100, state="ready")
    values = {"batch": batch, "current": "x", "ended": ["done"], "roles": ["redaktion"]}

    units = [
        node for node in nodes(database_url, query, values) if node.get("Relation Name") == "extraction_unit"
    ]

    assert len(units) == times


def test_a_page_of_batches_sums_up_its_own_alone(database_url: str, editor: Editor) -> None:
    world, _ = editor
    for _ in range(6):
        world.batch(world.entry())
    values = {"me": world.who, "every": False, "limit": 2, "offset": 3}

    looked = [
        node["Actual Loops"]
        for node in nodes(database_url, _PAGE, values, run=True)
        if node.get("Relation Name") == "batch_item"
    ]

    assert looked == [2]
