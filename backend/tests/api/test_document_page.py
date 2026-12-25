"""The curricula an account may read, page by page (app/api/document_page.py; plan M4v A4): searched and
filtered among what the caller reads alone, so that no number, order or empty answer tells of the rest."""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db.document_page import _PAGE
from app.db.source_queries import Reader, like_pattern
from app.db.works import _WORKS
from tests.api.interpreted import editor, stranger
from tests.api.test_documents import a_conversion, an_account, client, url
from tests.db.l1 import CV, add_document, frozen_document, publish

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url"]  # the fixtures, shared

type Header = dict[str, str]
PAGE = "/api/v1/documents/page"


class Shelf:
    """Documents of one account and entry, each made a minute after the one before."""

    def __init__(self, url: str, name: str = "Lehrkraft", digest: bytes = b"\x01" * 32) -> None:
        self.url = url
        self.owner, self.header = an_account(url, name)
        self.made = a_conversion(url, self.owner, digest)

    def add(self, *, shown: bool = False, work: str | None = None, **columns: Any) -> str:
        with psycopg.connect(self.url, autocommit=True) as connection:
            if work is not None:
                columns["work_id"] = a_work(connection, work)
            document = (frozen_document if shown else add_document)(connection, self.made, **columns)
            if shown:
                publish(connection, document)
        return str(document)


def a_work(connection: psycopg.Connection, title: str) -> UUID:
    made = uuid4()
    connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'work')", (made,))
    connection.execute(
        "INSERT INTO work (id, title, region, short_title) VALUES (%s, %s, 'DE', 'lp')", (made, title)
    )
    return made


@pytest.fixture
def shelf(url: str) -> Shelf:
    return Shelf(url)


def asked(client: TestClient, header: Header, **params: Any) -> tuple[list[str], int]:
    answer = client.get(PAGE, headers=header, params=params)
    assert answer.status_code == 200, answer.text
    return [entry["id"] for entry in answer.json()["entries"]], answer.json()["total"]


def test_the_page_and_a_document_are_each_their_own_route(client: TestClient, shelf: Shelf) -> None:
    document = shelf.add(title="Lehrplan Physik")

    page = client.get(PAGE, headers=shelf.header)
    one = client.get(f"/api/v1/documents/{document}", headers=shelf.header)

    assert (page.status_code, one.status_code) == (200, 200), page.text
    assert page.json() == {"entries": [one.json()], "total": 1, "limit": 50, "offset": 0}
    assert client.get(PAGE).status_code == 401


def test_the_page_counts_what_the_caller_may_read(
    client: TestClient, shelf: Shelf, editor: Header, stranger: Header
) -> None:
    shown = shelf.add(shown=True, title="Physik offen", regions=["DE-NW"])
    # what only the owner and the editors read, and what the filters below match in it alone
    hidden = shelf.add(
        title="Geheimplan", issuer="Geheimamt", work="Geheimwerk", regions=["DE-BY"],
        sector_iri=CV + "sec_vocational",
    )  # fmt: skip

    assert asked(client, stranger) == ([shown], 1)
    matching: list[dict[str, Any]] = [
        {"q": "Geheimplan"}, {"q": "Geheimamt"}, {"q": "Geheimwerk"}, {"region": "DE-BY"},
        {"sector": "vocational"}, {"published": False}, {"offset": 1},
    ]  # fmt: skip
    for params in matching:
        nothing = client.get(PAGE, headers=stranger, params=params)
        assert nothing.json()["entries"] == [], params
        assert nothing.json()["total"] == (1 if "offset" in params else 0), params
        if "offset" not in params:
            for header in (shelf.header, editor):
                assert asked(client, header, **params) == ([hidden], 1), params
    # one there is and one there is not are answered alike
    assert (
        client.get(PAGE, headers=stranger, params={"region": "DE-BY"}).json()
        == client.get(PAGE, headers=stranger, params={"region": "ZZ"}).json()
    )
    assert asked(client, editor) == asked(client, shelf.header) == ([hidden, shown], 2)


