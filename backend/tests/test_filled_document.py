"""That the document tests/test_page_and_export.py compares leaves nothing out (plan M4v A3): every column its
exports read holds something in some row, and every kind of row is there in every state of review."""

import psycopg
import pytest

from app.db.source_queries import SERVICE
from app.exports.concepts_rows import read_concepts
from app.exports.kern_rows import read_document
from tests.api.reading import whole
from tests.api.test_documents import url
from tests.api.whole_document import Whole
from tests.columns_held import Columns
from tests.filled_document import filled

pytestmark = pytest.mark.pg
__all__ = ["filled", "url", "whole"]  # the fixtures, shared
# columns read that hold nothing in the document asked, and why none can
EMPTY_COLUMNS = {
    "KernRows.for_others": "the rows read here are the service's",
    "ConceptExportRows.for_others": "the same",
    "ContextDraft.levels": "read into the context beside it (app/domain/l2.py, Context)",
    "ContextDraft.time_spans": "the same",
    "WorkloadDraft.periods": "the same, a workload's",
}


@pytest.mark.anyio
async def test_no_column_read_is_empty_in_the_document_compared(url: str, filled: Whole) -> None:
    """Else one read for others by oversight would hold nothing here, and the files would not show it: a new
    column has to be filled in tests/filled_document.py, and is then held against the pages."""
    columns = Columns()
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
        rows = await read_document(connection, filled.document, SERVICE)
        concepts = await read_concepts(connection, filled.document, SERVICE)
    columns.of_rows("document", [rows.document])
    columns.of_rows("work", [rows.work or {}])
    columns.of_rows("file", [rows.file or {}])
    for kind in ("specifications", "variants", "nodes", "statements", "anchors"):
        columns.of_rows(kind, getattr(rows, kind))
    columns.of(rows)
    columns.of(concepts)

    empty = columns.empty() - EMPTY_COLUMNS.keys()
    assert not empty, f"fill them in tests/filled_document.py: {sorted(empty)}"
    assert sorted(EMPTY_COLUMNS.keys() - columns.empty()) == []


def test_every_kind_of_row_is_there_proposed_confirmed_and_rejected(url: str, filled: Whole) -> None:
    with psycopg.connect(url) as connection:
        tables = connection.execute(
            "SELECT c.table_name, EXISTS (SELECT FROM information_schema.columns o WHERE o.table_name ="
            " c.table_name AND o.column_name = 'document_id') FROM information_schema.columns c"
            " WHERE c.table_schema = 'public' AND c.column_name = 'review_status_iri'"
        ).fetchall()
        lacking = {}
        for table, of_a_document in tables:
            where = "document_id = %(document)s" if of_a_document else "true"
            found = connection.execute(
                f"SELECT DISTINCT review_status_iri FROM {table} WHERE {where}",  # noqa: S608 - the schema's
                {"document": filled.document},
            ).fetchall()
            said = {status.rpartition("_")[2] for (status,) in found}
            if absent := {"proposed", "confirmed", "rejected"} - said:
                lacking[table] = absent

    assert len(tables) > 10 and lacking == {}
