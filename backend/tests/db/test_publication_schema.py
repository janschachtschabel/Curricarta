"""What the database itself holds of a publication (migration publication; plan M4v A1): of a frozen document
alone, never of an import from MEM-Schule, and to the accounts alone - whatever a route or an operator
writes."""

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import errors

from app.db.migrate import migrate
from tests.db.l1 import add_conversion, add_document, frozen_document, publish, seed_vocabulary

pytestmark = pytest.mark.pg

MEM_PLAN = "https://example.org/mem/plan-1"


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_vocabulary(opened)
        yield opened


@pytest.fixture
def made(connection: psycopg.Connection) -> dict[str, uuid.UUID]:
    return add_conversion(connection)


def published(connection: psycopg.Connection) -> list[uuid.UUID]:
    return [row[0] for row in connection.execute("SELECT document_id FROM publication").fetchall()]


def test_a_draft_is_not_published(connection: psycopg.Connection, made: dict[str, uuid.UUID]) -> None:
    draft, frozen = add_document(connection, made), frozen_document(connection, made)

    with pytest.raises(errors.CheckViolation) as added:
        publish(connection, draft)
    publish(connection, frozen)
    with pytest.raises(errors.CheckViolation) as moved:
        connection.execute("UPDATE publication SET document_id = %s", (draft,))

    assert [each.value.diag.constraint_name for each in (added, moved)] == ["not_frozen"] * 2
    assert published(connection) == [frozen]


def test_an_import_from_mem_is_not_published(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    imported = frozen_document(connection, made, mem_iri=MEM_PLAN)
    # its next revision holds the plan's wording as well, and a draft is told what lasts: it never may
    iri = connection.execute("SELECT iri FROM document WHERE id = %s", (imported,)).fetchone()
    assert iri is not None
    copy = add_document(connection, made, mem_iri=MEM_PLAN, iri=iri[0], revision=2, copy_of=imported)

    refused = []
    for document in (imported, copy):
        with pytest.raises(errors.CheckViolation) as raised:
            publish(connection, document)
        refused.append(raised.value.diag.constraint_name)

    assert refused == ["mem_import"] * 2
    assert published(connection) == []


def test_public_is_no_audience_yet(connection: psycopg.Connection, made: dict[str, uuid.UUID]) -> None:
    document = frozen_document(connection, made)

    with pytest.raises(errors.CheckViolation) as raised:
        connection.execute(
            "INSERT INTO publication (document_id, audience) VALUES (%s, 'public')", (document,)
        )

    assert raised.value.diag.constraint_name == "publication_audience_check"


def test_a_publication_outlives_the_account_that_made_it(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    document, editor = frozen_document(connection, made), add_conversion(connection, b"\x02" * 32)["owner"]
    connection.execute("DELETE FROM source WHERE owner_id = %s", (editor,))
    connection.execute("DELETE FROM conversion WHERE account_id = %s", (editor,))
    publish(connection, document, editor)

    connection.execute("DELETE FROM account WHERE id = %s", (editor,))

    assert connection.execute("SELECT document_id, published_by FROM publication").fetchall() == [
        (document, None)
    ]
