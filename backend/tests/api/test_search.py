"""The search in the wording of curricula through the API (plan M4 A5): who is told what, what is refused, and
that the term is written down nowhere. What is found and read: tests/db/test_wording_search.py."""

import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import search as route
from app.api.app import create_app
from app.core.logging import configure_logging
from tests.api.test_documents import PUBLIC, an_account, url
from tests.db.searched_plans import a_draft, a_plan, an_entry, set_rights
from tests.support import make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared

SEARCH = "/api/v1/search"
LIGHT = {"Optik": ["Sie beschreiben die Brechung des Lichts."], "Wärme": ["Sie messen Temperaturen."]}
type Header = dict[str, str]


@pytest.fixture
def client(url: str, tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(database_url=url, storage_dir=tmp_path, third_party_verbatim="full")
    with selector_client(create_app(settings), base_url=PUBLIC, raise_server_exceptions=False) as opened:
        yield opened


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


@pytest.fixture
def stranger(url: str) -> Header:
    return an_account(url, "Fremd")[1]


def found(client: TestClient, header: Header, q: str, **body: Any) -> dict[str, Any]:
    answer = client.post(SEARCH, headers=header, json={"q": q} | body)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def none_found(whole: int = 0, titles: int = 0) -> dict[str, Any]:
    return {
        "documents": [], "total_documents": 0, "searched_whole": whole, "searched_titles": titles,
        "not_searchable": 0, "drafts_left_out": 0, "limit": 20, "offset": 0,
    }  # fmt: skip


def test_a_section_is_told_with_its_excerpt(
    client: TestClient, sync: psycopg.Connection, stranger: Header
) -> None:
    plan = a_plan(sync, LIGHT, title="Physik", issuer="Ministerium", edition="2019")
    [(node,)] = sync.execute("SELECT id FROM node WHERE original_title = 'Optik'").fetchall()

    assert found(client, stranger, "Brechung") == none_found(whole=1) | {
        "total_documents": 1,
        "documents": [{
            "id": str(plan), "title": "Physik", "regions": ["DE-NW"], "sector": "school",
            "issuer": "Ministerium", "edition": "2019", "revision": 1, "state": "published",
            "superseded": False, "newer_revision": None, "wording_searched": True, "sections": 1,
            "first": [{
                "node_id": str(node), "title": [{"text": "Optik", "hit": False}],
                "excerpt": [{"text": "Sie beschreiben die ", "hit": False}, {"text": "Brechung", "hit": True},
                            {"text": " des Lichts.", "hit": False}],
            }],
        }],
    }  # fmt: skip


@pytest.mark.parametrize("rights", ["unklar", "geschuetzt"])
def test_a_word_of_a_hidden_wording_is_as_none(
    client: TestClient, sync: psycopg.Connection, stranger: Header, rights: str
) -> None:
    a_plan(sync, LIGHT, rights=rights)

    hidden, unknown = (
        client.post(SEARCH, headers=stranger, json={"q": q}) for q in ("Brechung", "Quastenflosser")
    )

    assert hidden.json() == unknown.json() == none_found(titles=1)
    assert len(hidden.content) == len(unknown.content)
    [hit] = found(client, stranger, "Optik")["documents"][0]["first"]
    assert (hit["title"], hit["excerpt"]) == ([{"text": "Optik", "hit": True}], [])


def test_a_hidden_document_changes_no_answer(
    client: TestClient, sync: psycopg.Connection, stranger: Header
) -> None:
    a_plan(sync, LIGHT)
    terms = ("Brechung", "Optik", "Quastenflosser")
    before = [client.post(SEARCH, headers=stranger, json={"q": q}).content for q in terms]

    secret = {"Quastenflosser": ["Optik und Brechung am Quastenflosser."]}
    a_plan(sync, secret, published=False)
    a_draft(sync, an_entry(sync), secret)

    assert [client.post(SEARCH, headers=stranger, json={"q": q}).content for q in terms] == before


def test_rights_withdrawn_close_the_wording_at_once(
    client: TestClient, sync: psycopg.Connection, stranger: Header
) -> None:
    made = an_entry(sync)
    a_plan(sync, LIGHT, made=made)
    assert found(client, stranger, "Brechung")["total_documents"] == 1

    set_rights(sync, made["source"], "geschuetzt")

    assert found(client, stranger, "Brechung") == none_found(titles=1)


def test_the_service_that_tells_no_wording_searches_none(
    url: str, tmp_path: Path, sync: psycopg.Connection, stranger: Header
) -> None:
    a_plan(sync, LIGHT)
    settings = make_settings(database_url=url, storage_dir=tmp_path, third_party_verbatim="quote")
    with selector_client(create_app(settings), base_url=PUBLIC) as client:
        assert found(client, stranger, "Brechung") == none_found(titles=1)


def test_an_account_searches_its_own(client: TestClient, url: str, sync: psycopg.Connection) -> None:
    owner, header = an_account(url)
    a_draft(sync, an_entry(sync, "unklar", owner=owner), LIGHT, title="Entwurf")
    a_plan(sync, LIGHT, title="Frei")

    told = found(client, header, "Brechung")
    assert {each["title"]: each["state"] for each in told["documents"]} == {
        "Entwurf": "draft", "Frei": "published",
    }  # fmt: skip
    mine = found(client, header, "Brechung", mine=True)
    assert [each["title"] for each in mine["documents"]] == ["Entwurf"]
    assert mine["searched_whole"] == 1


@pytest.mark.parametrize("term", ["der und die", "?!"])
def test_words_of_no_meaning_say_so(client: TestClient, stranger: Header, term: str) -> None:
    refused = client.post(SEARCH, headers=stranger, json={"q": term})

    assert (refused.status_code, refused.json()["code"]) == (422, "only_stop_words")
    assert term not in refused.text


@pytest.mark.parametrize(
    "body",
    [
        {}, {"q": ""}, {"q": " \u00ad "}, {"q": "Geheimwort" * 21}, {"q": "Geheimwort\ud800"},
        {"q": "Geheimwort", "limit": 51}, {"q": "Geheimwort", "limit": 0}, {"q": "Geheimwort", "offset": -1},
        {"q": "Geheimwort", "Geheimwort": 1}, {"q": "Geheimwort", "subject": "geheimwort"},
        {"q": "Geheimwort", "stage": "Geheimwort"}, {"q": ["Geheimwort"]},
    ],
)  # fmt: skip
def test_a_body_that_is_none_is_refused_without_its_words(
    client: TestClient, stranger: Header, body: dict[str, Any]
) -> None:
    refused = client.post(SEARCH, headers=stranger, content=json.dumps(body))

    assert (refused.status_code, refused.json()["code"]) == (422, "validation_failed")
    assert "geheimwort" not in refused.text.casefold()


def test_the_filters_and_the_page_go_through(
    client: TestClient, sync: psycopg.Connection, stranger: Header
) -> None:
    a_plan(sync, LIGHT, title="A")
    a_plan(sync, LIGHT, title="B")
    a_plan(sync, LIGHT, title="C", regions=["DE-BY"])

    page = found(client, stranger, "Brechung", region="DE-NW", sector="school", limit=1, offset=1)

    assert [each["title"] for each in page["documents"]] == ["B"]
    assert (page["total_documents"], page["searched_whole"]) == (2, 2)
    assert found(client, stranger, "Brechung", subject="physik") == none_found()
    assert found(client, stranger, "Brechung", stage="primary") == none_found()


def test_thirty_searches_a_minute(client: TestClient, url: str, stranger: Header) -> None:
    for _ in range(route.PER_MINUTE):
        assert client.post(SEARCH, headers=stranger, json={"q": "Licht"}).status_code == 200

    refused = client.post(SEARCH, headers=stranger, json={"q": "Licht"})
    assert (refused.status_code, refused.json()["code"]) == (429, "too_many_searches")
    assert int(refused.headers["Retry-After"]) >= 1
    # each account has its own
    assert found(client, an_account(url, "Andere")[1], "Licht") == none_found()


def test_a_visitor_searches_nothing(client: TestClient) -> None:
    assert client.post(SEARCH, json={"q": "Licht"}).status_code == 401


def test_the_search_is_not_logged(
    client: TestClient, sync: psycopg.Connection, stranger: Header, monkeypatch: pytest.MonkeyPatch,
    restore_logging: None,
) -> None:  # fmt: skip
    a_plan(sync, {"Optik": ["Das Geheimwort der Optik."]})
    stream = io.StringIO()
    configure_logging("DEBUG", "json", stream=stream)
    statuses = [
        client.post(SEARCH, headers=stranger, json={"q": "Geheimwort"}).status_code,
        client.post(SEARCH, headers=stranger, json={"q": "Geheimwort" * 30}).status_code,
    ]

    # an error of the database that quotes what it was asked
    async def quoting(connection: psycopg.AsyncConnection, _: Any, term: str, *rest: Any, **more: Any) -> Any:
        await connection.execute("SELECT %s::integer", (term,))

    monkeypatch.setattr(route, "search_wording", quoting)
    failed = client.post(SEARCH, headers=stranger, json={"q": "Geheimwort"})
    statuses.append(failed.status_code)

    assert statuses == [200, 422, 500]
    log = stream.getvalue()
    assert log.count('"/api/v1/search"') >= 3, "the requests are in the log"
    assert "InvalidTextRepresentation 22P02" in log, "and what went wrong"
    assert "geheimwort" not in (log + failed.text).casefold()
    # nor in any table but those of the curricula
    of_the_plan = {"statement", "section_words"}
    for (table,) in sync.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    ).fetchall():
        held = sync.execute(
            f"SELECT count(*) FROM {table} t WHERE t::text ILIKE '%geheimwort%'"  # noqa: S608
        ).fetchone()
        assert held == ((1 if table in of_the_plan else 0),), table
    assert sync.execute("SELECT DISTINCT action FROM rate_event").fetchall() == [("search",)]


