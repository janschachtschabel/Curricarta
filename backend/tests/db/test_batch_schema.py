"""What the database itself holds of a batch of sources (migration batch; plan M4v B2): its states, the cap
a release sets, and what stays of an item when its entry, conversion or document goes."""

import uuid
from collections.abc import Iterator
from typing import Any, get_args

import psycopg
import pytest
from psycopg import errors

from app.core.ids import new_id
from app.db.migrate import migrate
from app.domain.batches import BatchState, ItemState
from tests.db.l1 import add_conversion, add_document, listed_values, seed_vocabulary

pytestmark = pytest.mark.pg


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_vocabulary(opened)
        yield opened


@pytest.fixture
def made(connection: psycopg.Connection) -> dict[str, uuid.UUID]:
    return add_conversion(connection)


def add_batch(connection: psycopg.Connection, account: uuid.UUID, **columns: Any) -> uuid.UUID:
    batch = new_id()
    values = {"id": batch, "account_id": account, "title": "Physik"}
    values |= {"request_key": new_id(), "request_digest": bytes(32)} | columns
    connection.execute(
        f"INSERT INTO batch ({', '.join(values)}) VALUES ({', '.join(['%s'] * len(values))})",  # noqa: S608
        list(values.values()),
    )
    return batch


def add_item(connection: psycopg.Connection, batch: uuid.UUID, position: int = 1, **columns: Any) -> None:
    values = {"batch_id": batch, "position": position, "sector": "school"} | columns
    connection.execute(
        f"INSERT INTO batch_item ({', '.join(values)})"  # noqa: S608
        f" VALUES ({', '.join(['%s'] * len(values))})",
        list(values.values()),
    )


def test_the_states_are_those_of_the_code(connection: psycopg.Connection) -> None:
    assert listed_values(connection, "batch", "state") == set(get_args(BatchState))
    assert listed_values(connection, "batch_item", "state") == set(get_args(ItemState))


@pytest.mark.parametrize(
    "columns",
    [
        {"state": "running"},
        {"state": "held", "held_code": "no_budget"},
        {"state": "held", "cap_tokens": 5},
        {"state": "ready", "held_code": "cap_reached"},
        {"cap_tokens": 0},
        {"title": ""},
        {"request_digest": bytes(31)},
        {"title": "x" * 201},
    ],
    ids=[
        "no cap",
        "held, no cap",
        "held, no code",
        "code, not held",
        "cap of none",
        "no title",
        "no digest",
        "long title",
    ],
)
def test_a_batch_that_contradicts_itself_is_refused(
    connection: psycopg.Connection, made: dict[str, uuid.UUID], columns: dict[str, Any]
) -> None:
    with pytest.raises(errors.CheckViolation):
        add_batch(connection, made["owner"], **columns)


def test_an_account_makes_one_batch_by_a_key(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    key, other = new_id(), new_id()
    connection.execute("INSERT INTO account (id, name) VALUES (%s, 'Andere')", (other,))
    add_batch(connection, made["owner"], request_key=key)
    add_batch(connection, other, request_key=key)

    with pytest.raises(errors.UniqueViolation):
        add_batch(connection, made["owner"], request_key=key)


def test_a_source_stands_once_in_a_batch(connection: psycopg.Connection, made: dict[str, uuid.UUID]) -> None:
    first, second = add_batch(connection, made["owner"]), add_batch(connection, made["owner"])
    add_item(connection, first, source_id=made["source"])
    add_item(connection, second, source_id=made["source"])

    with pytest.raises(errors.UniqueViolation):
        add_item(connection, first, 2, source_id=made["source"])


def test_an_item_outlives_its_document_its_conversion_and_its_entry(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    document, batch = add_document(connection, made), add_batch(connection, made["owner"])
    add_item(
        connection,
        batch,
        source_id=made["source"],
        conversion_id=made["conversion"],
        document_id=document,
    )
    seen = "SELECT source_id IS NULL, conversion_id IS NULL, document_id IS NULL FROM batch_item"

    left = []
    for table, gone in [
        ("document", document),
        ("conversion", made["conversion"]),
        ("source", made["source"]),
    ]:
        connection.execute(f"DELETE FROM {table} WHERE id = %s", (gone,))  # noqa: S608
        left.append(connection.execute(seen).fetchone())

    assert left == [(False, False, True), (False, True, True), (True, True, True)]


def test_the_jobs_a_batch_paid_for_go_with_it_alone(
    connection: psycopg.Connection, made: dict[str, uuid.UUID]
) -> None:
    batch = add_batch(connection, made["owner"])
    add_item(connection, batch)
    # of a job that is there no more: retention took it
    connection.execute("INSERT INTO batch_job VALUES (%s, %s, 1)", (uuid.uuid4(), batch))
    with pytest.raises(errors.ForeignKeyViolation):
        connection.execute("INSERT INTO batch_job VALUES (%s, %s, 2)", (uuid.uuid4(), batch))

    connection.execute("DELETE FROM batch WHERE id = %s", (batch,))

    assert connection.execute("SELECT count(*) FROM batch_job").fetchone() == (0,)
