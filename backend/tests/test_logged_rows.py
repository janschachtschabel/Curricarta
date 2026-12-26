"""No log line quotes a row the database refused, whether a job or a request wrote it: the line keeps the
error's class, its constraint and the frames, by which an operator finds the fault."""

import io
import json
import re
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.api.app import create_app
from app.core.error_text import said
from app.core.logging import configure_logging
from app.db.migrate import migrate
from app.jobs.queue import Job, enqueue
from app.jobs.worker import Worker
from tests.support import make_settings, selector_client

pytestmark = [pytest.mark.pg, pytest.mark.usefixtures("restore_logging")]

MARKER = "Die Lernenden erproben das Geheimwort"
FORMATS = pytest.mark.parametrize("format_", ["json", "text"])


async def refused_row(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as connection:
        await connection.execute(
            "INSERT INTO source_file (id, sha256, size_bytes, storage_key)"
            " VALUES (gen_random_uuid(), %s, -1, %s)",
            (b"\x01" * 32, MARKER),
        )


async def refused_and_wrapped(pool: AsyncConnectionPool) -> None:
    """The row's error as the cause of the app's own."""
    try:
        await refused_row(pool)
    except psycopg.Error as error:
        raise RuntimeError("the step broke") from error


def log_of(format_: str) -> io.StringIO:
    stream = io.StringIO()
    configure_logging("INFO", format_, stream=stream)
    return stream


def without_the_row(stream: io.StringIO, format_: str) -> None:
    said = stream.getvalue()
    assert "Geheimwort" not in said and "Failing row" not in said
    if format_ == "json":
        [line] = [each for each in map(json.loads, said.splitlines()) if each["level"] == "ERROR"]
        said = line["exc"]
    assert "Traceback (most recent call last)" in said and "in refused_row" in said
    assert re.search(
        r"^psycopg\.errors\.CheckViolation: 23514,"
        r" constraint source_file_size_bytes_check, table source_file$",
        said,
        re.MULTILINE,
    )


def test_a_trigger_s_refusal_is_found_by_its_function(database_url: str) -> None:
    # it names no constraint; its context holds the function's name, for a value also the value
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(
            "CREATE FUNCTION no_such_word(said text) RETURNS void LANGUAGE plpgsql AS $$ BEGIN"
            " RAISE EXCEPTION 'not %', said USING ERRCODE = 'check_violation'; END $$"
        )
        with pytest.raises(psycopg.Error) as refused:
            connection.execute("SELECT no_such_word(%s)", (MARKER,))
        with pytest.raises(psycopg.Error) as unread:
            connection.execute("SELECT %s::integer", (MARKER,))

    assert said(refused.value) == "CheckViolation: 23514, function no_such_word"
    assert said(unread.value) == "InvalidTextRepresentation: 22P02"


@FORMATS
@pytest.mark.anyio
@pytest.mark.parametrize("write", [refused_row, refused_and_wrapped])
async def test_a_job_s_failure_names_the_constraint_and_not_the_row(
    database_url: str, format_: str, write: Any
) -> None:
    migrate(database_url)
    stream = log_of(format_)
    async with AsyncConnectionPool(database_url, min_size=1, max_size=4, open=False) as pool:

        async def handler(job: Job) -> None:
            await write(pool)

        async with pool.connection() as connection:
            await enqueue(connection, "test.work", "account-a", {})
        await Worker(pool, {"test.work": handler}, owner="w1").run_once()

    without_the_row(stream, format_)
    assert ("RuntimeError: the step broke" in stream.getvalue()) == (write is refused_and_wrapped)


@FORMATS
def test_a_request_s_failure_names_the_constraint_and_not_the_row(database_url: str, format_: str) -> None:
    migrate(database_url)
    app = create_app(make_settings(database_url=database_url))

    async def boom() -> None:
        await refused_row(app.state.pool)

    app.add_api_route("/api/v1/boom", boom, tags=["system"])
    with selector_client(app, base_url="http://testserver:8000") as client:
        stream = log_of(format_)

        assert client.get("/api/v1/boom").status_code == 500

    without_the_row(stream, format_)
    assert (
        "unhandled error in GET /api/v1/boom: CheckViolation: 23514, constraint source_file_size_bytes_check"
        in stream.getvalue()
    )