def test_the_search_finds_title_issuer_and_work_as_written(client: TestClient, shelf: Shelf) -> None:
    titled = shelf.add(title="Lehrplan 100% Physik")
    issued = shelf.add(title="Lehrplan 100 Chemie", issuer="Ministerium_Nord")
    of_work = shelf.add(work="Bildungsplan\\Sport")
    bare = shelf.add()

    found = {
        "physik": [titled], "ministerium": [issued], "SPORT": [of_work], "Lehrplan 100": [issued, titled],
        # the signs of a pattern are signs
        "100%": [titled], "%": [titled], "_": [issued], "\\": [of_work], "L_hrplan": [],
        "Lehrplan%Physik": [],
        # spaces around it, and nothing but such, ask for nothing
        "  Physik ": [titled], "   ": [bare, of_work, issued, titled], "": [bare, of_work, issued, titled],
        "\u200b": [bare, of_work, issued, titled],
        # nor does a sign the database keeps no text with
        "Phy\x00sik": [titled],
    }  # fmt: skip
    for q, documents in found.items():
        assert asked(client, shelf.header, q=q) == (documents, len(documents)), q


# as a file's text gives them: decomposed, a word parted by a soft hyphen, spaces that do not break, a zero
# width space, a line's end
SPELT = {
    "Pru\u0308fung": "Prüfung", "Lehr\u00adplan": "Lehrplan", "Klasse\u00a05": "Klasse 5",
    "Klasse\u202f6": "Klasse 6", "Bildungs\u200bplan": "Bildungsplan", "Teil\nzwei": "Teil zwei",
    "Ra\u00ad\u0308ume": "Räume",
    "U\u0308ber\u00adblick\u00a07": "Überblick 7",
}  # fmt: skip


@pytest.mark.parametrize("column", ["title", "issuer", "work"])
def test_the_search_finds_a_word_however_it_is_spelt(client: TestClient, shelf: Shelf, column: str) -> None:
    for kept, typed in SPELT.items():
        document = shelf.add(shown=False, **{column: f"X {kept} Y"})

        for q in (kept, typed, typed.upper(), f"X {typed} Y"):
            assert asked(client, shelf.header, q=q) == ([document], 1), (kept, q)
    # what is dropped of a title parts no words that a space parts
    assert asked(client, shelf.header, q="Klasse5") == ([], 0)
    # and it is told as it is kept
    if column != "work":
        [entry] = client.get(PAGE, headers=shelf.header, params={"q": "Prüfung"}).json()["entries"]
        assert entry[column] == "X Pru\u0308fung Y"


@pytest.mark.parametrize(
    "params",
    [{"q": "a" * 201}, {"limit": 0}, {"limit": 201}, {"offset": -1}, {"offset": 1_000_001},
     {"region": "DE-NW%"}, {"sector": "a b"}, {"published": "vielleicht"}],
    ids=lambda params: next(iter(params)),
)  # fmt: skip
def test_what_is_no_question_is_refused(client: TestClient, shelf: Shelf, params: dict[str, Any]) -> None:
    answer = client.get(PAGE, headers=shelf.header, params=params)

    assert (answer.status_code, answer.json()["code"]) == (422, "validation_failed")
    [error] = answer.json()["details"]["errors"]
    assert error["loc"] == ["query", next(iter(params))]


def test_the_filters_narrow_together(client: TestClient, shelf: Shelf) -> None:
    school = shelf.add(shown=True, title="Physik", regions=["DE-NW", "DE-HE"])
    trade = shelf.add(title="Physik", regions=["DE-NW"], sector_iri=CV + "sec_vocational")

    for params, documents in (
        ({"region": "DE-NW"}, [trade, school]), ({"region": "DE-HE"}, [school]), ({"region": "DE"}, []),
        ({"sector": "school"}, [school]), ({"sector": "vocational"}, [trade]), ({"sector": "nichts"}, []),
        ({"published": True}, [school]), ({"published": False}, [trade]),
        ({"q": "Physik", "region": "DE-NW", "sector": "vocational", "published": False}, [trade]),
        ({"q": "Physik", "region": "DE-HE", "sector": "vocational"}, []),
    ):  # fmt: skip
        assert asked(client, shelf.header, **params) == (documents, len(documents)), params


