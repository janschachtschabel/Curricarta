"""What others read of the words of a published document (plan M4v A2): its outline, its wording as the rights
of its entry allow at that moment, and nothing of how it was worked on. Asked of a document with a row of
every kind (tests/api/whole_document.py), whose words say what they are."""

from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.answer_models import text_fields
from tests.api.interpreted import editor
from tests.api.reading import (
    BLOCKS,
    DOCUMENT,
    OUTLINE,
    TITLES_TOO,
    TREE,
    Header,
    at,
    client,
    opened,
    reading,
    rights,
    stranger,
    whole,
)
from tests.api.test_documents import hidden_from_its_owner, url
from tests.api.whole_document import ADDRESS, Whole
from tests.db.l1 import add_document, publish
from tests.wording_fields import STRUCTURE, WORDING, WORKING_STATE

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url", "whole"]  # the fixtures, shared


@pytest.mark.parametrize(("status", "level"), [("unklar", "hidden"), ("geschuetzt", "quote")])
def test_an_unclear_wording_is_not_told_but_the_outline_is(
    client: TestClient, url: str, whole: Whole, stranger: Header, status: str, level: str
) -> None:
    rights(url, whole, status)

    owners, _ = reading(client, whole, whole.header)
    others, sent = reading(client, whole, stranger)

    # the document has a word in each field of its wording, so what is not told is not merely not there
    # - but for the blocks', and an excerpt's, asked by its own page (tests/test_third_party_reading.py)
    untold = {"Block.text", "Cell.text", "ExcerptPieceOut.text"}
    assert WORDING & text_fields(client.app) - owners.keys() == untold  # type: ignore[arg-type]
    assert others.keys() & WORDING == TITLES_TOO
    assert "Wortlaut" not in sent
    # but the address of a private entry and an edition that is not published, as further below
    # - and what counts in that one's place, which is told of it alone
    kept = {"DocumentOut.origin_url", "SupersededOut.iri", "SupersededOut.edition"}
    kept |= {"CurrentOut.iri", "CurrentOut.edition"}
    assert (owners.keys() & STRUCTURE) - others.keys() == kept
    for path in OUTLINE[1:]:
        assert client.get(at(whole, path), headers=stranger).json()["wording"] == level, path
        assert client.get(at(whole, path), headers=whole.header).json()["wording"] == "full", path
    refused = client.get(at(whole, BLOCKS), headers=stranger)
    assert (refused.status_code, refused.json()["code"]) == (403, "wording_hidden")


def test_an_open_wording_is_told_whole(client: TestClient, url: str, whole: Whole, stranger: Header) -> None:
    rights(url, whole, "amtlich")

    owners, _ = reading(client, whole, whole.header)
    others, _ = reading(client, whole, stranger)

    assert sorted((owners.keys() & WORDING) - others.keys()) == []


def test_the_service_may_hide_an_open_wording(
    url: str, whole: Whole, stranger: Header, tmp_path: Path
) -> None:
    rights(url, whole, "amtlich")

    with opened(url, tmp_path, third_party_verbatim="hidden") as client:
        others, sent = reading(client, whole, stranger)

    assert (others.keys() & WORDING, "Wortlaut" in sent) == (TITLES_TOO, False)


def test_a_reader_is_told_no_working_state(client: TestClient, whole: Whole, stranger: Header) -> None:
    owners, _ = reading(client, whole, whole.header)
    others, _ = reading(client, whole, stranger)

    assert {"ExtractionRef.kind", "ReviewCountsOut.nodes"} <= owners.keys()
    assert sorted(others.keys() & WORKING_STATE) == []
    document = client.get(at(whole, DOCUMENT), headers=stranger).json()
    tree = client.get(at(whole, TREE), headers=stranger).json()
    assert (document["extraction"], document["may_edit"], document["own"]) == (None, False, False)
    assert (tree["counts"], tree["nodes"][0]["findings"], tree["editable"]) == (None, None, False)
    for path in ("runs", "units", "findings", "interpretation", "interpretation/next?kind=unreviewed"):
        refused = client.get(f"{at(whole, DOCUMENT)}/{path}", headers=stranger)
        assert (refused.status_code, refused.json()["code"]) == (403, "not_yours_to_edit"), path


def test_the_address_of_a_private_entry_is_its_owners(
    client: TestClient, url: str, whole: Whole, stranger: Header, editor: Header
) -> None:
    def address(header: Header) -> Any:
        return client.get(at(whole, DOCUMENT), headers=header).json()["origin_url"]

    assert [address(header) for header in (whole.header, editor, stranger)] == [ADDRESS, ADDRESS, None]
    hidden_from_its_owner(url, str(whole.document))  # of no account: everybody sees the entry
    assert address(stranger) == ADDRESS


