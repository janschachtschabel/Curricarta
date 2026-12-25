"""The works an account may choose or look for (app/api/works.py; plan M4v A4): those it reads a document of,
the editors all of them."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import editor, stranger
from tests.api.test_document_page import SPELT, Shelf, a_work, shelf
from tests.api.test_documents import client, url

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "shelf", "stranger", "url"]  # the fixtures, shared

type Header = dict[str, str]
WORKS = "/api/v1/works"


def asked(client: TestClient, header: Header, **params: Any) -> tuple[list[str], bool]:
    answer = client.get(WORKS, headers=header, params=params)
    assert answer.status_code == 200, answer.text
    assert answer.json().keys() == {"works", "truncated"}
    return [work["title"] for work in answer.json()["works"]], answer.json()["truncated"]


def without_document(url: str, *titles: str) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        for title in titles:
            a_work(connection, title)


def test_works_name_none_of_a_hidden_document(
    client: TestClient, url: str, shelf: Shelf, stranger: Header
) -> None:
    shelf.add(shown=True, work="Lehrplan Offen")
    shelf.add(work="Lehrplan Geheim")
    without_document(url, "Lehrplan Leer")

    assert asked(client, stranger) == (["Lehrplan Offen"], False)
    # the hidden ones are not counted either
    assert asked(client, stranger, limit=1) == (["Lehrplan Offen"], False)
    assert asked(client, stranger, q="Geheim") == asked(client, stranger, q="Nichts") == ([], False)
    assert asked(client, shelf.header) == (["Lehrplan Geheim", "Lehrplan Offen"], False)
    assert client.get(WORKS).status_code == 401


def test_an_editor_finds_a_work_without_a_document(
    client: TestClient, url: str, shelf: Shelf, editor: Header
) -> None:
    without_document(url, "Lehrplan Leer")
    shelf.add(work="Lehrplan Geheim")

    [work] = client.get(WORKS, headers=editor, params={"q": "leer"}).json()["works"]

    assert {key: work[key] for key in ("title", "region", "short_title", "iri")} == {
        "title": "Lehrplan Leer", "region": "DE", "short_title": "lp", "iri": None,
    }  # fmt: skip
    assert asked(client, editor) == (["Lehrplan Geheim", "Lehrplan Leer"], False)


def test_the_works_come_by_title_and_say_when_there_are_more(
    client: TestClient, url: str, editor: Header
) -> None:
    without_document(url, *(f"Werk {number:02}" for number in range(50, -1, -1)))  # fifty-one

    titles, more = asked(client, editor)

    assert (titles, more) == ([f"Werk {number:02}" for number in range(50)], True)
    assert asked(client, editor, q="Werk 0", limit=2) == (["Werk 00", "Werk 01"], True)
    assert asked(client, editor, q="Werk 5") == (["Werk 50"], False)


def test_the_words_asked_are_no_pattern(client: TestClient, url: str, editor: Header) -> None:
    without_document(url, "Plan 100%", "Plan 1000", "Plan_neu")

    assert asked(client, editor, q="100%") == (["Plan 100%"], False)
    assert asked(client, editor, q="n_n") == (["Plan_neu"], False)
    assert len(asked(client, editor, q="  ")[0]) == 3
    for params in ({"q": "a" * 201}, {"limit": 0}, {"limit": 51}):
        answer = client.get(WORKS, headers=editor, params=params)
        assert (answer.status_code, answer.json()["code"]) == (422, "validation_failed"), params


def test_a_work_is_found_however_its_title_is_spelt(client: TestClient, url: str, editor: Header) -> None:
    without_document(url, *SPELT)

    for kept, typed in SPELT.items():
        for q in (kept, typed, typed.upper()):
            assert asked(client, editor, q=q) == ([kept], False), (kept, q)