def test_the_pages_hold_each_document_once_the_newest_first(client: TestClient, shelf: Shelf) -> None:
    documents = [shelf.add() for _ in range(5)]
    with psycopg.connect(shelf.url, autocommit=True) as connection:
        # all of one moment but one, the oldest by its id made the newest: the id decides among equals
        connection.execute("UPDATE document SET created_at = '2026-01-01T00:00:00Z'")
        connection.execute(
            "UPDATE document SET created_at = '2026-01-02T00:00:00Z' WHERE id = %s", (documents[0],)
        )
    ordered = [documents[0], *sorted(documents[1:], reverse=True)]

    pages = [asked(client, shelf.header, limit=2, offset=offset) for offset in (0, 2, 4, 6)]

    assert [page for page, _ in pages] == [ordered[:2], ordered[2:4], ordered[4:], []]
    assert {total for _, total in pages} == {5}


def test_a_row_of_the_page_is_told_as_the_document_is(
    client: TestClient, shelf: Shelf, stranger: Header
) -> None:
    shown = shelf.add(shown=True, title="Physik", work="Lehrplan Physik")
    with psycopg.connect(shelf.url, autocommit=True) as connection:
        connection.execute("UPDATE source SET url = 'https://example.org/plan.pdf?key=geheim'")

    for header in (shelf.header, stranger):
        [entry] = client.get(PAGE, headers=header).json()["entries"]
        assert entry == client.get(f"/api/v1/documents/{shown}", headers=header).json()
    assert (entry["may_edit"], entry["wording"], entry["origin_url"]) == (False, "hidden", None)
    assert entry["published_at"] is not None


@pytest.mark.parametrize(("query", "part"), [(_PAGE, "readable"), (_WORKS, "theirs")], ids=["page", "works"])
def test_what_the_caller_reads_is_held_before_it_is_searched(query: str, part: str) -> None:
    # the planner may otherwise put the search into the look for it; on few rows it happens not to
    assert query.split("(")[0].split() == ["WITH", part, "AS", "MATERIALIZED"]


@pytest.mark.parametrize("query", [_PAGE, _WORKS], ids=["page", "works"])
def test_no_word_is_looked_for_in_what_the_caller_may_not_read(shelf: Shelf, query: str) -> None:
    # else the time of a search would tell of them: the words are asked of what was found theirs, no table
    shelf.add(title="Geheimplan", work="Geheimwerk")
    params = Reader(uuid4(), sees_all=False).binds() | {
        "pattern": like_pattern("geheim"), "region": None, "sector": None, "sectors": "", "published": None,
        "limit": 50, "offset": 0,
    }  # fmt: skip
    with psycopg.connect(shelf.url) as connection:
        row = connection.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {query}", params).fetchone()
    assert row is not None
    looking, waiting = [], [row[0][0]["Plan"]]
    while waiting:
        node = waiting.pop()
        waiting += node.get("Plans", [])
        if any("~~*" in str(said) for name, said in node.items() if name != "Plans"):
            looking.append((node.get("Relation Name"), node.get("Rows Removed by Filter", 0)
                            + node.get("Rows Removed by Join Filter", 0)))  # fmt: skip

    assert looking == [(None, 0)]


def test_more_than_a_hundred_of_one_entry_are_listed_whole(
    client: TestClient, shelf: Shelf, url: str, stranger: Header
) -> None:
    documents = [shelf.add() for _ in range(101)] + [shelf.add(shown=True)]
    elsewhere = Shelf(url, "Andere", b"\x02" * 32).add(shown=True)

    of_entry = client.get(
        "/api/v1/documents", headers=shelf.header, params={"source_id": str(shelf.made["source"])}
    )
    whatever = client.get("/api/v1/documents", headers=shelf.header)
    others, all_others = (
        client.get("/api/v1/documents", headers=stranger, params=params).json()
        for params in ({"source_id": str(shelf.made["source"])}, {})
    )

    assert [entry["id"] for entry in of_entry.json()] == documents[::-1]
    assert len(whatever.json()) == 100  # as before, for the pages still open
    # whole for who reads it: to others the published one alone, no hint of the rest
    assert [entry["id"] for entry in others] == documents[-1:]
    assert [entry["id"] for entry in all_others] == [elsewhere, documents[-1]]


def test_the_list_without_a_filter_is_told_to_be_on_its_way_out(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    assert paths["/api/v1/documents"]["get"]["deprecated"] is True
    assert PAGE in paths["/api/v1/documents"]["get"]["description"]
    assert "deprecated" not in paths[PAGE]["get"]
