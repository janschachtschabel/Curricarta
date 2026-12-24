"""The concepts through the API (app/api/concepts.py; plan M3b F2): found by the beginning of a word and by
words, and read with their names - the confirmed ones by every account, a document's proposals by who reads
it. No model and no net has a part in it."""

import socket
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db.candidates import SEARCHED_SIGNS
from tests.api.interpreted import Interpreted, a_document, editor, interpreting, made, stranger
from tests.api.test_documents import client, hidden_from_its_owner, url
from tests.db.concept_rows import OP, add_competency, add_concept, merge
from tests.db.l1 import CV

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared
CONCEPTS = "/api/v1/concepts"


def found(client: TestClient, header: dict[str, str], q: str, **asked: Any) -> list[str]:
    answer = client.get(CONCEPTS, headers=header, params={"q": q} | asked)
    assert answer.status_code == 200, answer.text
    return [hit["label"] for hit in answer.json()]


def test_a_word_begun_finds_the_concepts_it_begins(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        for label in ("Elektrische Stromstärke", "Stromstärke", "Stromkreis", "Widerstand (Ω) 100%"):
            add_concept(connection, None, label)
        add_concept(connection, None, "Stromfeld", concept_class="area")
        gone, into = add_concept(connection, None, "Strudel"), add_concept(connection, None, "Wirbel")
        merge(connection, gone, into)
        add_concept(connection, made.document, "Stromrechnung")
        add_concept(connection, made.document, "Stromtod", review_status_iri=CV + "rev_rejected")

    begun = found(client, stranger, "stromst")
    # the label that begins so goes first; what shares parts of the word follows
    assert begun[:2] == ["Stromstärke", "Elektrische Stromstärke"]
    assert found(client, stranger, "Stromstä")[0] == "Stromstärke"
    # the shorter first; one merged leads to its end; a proposal is told only with its document
    assert found(client, stranger, "Str") == [
        "Wirbel", "Stromfeld", "Stromkreis", "Stromstärke", "Elektrische Stromstärke",
    ]  # fmt: skip
    assert "Stromrechnung" in found(client, made.header, "str", document_id=made.document)
    assert "Stromtod" not in found(client, made.header, "str", document_id=made.document)
    assert found(client, stranger, "strom", concept_class="area") == ["Stromfeld"]
    assert found(client, stranger, "str", limit=2) == ["Wirbel", "Stromfeld"]
    # a sign of the text is no operator, and words are found wherever they stand
    assert found(client, stranger, "widerstand (Ω) 100%") == ["Widerstand (Ω) 100%"]
    assert found(client, stranger, "Welcher Stromkreis?")[:1] == ["Stromkreis"]
    for nothing in (" ", "(", ".*", "%", "\\"):
        assert found(client, stranger, nothing) == []


def test_a_hit_names_the_language_of_its_label(
    client: TestClient, url: str, stranger: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        add_concept(connection, None, "Strom")
        add_concept(connection, None, "Stream", language="en")

    hits = client.get(CONCEPTS, headers=stranger, params={"q": "str"}).json()

    assert {hit["label"]: hit["language"] for hit in hits} == {"Strom": "de", "Stream": "en"}


def test_a_question_is_bounded(client: TestClient, stranger: dict[str, str]) -> None:
    for q in ("", "a" * (SEARCHED_SIGNS + 1), "a\x00"):
        refused = client.get(CONCEPTS, headers=stranger, params={"q": q})
        assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")
    assert client.get(CONCEPTS, headers=stranger, params={"q": "a" * SEARCHED_SIGNS}).status_code == 200
    assert client.get(CONCEPTS, params={"q": "a"}).status_code == 401


def test_a_stranger_sees_no_proposal(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str], editor: dict[str, str]
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        proposal = add_concept(connection, made.document, "Geheimes")

    search = client.get(CONCEPTS, headers=stranger, params={"q": "Geh", "document_id": str(made.document)})
    assert (search.status_code, search.json()["code"]) == (404, "no_document")
    assert found(client, stranger, "Geheimes") == []
    # as one that is not there
    for concept in (proposal, uuid4()):
        read = client.get(f"{CONCEPTS}/{concept}", headers=stranger)
        assert (read.status_code, read.json()) == (
            404, {"code": "no_concept", "message": "No such concept.", "details": {}},
        )  # fmt: skip
    for header in (made.header, editor):
        assert client.get(f"{CONCEPTS}/{proposal}", headers=header).json()["label"] == "Geheimes"

    hidden_from_its_owner(url, str(made.document))
    assert client.get(f"{CONCEPTS}/{proposal}", headers=made.header).status_code == 404
    search = client.get(CONCEPTS, headers=made.header, params={"q": "G", "document_id": str(made.document)})
    assert (search.status_code, search.json()["code"]) == (403, "file_hidden")


def test_a_concept_is_read_with_its_names_and_what_is_broader(
    client: TestClient, url: str, made: Interpreted, stranger: dict[str, str], editor: dict[str, str]
) -> None:
    other = a_document(url, "Andere", b"\x02" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(
            connection, None, "Strom", qualifier="Physik", definition="Bewegte Ladung.",
            granularity_scheme=CV + "ContentGranularities", granularity_iri=CV + "gran_topic",
        )  # fmt: skip
        above = add_concept(connection, None, "Elektrizität", language="en")
        private = add_concept(connection, other.document, "Geheimes")
        connection.execute(
            "INSERT INTO concept_label (concept_id, label, label_key, role)"
            " VALUES (%s, 'Fluss', 'fluss', 'alt')",
            (concept,),
        )
        for broader in (above, private):
            connection.execute("INSERT INTO concept_broader VALUES (%s, %s)", (concept, broader))
        competency = add_competency(connection, made.document, concept)
        merged = add_concept(connection, None, "Stromfluss")
        merge(connection, merged, concept, uuid4())

    with psycopg.connect(url, autocommit=True) as connection:
        own, below = (add_concept(connection, made.document, label) for label in ("Eigenes", "Unteres"))
        connection.execute("INSERT INTO concept_broader VALUES (%s, %s)", (below, own))
        connection.execute("INSERT INTO concept_broader VALUES (%s, %s)", (below, above))

    def read(which: UUID, header: dict[str, str]) -> dict[str, Any]:
        return dict(client.get(f"{CONCEPTS}/{which}", headers=header).json())

    told = read(concept, stranger)
    brief = {"id": str(concept), "concept_class": "content", "label": "Strom", "qualifier": "Physik",
             "language": "de", "state": "confirmed"}  # fmt: skip
    assert {name: told[name] for name in brief} == brief
    assert (told["definition"], told["granularity"], told["revision"], told["iri"]) == (
        "Bewegte Ladung.", CV + "gran_topic", 1, f"https://example.org/concept/{concept}",
    )  # fmt: skip
    assert told["names"] == [{"label": "Fluss", "role": "alt", "language": "de"}]
    assert (told["document_id"], told["merged_into"], told["content"]) == (None, None, None)
    assert told["labels"][CV + "gran_topic"]
    # another document's proposal above it is told to the editors alone
    assert [(each["label"], each["language"]) for each in told["broader"]] == [("Elektrizität", "en")]
    assert {each["label"] for each in read(concept, editor)["broader"]} == {"Elektrizität", "Geheimes"}

    of_own = read(below, made.header)["broader"]
    assert [each["label"] for each in of_own] == ["Eigenes", "Elektrizität"]

    of_document = read(competency, made.header)
    assert (of_document["document_id"], of_document["content"], of_document["operator_iri"]) == (
        str(made.document), brief, OP + "anwenden",
    )  # fmt: skip
    assert (read(merged, stranger)["state"], read(merged, stranger)["merged_into"]) == ("merged", brief)


def test_reading_concepts_asks_no_net(
    interpreting: TestClient,
    url: str,
    made: Interpreted,
    editor: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        concept = add_concept(connection, made.document)
    interpreting.get("/api/v1/me", headers=editor)  # the pool's own connections stand
    asked: list[Any] = []

    def barred(*address: Any, **_: Any) -> Any:
        asked.append(address)
        raise OSError("no net in this test")

    monkeypatch.setattr(socket, "getaddrinfo", barred)
    monkeypatch.setattr(socket.socket, "connect", barred)
    monkeypatch.setattr(socket.socket, "connect_ex", barred)

    interpretation = f"/api/v1/documents/{made.document}/interpretation"
    for path in (
        interpretation, f"{interpretation}/statements/{made.statement}", f"{CONCEPTS}/review",
        f"{CONCEPTS}/{concept}", f"{CONCEPTS}?q=Strom&document_id={made.document}",
    ):  # fmt: skip
        assert interpreting.get(path, headers=editor).status_code == 200, path
    assert asked == []
