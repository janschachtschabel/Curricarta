"""That an export for others is given only while they are told what it holds (plan M4v A3;
app/api/exporting.py): asked before its rows are read, with them, and once more when the file is made - and
that nobody waits with a document's rows in hand. Who gets what: tests/api/test_exports_for_others.py."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.api import concepts_export, exporting, limits
from app.db.source_queries import Reader
from app.exports import kern_export as exporter_module
from app.exports.concepts_rows import read_concepts
from tests.api.reading import Header, client, rights, stranger, whole
from tests.api.test_documents import hidden_from_its_owner, url
from tests.api.test_exports_for_others import CONCEPTS, FILES, KERN, ask, kept, refusal, unpublish
from tests.api.whole_document import Whole

pytestmark = pytest.mark.pg
__all__ = ["client", "stranger", "url", "whole"]  # the fixtures, shared


def test_a_kept_file_is_given_to_others_no_more_once_they_are_not_told(
    client: TestClient, url: str, whole: Whole, stranger: Header, tmp_path: Path
) -> None:
    rights(url, whole, "amtlich")
    first = ask(client, whole, KERN, stranger)
    [file] = kept(tmp_path)
    file.write_bytes(b"# as kept")
    assert (first.status_code, ask(client, whole, KERN, stranger).text) == (200, "# as kept")

    rights(url, whole, "unklar")
    assert refusal(ask(client, whole, KERN, stranger)) == (403, "wording_hidden")
    rights(url, whole, "amtlich")
    unpublish(url, whole)
    assert refusal(ask(client, whole, KERN, stranger)) == (404, "no_document")


@FILES
@pytest.mark.parametrize(("change", "refused"), [
    (unpublish, (404, "no_document")),
    (lambda url, whole: rights(url, whole, "unklar"), (403, "wording_hidden")),
])  # fmt: skip
def test_a_withdrawal_between_check_and_read_gives_nothing(
    client: TestClient, url: str, whole: Whole, stranger: Header, path: str, monkeypatch: pytest.MonkeyPatch,
    change: Callable[[str, Whole], None], refused: tuple[int, str],
) -> None:  # fmt: skip
    rights(url, whole, "amtlich")
    counted = limits.within_limit

    async def meanwhile(*args: Any) -> None:
        await counted(*args)
        change(url, whole)

    monkeypatch.setattr(exporting, "within_limit", meanwhile)

    assert refusal(ask(client, whole, path, stranger)) == refused


def _once_built(client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str, change: Any) -> None:
    """``change`` once the file is there, before it is answered."""
    exporter = client.app.state.kern_exporter  # type: ignore[attr-defined]
    name = "export" if path == KERN else "build"
    made = getattr(exporter, name)

    async def built(*args: Any) -> Any:
        given = await made(*args)
        change()
        return given

    monkeypatch.setattr(exporter, name, built)


@FILES
@pytest.mark.parametrize(("change", "refused"), [
    (unpublish, (404, "no_document")),
    (lambda url, whole: rights(url, whole, "unklar"), (403, "wording_hidden")),
])  # fmt: skip
def test_a_withdrawal_while_the_file_is_built_gives_nothing(
    client: TestClient, url: str, whole: Whole, stranger: Header, path: str, monkeypatch: pytest.MonkeyPatch,
    change: Callable[[str, Whole], None], refused: tuple[int, str],
) -> None:  # fmt: skip
    rights(url, whole, "amtlich")
    _once_built(client, monkeypatch, path, lambda: change(url, whole))

    assert refusal(ask(client, whole, path, stranger)) == refused


@FILES
def test_who_edits_no_more_once_the_file_is_built_is_not_given_the_editors_file(
    client: TestClient, url: str, whole: Whole, path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rights(url, whole, "amtlich")
    _once_built(client, monkeypatch, path, lambda: hidden_from_its_owner(url, str(whole.document)))

    answer = ask(client, whole, path, whole.header)

    assert refusal(answer) == (503, "export_unavailable") and answer.headers["retry-after"]
    monkeypatch.undo()
    assert "for readers of the published document" in ask(client, whole, path, whole.header).text


def test_the_rows_of_the_concepts_are_read_once_there_is_a_place_to_build_them(
    client: TestClient, url: str, whole: Whole, stranger: Header, monkeypatch: pytest.MonkeyPatch
) -> None:
    rights(url, whole, "amtlich")
    exporter = client.app.state.kern_exporter  # type: ignore[attr-defined]
    read: list[bool] = []

    async def noting(connection: Any, document: UUID, reader: Reader) -> Any:
        read.append(reader.verbatim == "full" and exporter._others.locked())
        return await read_concepts(connection, document, reader)

    monkeypatch.setattr(concepts_export, "read_concepts", noting)
    assert ask(client, whole, CONCEPTS, stranger).status_code == 200
    assert read == [True]

    exporter._others = asyncio.Semaphore(0)  # others' builds go on
    with monkeypatch.context() as no_time:
        no_time.setattr(exporter_module, "REQUEST_S", 0.0)
        no_time.setattr(exporter_module, "MIN_WAIT_S", 0.05)
        assert refusal(ask(client, whole, CONCEPTS, stranger)) == (503, "export_unavailable")
    assert read == [True]
    assert ask(client, whole, CONCEPTS, whole.header).status_code == 200  # an editor has a place of their own
