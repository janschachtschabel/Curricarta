"""The whole document (tests/api/whole_document.py) published, and what an account is told of it over every
route that reads one: what the tests of who is told what ask with (plan M4v A2)."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from tests.answer_models import told
from tests.api.interpreted import BASE
from tests.api.test_documents import PUBLIC, an_account
from tests.api.whole_document import Whole, a_whole_document
from tests.db.l1 import publish
from tests.support import make_settings, selector_client

Told = dict[str, list[Any]]
Header = dict[str, str]
DOCUMENT = "/api/v1/documents/{document_id}"
TREE, RULES, SPECIFICATIONS = f"{DOCUMENT}/tree", f"{DOCUMENT}/rules", f"{DOCUMENT}/specifications"
STATEMENT = f"{DOCUMENT}/interpretation/statements/{{statement_id}}"
NODE = f"{DOCUMENT}/interpretation/nodes/{{node_id}}"
OUTLINE = [
    "/api/v1/documents", DOCUMENT, TREE, RULES, f"{DOCUMENT}/assessments", SPECIFICATIONS, STATEMENT, NODE,
    f"{DOCUMENT}/occupations",
]  # fmt: skip
BLOCKS = f"{DOCUMENT}/blocks"
# a label that is a statement's wording, or a node's title
TITLES_TOO = {"assessments.TargetOut.label", "rule_answers.LinkOut.label"}
HIDDEN_WORDS = ("Verworfen", "Vorgeschlagen", "Veraltet", "Arbeitsstand")


@contextmanager
def opened(url: str, store: Path, **settings: Any) -> Iterator[TestClient]:
    made = make_settings(
        database_url=url, storage_dir=store, interpretation_enabled=True, iri_base=BASE, **settings
    )
    with selector_client(create_app(made), base_url=PUBLIC) as client:
        yield client


@pytest.fixture
def client(url: str, tmp_path: Path) -> Iterator[TestClient]:
    with opened(url, tmp_path) as made:
        yield made


@pytest.fixture
def whole(url: str) -> Whole:
    """The document of an entry of unclear rights, published."""
    made = a_whole_document(url)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, made.document)
    rights(url, made, "unklar")
    return made


@pytest.fixture
def stranger(url: str) -> Header:
    return an_account(url, "Fremd")[1]


def rights(url: str, whole: Whole, status: str) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE source SET rights_status = %s, rights_evidence = 'Impressum' WHERE id = %s",
            (status, whole.source),
        )


def at(whole: Whole, path: str) -> str:
    asked = path.format(
        document_id=whole.document, statement_id=whole.rows["statement"], node_id=whole.rows["node"]
    )
    return f"{asked}?page=1" if path == BLOCKS else asked


def reading(client: TestClient, whole: Whole, header: Header, paths: list[str] = OUTLINE) -> tuple[Told, str]:
    """What the caller is told, by field, and all of it as it was sent."""
    said: Told = {}
    sent = []
    for path in paths:
        answer = client.get(at(whole, path), headers=header)
        assert answer.status_code == 200, (path, answer.text)
        for field, values in told(client.app, path, answer.json()).items():  # type: ignore[arg-type]
            said.setdefault(field, []).extend(values)
        sent.append(answer.text)
    return said, "\n".join(sent)