def test_an_owner_whose_entry_was_closed_reads_as_any_other(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    hidden_from_its_owner(url, str(whole.document))

    for path in OUTLINE[1:]:
        both = [client.get(at(whole, path), headers=each).json() for each in (whole.header, stranger)]
        owners, others = both
        if path == DOCUMENT:  # it is their own still, as is the edition before it
            assert owners.pop("supersedes")["edition"] == "2019"
            assert (owners.pop("own"), others.pop("own"), others.pop("supersedes")) == (True, False, None)
        assert owners == others, path
    refused = client.get(at(whole, BLOCKS), headers=whole.header)
    assert (refused.status_code, refused.json()["code"]) == (403, "wording_hidden")


def test_hidden_markdown_stays_hidden_once_published(
    url: str, whole: Whole, stranger: Header, tmp_path: Path
) -> None:
    rights(url, whole, "amtlich")

    with opened(url, tmp_path) as client:  # THIRD_PARTY_MARKDOWN: hidden
        hidden = client.get(at(whole, BLOCKS), headers=stranger)
        past = client.get(f"{at(whole, DOCUMENT)}/blocks?page=99", headers=stranger)
        own = client.get(at(whole, BLOCKS), headers=whole.header)
    with opened(url, tmp_path, third_party_markdown="accounts") as client:
        told_whole = client.get(at(whole, BLOCKS), headers=stranger)
        rights(url, whole, "geschuetzt")
        closed = client.get(at(whole, BLOCKS), headers=stranger)

    assert [(each.status_code, each.json()["code"]) for each in (hidden, past, closed)] == [
        (403, "file_hidden"), (403, "file_hidden"), (403, "wording_hidden"),
    ]  # fmt: skip
    assert (own.status_code, told_whole.status_code, told_whole.json()["wording"]) == (200, 200, "full")
    assert own.json() == told_whole.json()


def test_a_superseded_edition_not_published_is_not_named(
    client: TestClient, url: str, whole: Whole, stranger: Header
) -> None:
    before, copy = whole.rows["edition before"], None
    with psycopg.connect(url, autocommit=True) as connection:
        made = {"source": whole.source, "conversion": whole.rows["conversion"], "owner": whole.owner}
        copy = add_document(
            connection, made, iri="https://example.org/doc/vorher", revision=2, copy_of=before
        )
        connection.execute("UPDATE document SET frozen_at = now() WHERE id = %s", (copy,))
        publish(connection, copy)

    def named(header: Header) -> tuple[Any, Any]:
        read, copied = (
            client.get(f"/api/v1/documents/{each}", headers=header).json() for each in (whole.document, copy)
        )
        return read["supersedes"], copied["copy_of"]

    shown = ({"id": str(before), "iri": "https://example.org/doc/vorher", "edition": "2019"}, str(before))
    assert named(whole.header) == shown
    assert named(stranger) == (None, None)
    listed = client.get("/api/v1/documents", headers=stranger)
    assert str(before) not in listed.text
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, before)
    assert named(stranger) == shown


def _verbatim(client: TestClient, whole: Whole, header: Header) -> Any:
    [node] = client.get(at(whole, TREE), headers=header).json()["nodes"]
    return node["statements"][0]["fields"]["verbatim"]


def _set_rights(client: TestClient, whole: Whole, editor: Header, status: str) -> None:
    changed = client.patch(f"/api/v1/sources/{whole.source}", headers=editor, json={
        "rights_status": status, "rights_evidence": "Impressum",
    })  # fmt: skip
    assert changed.status_code == 200, changed.text


def test_a_status_raised_shows_the_wording_at_the_next_request(
    client: TestClient, whole: Whole, stranger: Header, editor: Header
) -> None:
    assert _verbatim(client, whole, stranger) is None

    _set_rights(client, whole, editor, "amtlich")

    assert _verbatim(client, whole, stranger) == "Wortlaut statement.verbatim"


def test_a_status_lowered_hides_it_at_once(
    client: TestClient, url: str, whole: Whole, stranger: Header, editor: Header
) -> None:
    rights(url, whole, "amtlich")
    assert _verbatim(client, whole, stranger) == "Wortlaut statement.verbatim"

    _set_rights(client, whole, editor, "unklar")

    assert _verbatim(client, whole, stranger) is None
    assert _verbatim(client, whole, whole.header) == "Wortlaut statement.verbatim"
