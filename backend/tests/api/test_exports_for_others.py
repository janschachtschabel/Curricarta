"""A published document's kern.ttl and concepts.ttl for an account that reads it but does not edit it (plan
M4v A3; app/api/exporting.py): given while the rights of its entry let its wording be told whole, read as
somebody of no rights at all, kept apart, silent on the check - and the owner's and the editors' as they
were. That they hold what the pages show is held in tests/test_page_and_export.py."""

import re
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import concepts_export, kern_export
from app.db.documents import DocumentError
from app.db.source_queries import SERVICE, Reader, any_other
from app.exports import kern_child, kern_others
from app.exports.concepts_rows import read_concepts
from app.exports.kern_rdf import KERN_GRAPH_VERSION
from app.exports.kern_rows import read_document
from tests.api.interpreted import editor
from tests.api.reading import DOCUMENT, Header, at, client, opened, rights, stranger, whole
from tests.api.test_documents import hidden_from_its_owner, url
from tests.api.whole_document import ADDRESS, Whole
from tests.db.l1 import publish

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url", "whole"]  # the fixtures, shared
KERN, CONCEPTS = f"{DOCUMENT}/kern.ttl", f"{DOCUMENT}/concepts.ttl"
FILES = pytest.mark.parametrize("path", [KERN, CONCEPTS])
# of the check and of what waits for the editors: nothing others are told
OF_THE_CHECK = re.compile("violation|graph version|not reviewed|unreviewed|checked", re.IGNORECASE)


def ask(client: TestClient, whole: Whole, path: str, header: Header) -> Any:
    return client.get(at(whole, path), headers=header)


