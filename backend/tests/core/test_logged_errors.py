"""What a log line says of an error (app/core/error_text.py): an error of a library that quotes what it was
given is named by its class and codes, in the message, in every link of a traceback and in its notes; the
words of the app's own and of the system stay."""

import asyncio
import io
import logging
from collections.abc import Callable

import httpx2
import psycopg
import pydantic
import pytest
from fastapi.exceptions import ResponseValidationError
from psycopg import errors
from psycopg_pool import PoolTimeout
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior

from app.core.error_text import one_line, said
from app.core.logging import configure_logging

pytestmark = pytest.mark.usefixtures("restore_logging")

SECRET = "Geheimwort"  # noqa: S105 - a wording to look for
log = logging.getLogger("curricarta.test")


class Answer(pydantic.BaseModel):
    count: int


def invalid() -> pydantic.ValidationError:
    try:
        Answer.model_validate({"count": SECRET})
    except pydantic.ValidationError as error:
        return error
    raise AssertionError


def refused_url() -> httpx2.HTTPStatusError:
    asked = httpx2.Request("GET", f"https://a.example/x?q={SECRET}")
    try:
        httpx2.Response(503, request=asked).raise_for_status()
    except httpx2.HTTPStatusError as error:
        return error
    raise AssertionError


def row() -> psycopg.Error:
    return errors.CheckViolation(f"Failing row contains ({SECRET})\nin two lines")


QUOTING: dict[str, tuple[Callable[[], Exception], str]] = {
    "a row": (row, "CheckViolation: 23514"),
    "a value the driver refuses": (lambda: psycopg.DataError(SECRET), "DataError"),
    "input of a model": (invalid, "ValidationError: Answer, int_parsing"),
    "an answer of the api": (
        lambda: ResponseValidationError([{"type": "missing", "loc": (), "msg": "", "input": SECRET}]),
        "ResponseValidationError",
    ),
    "an answer of a model": (lambda: UnexpectedModelBehavior("no", SECRET), "UnexpectedModelBehavior"),
    "a provider's body": (lambda: ModelHTTPError(400, "m", {"echo": SECRET}), "ModelHTTPError: 400"),
    "a url's query": (refused_url, "HTTPStatusError: 503"),
}


@pytest.fixture(params=["json", "text"])
def stream(request: pytest.FixtureRequest) -> io.StringIO:
    made = io.StringIO()
    configure_logging("INFO", request.param, stream=made)
    return made


@pytest.mark.parametrize("case", QUOTING)
def test_an_error_that_quotes_is_named_by_its_class_and_codes(stream: io.StringIO, case: str) -> None:
    make, named = QUOTING[case]
    error = make()
    assert SECRET in str(error)

    assert said(error) == one_line(error) == named
    log.error("failed: %s", error)
    log.error("failed", exc_info=error)
    log.error("failed: %(error)s", {"error": error})
    log.error(f"failed: {error!r} and {error}", exc_info=error)  # as asyncio writes it

    assert SECRET not in stream.getvalue()
    assert stream.getvalue().count(named) >= 6


def test_every_link_of_a_traceback_is_read(stream: io.StringIO) -> None:
    def fail() -> None:
        try:
            try:
                raise row()  # the context of the next
            except psycopg.Error:
                raise invalid()  # noqa: B904 - the context is what is looked at
        except pydantic.ValidationError as error:
            raise ExceptionGroup("two at once", [ValueError("plain"), row()]) from error

    try:
        fail()
    except ExceptionGroup as group:
        group.add_note(f"a note with {SECRET}")
        log.exception("failed")

    text = stream.getvalue()
    assert SECRET not in text
    assert text.count("CheckViolation: 23514") == 2
    for kept in ("two at once (2 sub-exceptions)", "ValueError: plain", "in fail", "direct cause"):
        assert kept in text
    assert "During handling" in text
    assert "1 note left out" in text


def test_a_note_at_an_error_whose_words_stay_is_left_out(stream: io.StringIO) -> None:
    error = ValueError("plain")
    error.add_note(SECRET)

    log.error("failed", exc_info=error)

    assert SECRET not in stream.getvalue()
    assert "ValueError: plain" in stream.getvalue() and "1 note left out" in stream.getvalue()


def test_an_error_nobody_awaited_is_not_quoted(stream: io.StringIO) -> None:
    # asyncio writes the task, its error in it, into the message itself
    async def main() -> None:
        async def fails() -> None:
            raise row()

        task = asyncio.ensure_future(fails())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        del task

    asyncio.run(main())

    assert "never retrieved" in stream.getvalue()
    assert SECRET not in stream.getvalue()


def test_a_traceback_another_handler_wrote_first_is_not_taken_over(stream: io.StringIO) -> None:
    # logging keeps the text of a traceback at the record, for the handlers after the first
    record = log.makeRecord(log.name, logging.ERROR, "", 0, "failed", (), (psycopg.Error, row(), None))
    logging.Formatter().format(record)

    log.handle(record)

    assert SECRET in (record.exc_text or "")  # the record stays as it was for others
    assert SECRET not in stream.getvalue()


def test_a_warning_of_pydantic_s_names_no_input(stream: io.StringIO) -> None:
    logging.getLogger("py.warnings").warning(
        "%s", f"Expected `int` [field_name='count', input_value='{SECRET}, so', input_type=str]"
    )

    assert SECRET not in stream.getvalue()
    assert "input_type=str" in stream.getvalue()


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (RuntimeError("disk\ngone"), "disk gone"),
        (OSError(28, "No space left on device"), "No space left on device"),
        (psycopg.OperationalError("connection refused"), "connection refused"),
        (PoolTimeout("couldn't get a connection after 30.00 sec"), "couldn't get a connection"),
        (httpx2.ConnectError("certificate verify failed"), "certificate verify failed"),
    ],
)
def test_the_words_of_an_error_that_quotes_nothing_stay(
    stream: io.StringIO, error: Exception, words: str
) -> None:
    log.error("failed", exc_info=error)

    assert words in said(error)
    assert one_line(error) == " ".join(str(error).split())
    assert words.split()[0] in stream.getvalue()


def test_an_error_whose_text_cannot_be_made_is_logged(stream: io.StringIO) -> None:
    class Mute(Exception):
        def __str__(self) -> str:
            raise ValueError("no words")

    log.error("failed", exc_info=ExceptionGroup("both", [Mute(), row()]))

    assert "Mute" in stream.getvalue() and SECRET not in stream.getvalue()
