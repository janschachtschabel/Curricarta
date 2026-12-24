"""What the API's tests of the interpretation and the concepts share (plan M3b F2): a client of a service that
interprets, and a document X5 has checked, with a statement decomposed."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from tests.api.test_document_units import a_run
from tests.api.test_documents import PUBLIC, a_conversion, an_account
from tests.db.interpretation_rows import add_decomposition
from tests.db.l1 import add_document, add_node, add_statement
from tests.support import make_settings, selector_client

BASE = "https://example.org/"
CONCEPTS = "/api/v1/concepts"


@pytest.fixture
def interpreting(url: str, tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(
        database_url=url, storage_dir=tmp_path, interpretation_enabled=True, iri_base=BASE
    )
    with selector_client(create_app(settings), base_url=PUBLIC) as test_client:
        yield test_client


@dataclass(frozen=True)
class Interpreted:
    owner: UUID
    header: dict[str, str]
    document: UUID
    node: UUID
    statement: UUID
    decomposition: UUID


def a_document(url: str, name: str = "Lehrkraft", digest: bytes = b"\x01" * 32) -> Interpreted:
    """A document of an account of its own, checked by X5, its one statement decomposed."""
    owner, header = an_account(url, name)
    made = a_conversion(url, owner, digest)
    with psycopg.connect(url, autocommit=True) as connection:
        document = add_document(connection, made, title="Lernfeld 1")
        node = add_node(connection, document, original_title="Arbeit planen")
        statement = add_statement(connection, document, node)
        decomposition = add_decomposition(connection, document, statement, confidence=0.9)
    a_run(url, str(document), "X5")
    return Interpreted(owner, header, document, node, statement, decomposition)


@pytest.fixture
def made(url: str) -> Interpreted:
    return a_document(url)


@pytest.fixture
def editor(url: str) -> dict[str, str]:
    return an_account(url, "Redaktion", ("redaktion",))[1]


@pytest.fixture
def stranger(url: str) -> dict[str, str]:
    return an_account(url, "Fremde")[1]


def seen(*concepts: UUID | str, revision: int = 1) -> list[dict[str, Any]]:
    return [{"id": str(concept), "revision": revision} for concept in concepts]


def post(client: TestClient, header: dict[str, str], action: str, **body: Any) -> Any:
    return client.post(f"{CONCEPTS}/{action}", headers=header, json=body)


def refusal(answer: Any) -> tuple[int, str, dict[str, Any]]:
    return answer.status_code, answer.json()["code"], answer.json()["details"]