def refusal(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["code"]


def unpublish(url: str, whole: Whole) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("DELETE FROM publication WHERE document_id = %s", (whole.document,))


def kept(store: Path) -> list[Path]:
    return [path for path in store.rglob("*") if path.is_file()]


@FILES
def test_a_third_party_exports_an_official_document(
    client: TestClient, url: str, whole: Whole, stranger: Header, tmp_path: Path, path: str
) -> None:
    rights(url, whole, "amtlich")

    answer = ask(client, whole, path, stranger)

    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "text/turtle; charset=utf-8"
    assert answer.headers["content-disposition"].endswith(f'-{whole.document}-r1.ttl"')
    assert answer.headers["cache-control"] == "private, no-store"
    assert "etag" not in answer.headers and "last-modified" not in answer.headers
    assert "Wortlaut decomposition" in answer.text or "Wortlaut statement.verbatim" in answer.text
    # what it is, first of all
    head = [line for line in answer.text.splitlines() if line.startswith("#")]
    assert "for readers of the published document" in head[0]
    assert any(line.startswith("# not the whole ") for line in head)
    assert "# the wordings are in it by the rights status of their source: amtlich" in head
    # kern.ttl is kept, under a name that says for whom
    assert [path.name.startswith("kern-others-") for path in kept(tmp_path)] == [True] * (path == KERN)


@FILES
@pytest.mark.parametrize(("status", "settings"), [
    ("unklar", {}), ("geschuetzt", {}), ("amtlich", {"third_party_verbatim": "quote"}),
    ("amtlich", {"third_party_verbatim": "hidden"}),
])  # fmt: skip
def test_a_third_party_exports_no_unclear_one(
    url: str, whole: Whole, stranger: Header, tmp_path: Path, path: str, status: str, settings: Any
) -> None:
    rights(url, whole, status)

    with opened(url, tmp_path, **settings) as client:
        assert refusal(ask(client, whole, path, stranger)) == (403, "wording_hidden")
        assert kept(tmp_path) == []  # not made either
        assert ask(client, whole, path, whole.header).status_code == 200


@FILES
def test_what_is_not_published_is_none_to_others(
    client: TestClient, url: str, whole: Whole, stranger: Header, path: str
) -> None:
    rights(url, whole, "amtlich")
    unpublish(url, whole)

    assert refusal(ask(client, whole, path, stranger)) == (404, "no_document")


@FILES
def test_an_export_for_others_says_nothing_of_the_check(
    client: TestClient, url: str, whole: Whole, stranger: Header, path: str
) -> None:
    rights(url, whole, "amtlich")
    with psycopg.connect(url, autocommit=True) as connection:  # checked under a graph nobody recorded
        connection.execute("UPDATE extraction_run SET graph_version = NULL")

    others, owners = (ask(client, whole, path, header) for header in (stranger, whole.header))

    assert OF_THE_CHECK.search(owners.text)
    assert OF_THE_CHECK.search(others.text) is None
    ours = {name for name in others.headers if name.startswith("curricarta-")}
    assert ours == (set() if path == KERN else {"curricarta-generated"})
    assert "unreviewed" not in others.headers.get("curricarta-generated", "")
    if path == KERN:
        assert owners.headers["curricarta-graph-version"].endswith(f"built={KERN_GRAPH_VERSION}")


def test_the_two_versions_never_share_a_key(
    client: TestClient, url: str, whole: Whole, stranger: Header, editor: Header, tmp_path: Path
) -> None:
    rights(url, whole, "amtlich")

    first = ask(client, whole, KERN, stranger).content
    [others] = kept(tmp_path)
    owners = ask(client, whole, KERN, whole.header).content
    [file] = set(kept(tmp_path)) - {others}  # the owner's, which the editors are given too, and nobody else
    assert file.read_bytes() == owners == ask(client, whole, KERN, editor).content
    assert ask(client, whole, KERN, stranger).content == others.read_bytes() == first != owners
    assert set(kept(tmp_path)) == {file, others}


@FILES
def test_others_are_read_for_as_somebody_of_no_rights(
    client: TestClient, url: str, whole: Whole, stranger: Header, editor: Header, path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Neither as the service nor as the caller: of an editor, or of an owner whose entry was closed, the
    query's conditions would hold less back than of anybody else."""
    rights(url, whole, "amtlich")
    module, name = (kern_export, "read_document") if path == KERN else (concepts_export, "read_concepts")
    read = getattr(module, name)
    asked: list[Reader] = []

    async def noting(connection: Any, document: UUID, reader: Reader) -> Any:
        asked.append(reader)
        return await read(connection, document, reader)

    monkeypatch.setattr(module, name, noting)
    for header in (stranger, whole.header, editor):
        assert ask(client, whole, path, header).status_code == 200
    hidden_from_its_owner(url, str(whole.document))
    closed = ask(client, whole, path, whole.header)

    others, owner, editors, closed_to = asked
    assert others == closed_to == any_other("full") == Reader(UUID(int=0), sees_all=False, verbatim="full")
    assert (owner.account_id, owner.sees_all, editors.sees_all) == (whole.owner, False, True)
    assert SERVICE not in asked
    # of no account now, its address is everybody's: else the file is the one the others are given
    assert closed.status_code == 200 and "Verworfen" not in closed.text and "Arbeitsstand" not in closed.text


@FILES
def test_an_owner_whose_entry_was_closed_exports_nothing_unpublished(
    client: TestClient, url: str, whole: Whole, path: str
) -> None:
    rights(url, whole, "amtlich")
    hidden_from_its_owner(url, str(whole.document))
    unpublish(url, whole)

    assert refusal(ask(client, whole, path, whole.header)) == (403, "file_hidden")


def test_a_private_import_s_address_is_told_to_nobody_else(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    rights(url, whole, "amtlich")
    key = ADDRESS.partition("?")[2]
    paths = [DOCUMENT, "/api/v1/documents", KERN, CONCEPTS]

    for path in paths:
        assert key not in ask(client, whole, path, stranger).text, path
    for path in paths[:3]:
        assert key in ask(client, whole, path, whole.header).text, path
    hidden_from_its_owner(url, str(whole.document))  # of no account: everybody sees the entry
    for path in paths[:3]:
        assert key in ask(client, whole, path, stranger).text, path


@pytest.mark.parametrize("published", [True, False])
def test_an_edition_superseded_is_named_once_it_is_published(
    client: TestClient, url: str, whole: Whole, stranger: Header, published: bool
) -> None:
    rights(url, whole, "amtlich")
    if published:
        with psycopg.connect(url, autocommit=True) as connection:
            publish(connection, whole.rows["edition before"])

    told = [ask(client, whole, path, stranger).text for path in (DOCUMENT, KERN)]

    assert ["https://example.org/doc/vorher" in text for text in told] == [published, published]
    assert "https://example.org/doc/vorher" in ask(client, whole, KERN, whole.header).text


def test_others_are_not_told_what_the_operators_have_to_do(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    rights(url, whole, "amtlich")
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("ALTER TABLE specification DISABLE TRIGGER USER")
        connection.execute("UPDATE specification SET iri = NULL")

    others, owners = (ask(client, whole, KERN, header) for header in (stranger, whole.header))

    assert refusal(others) == refusal(owners) == (409, "export_unnamed")
    assert "name_frozen" in owners.json()["message"]
    assert "app." not in others.json()["message"] and "draft" not in others.json()["message"]


@FILES
def test_a_status_changed_makes_another_export(
    client: TestClient, url: str, whole: Whole, stranger: Header, tmp_path: Path, path: str
) -> None:
    """The entry's as it is now, not the document's copy, which nothing changes after it was made."""
    said = {}
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE source SET license = 'CC BY 4.0'")  # an open one has to name it
    for status in ("amtlich", "offen_lizenziert"):
        rights(url, whole, status)
        said[status] = [ask(client, whole, path, header).text for header in (whole.header, stranger)]

    for status, (owners, others) in said.items():
        assert f"rights status of their source: {status}\n" in others
        if path == KERN:
            line = f'dct:rights "Rechtestatus der Wortlaute: {status}"@de'
            assert line in owners and line in others
    if path == KERN:
        assert len(kept(tmp_path)) == 4  # the owner's and the others', one of each status


async def _rows(url: str, whole: Whole) -> Any:
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
        return await read_document(connection, whole.document, SERVICE)


@pytest.mark.anyio
async def test_rows_are_read_for_nobody_who_is_not_told_the_wording_whole(url: str, whole: Whole) -> None:
    """Whatever a route forgot to ask: there is no file of a part of the wording, nor of what is not read."""
    readers = [any_other("hidden"), any_other("quote"), any_other("full")]
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
        for read in (read_document, read_concepts):
            for reader in readers:  # of unclear rights
                with pytest.raises(DocumentError, match="not the reader's to be told"):
                    await read(connection, whole.document, reader)
        rights(url, whole, "amtlich")
        rows = await read_document(connection, whole.document, any_other("full"))
        assert rows.for_others and rows.file is None
        assert (rows.document["violations"], rows.document["checked_graph"]) == (None, None)
        unpublish(url, whole)
        for read in (read_document, read_concepts):
            with pytest.raises(DocumentError, match="no document"):
                await read(connection, whole.document, any_other("full"))


@pytest.mark.anyio
async def test_the_owner_s_exports_are_as_before(
    client: TestClient, url: str, whole: Whole, editor: Header
) -> None:
    """To the byte what the service's rows give, as before others had an export; and their lines those the
    image before gave (tests/api/test_reading_as_before.py)."""
    rows = await _rows(url, whole)
    before = kern_child.turtle(rows)
    concepts = {ask(client, whole, CONCEPTS, header).content for header in (whole.header, editor)}

    assert [ask(client, whole, KERN, header).content for header in (whole.header, editor)] == [before] * 2
    assert len(concepts) == 1 and b"not reviewed: 1" in concepts.pop()
    with pytest.raises(ValueError, match="who edits"):
        kern_others.turtle_for_others(rows)
