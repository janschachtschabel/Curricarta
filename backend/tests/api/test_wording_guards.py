"""That a new text of a document cannot be told to others by oversight (plan M4v A2): each is classed in
tests/wording_fields.py, and each route says whom it reads rows for."""

import ast
import importlib
import inspect
from pathlib import Path

import psycopg
import pytest

from app.api.app import create_app
from app.db.source_queries import SERVICE
from tests.answer_models import text_fields
from tests.api.test_documents import url
from tests.support import make_settings
from tests.wording_fields import STRUCTURE, WORDING, WORKING_STATE

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared


TEXT_COLUMNS = """
SELECT c.table_name || '.' || c.column_name FROM information_schema.columns c
WHERE c.table_schema = 'public' AND (c.data_type IN ('text', 'jsonb') OR c.udt_name = '_text') AND (
    c.table_name IN ('document', 'document_block', 'conversion', 'variant') OR EXISTS (
        SELECT FROM information_schema.columns o
        WHERE o.table_schema = 'public' AND o.table_name = c.table_name AND o.column_name = 'document_id'
    )
)
"""


def test_every_text_told_to_others_is_classed() -> None:
    fields = text_fields(create_app(make_settings()))
    classed = {
        name for name in WORDING | STRUCTURE | WORKING_STATE if name[0].isupper() or name.count(".") > 1
    }

    assert sorted(fields - classed) == [], "say what they are in tests/wording_fields.py"
    assert sorted(classed - fields) == []


def test_every_text_column_of_a_document_is_classed(url: str) -> None:
    with psycopg.connect(url) as connection:
        columns = {name for (name,) in connection.execute(TEXT_COLUMNS)}
    classed = {
        name for name in WORDING | STRUCTURE | WORKING_STATE if name[0].islower() and name.count(".") == 1
    }

    assert sorted(columns - classed) == [], "say what they are in tests/wording_fields.py"
    assert sorted(classed - columns) == []


def test_every_route_says_whom_it_reads_rows_for() -> None:
    """A reader of rows asked for nobody reads as the service does: everything."""
    asked_for = {
        name: list(inspect.signature(each).parameters).index("reader")
        for path in Path("app/db").glob("*.py")
        for name, each in vars(importlib.import_module(f"app.db.{path.stem}")).items()
        if inspect.isfunction(each) and "reader" in inspect.signature(each).parameters
        and inspect.signature(each).parameters["reader"].default is SERVICE
    }  # fmt: skip
    silent = [
        f"{path.name}:{call.lineno}"
        for path in Path("app/api").glob("*.py")
        for call in ast.walk(ast.parse(path.read_text("utf-8")))
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in asked_for
        and len(call.args) <= asked_for[call.func.id] and "reader" not in [each.arg for each in call.keywords]
    ]  # fmt: skip

    assert {"rules_of", "placements_of", "interpretation_of"} <= asked_for.keys()
    assert silent == []


def test_a_text_is_classed_once() -> None:
    assert not (WORDING & STRUCTURE or WORDING & WORKING_STATE or STRUCTURE & WORKING_STATE)
