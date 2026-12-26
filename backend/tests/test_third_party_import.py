"""An import from MEM-Schule is to a third party as if it were not there (plan M4v A6): each reading route
(tests/third_party.py) answers the same while it is in the database and once it is taken out."""

from pathlib import Path
from uuid import UUID

import psycopg
import pytest

from app.api.internal import INTERNAL_PATHS
from app.core.storage import FileSystemStorage
from tests.api.test_documents import an_account, url
from tests.db.concept_rows import add_concept
from tests.db.l1 import add_entity
from tests.filled_document import FROZEN
from tests.reading_routes import DOCUMENT, everything
from tests.third_party import (
    ANSWERS,
    DRAFTS,
    LIST,
    REGISTER,
    SETTLING_ONE,
    ask,
    expected,
    statuses,
    walk,
    wide_open,
)

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared
CONCEPT = "/api/v1/concepts/{concept_id}"


def test_an_import_from_mem_leaves_no_trace_for_others(url: str, tmp_path: Path) -> None:
    """It cannot be published: every answer of the API, its headers too, is the same as once it is gone. What
    an editor confirmed of what was read in it is no trace of it and is told as before: a confirmed concept,
    with its alignments. The import is of a private entry; the metadata of one of no account every account
    reads, whatever is made of it. Left out are the internal routes, which count this very walk."""
    values = everything(url, FileSystemStorage(tmp_path))
    with psycopg.connect(url, autocommit=True) as connection:
        document, work = values["document_id"], add_entity(connection, "work")
        connection.execute(
            "INSERT INTO work (id, title, region, short_title, owner_id)"
            " VALUES (%s, 'Strom im Werk', 'DE', 'strom', %s)", (work, values["account_id"]),
        )  # fmt: skip
        connection.execute("ALTER TABLE document DISABLE TRIGGER USER")  # frozen
        connection.execute(
            "UPDATE document SET work_id = %s, regions = '{DE-NW}' WHERE id = %s", (work, document)
        )
        connection.execute("ALTER TABLE document ENABLE TRIGGER USER")
        connection.execute(
            "UPDATE source SET title = 'Lehrplan Deutsch', country = 'DE-NW' WHERE id = %s",
            (values["source_id"],),
        )
        proposed = add_concept(connection, UUID(document), "Stromkreis")
    values |= {
        "work_id": str(work), "region": "DE-NW", "country": "DE-NW", "status": "acquired",
        "provenance": "upload", "system": "wikidata", "sector": "vocational", "title": "Deutsch",
    }  # fmt: skip
    editors, stranger = (an_account(url, *who)[1] for who in (("Redaktion", ("redaktion",)), ("Fremd",)))

    with wide_open(url, tmp_path) as client:
        # it is there, and those who may find it do, by every one of the filters
        for asked, row in (("/api/v1/documents/page", document), (LIST, document), (DRAFTS, document),
                           ("/api/v1/works", str(work)), ("/api/v1/works?q=Werk", str(work)),
                           ("/api/v1/sources", values["source_id"]), (REGISTER, values["source_id"]),
                           ("/api/v1/concepts?q&document_id", str(proposed))):  # fmt: skip
            assert row in ask(client, asked, values, editors).said, asked
        before = [walk(client, values, header) for header in (stranger, {})]
        hidden = values | {"concept_id": str(proposed)}
        assert ask(client, CONCEPT, hidden, stranger).status == "404 no_concept"
        gone(url, values)
        after = [walk(client, values, header) for header in (stranger, {})]

    of_the_import = {asked for asked in ANSWERS if "document_id" in asked or "{source_id}" in asked}
    for who, (given, later) in enumerate(zip(before, after, strict=True)):
        answers = expected(who, cleared=False)
        if who == 0:
            # the editors' routes refuse by the role, before the document is looked for
            by_role = {f"{DOCUMENT}/occupations/open", SETTLING_ONE}
            answers |= {asked: "404 no_document" if "document_id" in asked else "404 not_found"
                        for asked in of_the_import - by_role}  # fmt: skip
        assert statuses(given) == statuses(later) == answers
        for asked, answer in given.items():
            if asked not in INTERNAL_PATHS:
                assert (answer.heads, answer.body) == (later[asked].heads, later[asked].body), asked
    assert after[0][CONCEPT].body["alignments"] != []


def gone(url: str, values: dict[str, str]) -> None:
    """The import and all that came with it taken out of the database."""
    with psycopg.connect(url, autocommit=True) as connection:
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        connection.execute("DELETE FROM concept WHERE home_document_id = %s", (values["document_id"],))
        for table, row in (("document", "document_id"), ("source", "source_id"), ("work", "work_id"),
                           ("job", "job_id")):  # fmt: skip
            deleted = connection.execute(f"DELETE FROM {table} WHERE id = %s", (values[row],))  # noqa: S608
            assert deleted.rowcount == 1, table