def test_a_database_away_says_try_again(
    client: TestClient, stranger: Header, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def away(*_: Any, **__: Any) -> None:
        raise psycopg.OperationalError("the connection is lost")

    monkeypatch.setattr(route, "search_wording", away)
    answer = client.post(SEARCH, headers=stranger, json={"q": "Licht"})

    assert (answer.status_code, answer.json()["code"]) == (503, "service_unavailable")
    assert "Retry-After" in answer.headers


def test_a_search_that_takes_too_long_says_so(
    client: TestClient, sync: psycopg.Connection, stranger: Header, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_plan(sync, LIGHT)

    with sync.transaction(), monkeypatch.context() as shorter:
        shorter.setattr("app.db.search_bounds.SECONDS", 0.5)
        sync.execute("SET LOCAL idle_in_transaction_session_timeout = '20s'")
        sync.execute("LOCK TABLE section_words")
        answer = client.post(SEARCH, headers=stranger, json={"q": "Licht"})

    assert (answer.status_code, answer.json()["code"]) == (503, "search_too_long")
    assert found(client, stranger, "Licht")["total_documents"] == 1, "the connection serves on"


def test_an_answer_names_the_rows_it_is_about(
    client: TestClient, sync: psycopg.Connection, stranger: Header
) -> None:
    """Each section leads to its place in the document, which the caller may open."""
    plan = a_plan(sync, LIGHT)
    [each] = found(client, stranger, "Optik")["documents"]

    tree = client.get(f"/api/v1/documents/{plan}/tree", headers=stranger).json()

    assert UUID(each["first"][0]["node_id"]) in {UUID(node["id"]) for node in tree["nodes"]}
