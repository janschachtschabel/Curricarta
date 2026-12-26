"""What is on the map (plan M4 A3; view mapped_document): of each published edition its highest published
revision, for every account alike, with whether a published edition supersedes it."""

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from app.db.migrate import migrate
from tests.db.l1 import add_conversion, add_document, add_entity, publish, seed_vocabulary

pytestmark = pytest.mark.pg

A, B = "https://example.org/doc/a", "https://example.org/doc/b"


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_vocabulary(opened)
        yield opened


@pytest.fixture
def made(connection: psycopg.Connection) -> dict[str, uuid.UUID]:
    return add_conversion(connection)


def a_work(connection: psycopg.Connection, region: str | None = "DE-NW") -> uuid.UUID:
    work = add_entity(connection, "work")
    connection.execute("INSERT INTO work (id, title, region) VALUES (%s, 'Physik', %s)", (work, region))
    return work


def frozen(
    connection: psycopg.Connection, made: dict[str, uuid.UUID], iri: str, revision: int = 1, *,
    published: bool = True, **columns: Any,
) -> uuid.UUID:  # fmt: skip
    """A frozen revision under ``iri``, of a work of North Rhine-Westphalia where ``columns`` name none."""
    values = {"title": f"{iri[-1]}{revision}", "iri": iri, "revision": revision} | columns
    values.setdefault("work_id", None)
    values["work_id"] = values["work_id"] or a_work(connection)
    document = add_document(connection, made, **values)
    connection.execute("UPDATE document SET frozen_at = now() WHERE id = %s", (document,))
    if published:
        publish(connection, document)
    return document


def withdraw(connection: psycopg.Connection, document: uuid.UUID) -> None:
    connection.execute("DELETE FROM publication WHERE document_id = %s", (document,))


def mapped(connection: psycopg.Connection) -> dict[str, bool]:
    """The title of each document on the map, and whether it is superseded."""
    found = connection.execute("SELECT title, superseded FROM mapped_document").fetchall()
    assert len(found) == len(dict(found))
    return dict(found)


def test_what_is_not_published_is_not_on_the_map(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    add_document(connection, made, title="draft")
    frozen(connection, made, A, published=False)

    assert mapped(connection) == {}


def test_a_later_revision_counts_alone(connection: psycopg.Connection, made: dict[str, uuid.UUID]) -> None:
    first = frozen(connection, made, A)
    second = frozen(connection, made, A, 2, copy_of=first, published=False)
    assert mapped(connection) == {"a1": False}, "one that is not published changes nothing"

    publish(connection, second)
    # ten goes after two: revisions are numbers
    frozen(connection, made, A, 10, copy_of=second)

    assert mapped(connection) == {"a10": False}


def test_a_withdrawn_revision_gives_way_to_the_one_before(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    first = frozen(connection, made, A)
    second = frozen(connection, made, A, 2, copy_of=first)

    withdraw(connection, second)
    assert mapped(connection) == {"a1": False}

    withdraw(connection, first)
    assert mapped(connection) == {}


def test_an_old_edition_s_new_revision_stays_superseded(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    old = frozen(connection, made, A)
    frozen(connection, made, B, supersedes_id=old)
    assert mapped(connection) == {"a1": True, "b1": False}

    frozen(connection, made, A, 2, copy_of=old)

    assert mapped(connection) == {"a2": True, "b1": False}


def test_an_edition_is_superseded_by_what_is_published_alone(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    old = frozen(connection, made, A)
    new = frozen(connection, made, B, supersedes_id=old, published=False)
    assert mapped(connection) == {"a1": False}

    publish(connection, new)
    assert mapped(connection) == {"a1": True, "b1": False}

    # its next revision takes that back: the revision that counts says so
    frozen(connection, made, B, 2, copy_of=new)
    assert mapped(connection) == {"a1": False, "b2": False}


def test_a_new_edition_taken_back_leaves_the_old_one_counting(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    old = frozen(connection, made, A)
    new = frozen(connection, made, B, supersedes_id=old)

    withdraw(connection, new)

    assert mapped(connection) == {"a1": False}


def test_a_document_without_a_country_has_its_work_s(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    work = a_work(connection, "DE-BY")
    frozen(connection, made, A, work_id=work)
    frozen(connection, made, B, work_id=work, regions=["DE-BE", "DE-BB"])

    found = connection.execute("SELECT title, regions FROM mapped_document").fetchall()

    assert dict(found) == {"a1": ["DE-BY"], "b1": ["DE-BE", "DE-BB"]}
