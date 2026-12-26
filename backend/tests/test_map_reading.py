"""No answer tells of a curriculum that is not the caller's (plan M4 A6, R1, R2): every GET route of the app
and the search are asked by another account and by a visitor (tests/third_party.py), then curricula come in
that nobody may see - drafts, frozen ones nobody published, ones taken back -, and each answer has to be the
same as before, to the byte: no title, no number, no cell, no edition called superseded. They hang on the same
entries and works as the published ones, are later revisions and editions of these, and stand in cells of
their own; some are copies of a document with a mark in every field of its wording
(tests/published_document.py), one was never written for the map, one is for no stage and no school form
anybody knows, and all others are written by older rules: each such count is told of them too. A wording that
is locked may say what it likes, the answers stay.

The routes are the app's own list: a new one without an entry there fails here as well."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from app.core.storage import FileSystemStorage
from app.db.draft_copy import copy_document
from app.db.map_writing import write_map
from app.domain.map_rules import MAP_RULES
from tests import published_document
from tests.answer_models import SEARCH as SEARCHED
from tests.api.reading import Header, rights
from tests.api.test_documents import PUBLIC, a_conversion, an_account, url
from tests.db.l1 import add_entity, add_specification, publish
from tests.db.searched_plans import Sections, a_draft
from tests.published_document import Published, reworded
from tests.reading_routes import DOCUMENT
from tests.third_party import ANSWERS, COVERAGE, ask, walk, wide_open

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared
PAGE = "/api/v1/documents/page"
# answers that say something else each time, whoever has what
OF_THE_MOMENT = {"/metrics": "the service's counts of the requests themselves"}
HIDDEN_TITLE, HIDDEN_WORD = "Quastenflosser", "Zwergflamingo"
LIGHT: Sections = {"Optik": ["Sie beschreiben die Brechung des Lichts."], "Wärme": ["Sie messen."]}
SECRET: Sections = {f"Optik der {HIDDEN_TITLE}": [f"Sie beschreiben einen {HIDDEN_WORD} im Licht."]}
OPEN = "https://example.org/doc/physik"  # the published edition for schools
TERMS = ("Optik", "Brechung", "Licht", "Lernende", HIDDEN_TITLE, HIDDEN_WORD)
# the map of schools, whose cells the marked document, of vocational education, does not stand in
OF_SCHOOLS = [
    COVERAGE, f"{COVERAGE}?superseded=true", f"{COVERAGE}?stage=lower_secondary",
    f"{COVERAGE}?school_form=gymnasium",
    f"{COVERAGE}?stage=none&school_form=none",
    f"{PAGE}?mapped=true&sector=school", f"{PAGE}?mapped=true&sector=school&superseded=true",
    *(f"{PAGE}?mapped=true&sector=school&region={region}&subject={subject}"
      for region in ("DE-NW", "DE-BY") for subject in ("physik", "biologie", "none")),
    *(f"{path}?q={word}" for path in (PAGE, "/api/v1/works", "/api/v1/sources")
      for word in ("Physik", HIDDEN_TITLE)),
]  # fmt: skip
type Said = dict[tuple[str, str], tuple[object, ...]]


@pytest.fixture(autouse=True)
def as_many_searches_as_it_takes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.api.search.PER_MINUTE", 1000)


@pytest.fixture(autouse=True)
def the_map_of_older_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """What is written here counts as written by the rules before: else nothing shows in ``older_rules``."""
    monkeypatch.setattr("app.db.map_rules.MAP_RULES", MAP_RULES + 1)


@dataclass(frozen=True)
class Stock:
    """What is held: a published curriculum for schools whose wording is open, and the marked document,
    published and locked."""

    url: str
    locked: Published
    entry: dict[str, UUID]
    work: UUID
    open: UUID


def run[T](url: str, does: Callable[[psycopg.AsyncConnection], Awaitable[T]]) -> T:
    async def done() -> T:
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
            return await does(connection)

    return asyncio.run(done(), loop_factory=asyncio.SelectorEventLoop)


def freeze(url: str, document: UUID, iri: str, *, published: bool, written: bool = True) -> UUID:
    """The document frozen under the IRI, written for the map as a freeze writes it, and published."""
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s", (iri, document))
    if written:
        run(url, lambda opened: write_map(opened, document))
    if published:
        with psycopg.connect(url, autocommit=True) as connection:
            publish(connection, document)
    return document


def a_curriculum(
    url: str, entry: dict[str, UUID], work: UUID, sections: Sections, *, subject: str = "Physik",
    whom: str = " Gymnasium Klassen 5 bis 9", **columns: Any,
) -> UUID:  # fmt: skip
    """A draft with its curriculum: of the subject, for grades 5 to 9 of the Gymnasium or as ``whom`` says."""
    with psycopg.connect(url, autocommit=True) as connection:
        document = a_draft(connection, entry, sections, work_id=work, **columns)
        add_specification(connection, document, title=f"{subject}{whom}")
    return document


@pytest.fixture
def stock(url: str, tmp_path: Path) -> Stock:
    locked = published_document.published_document(url, FileSystemStorage(tmp_path))
    rights(url, locked.whole, "geschuetzt")
    with psycopg.connect(url, autocommit=True) as connection:
        # any subkind stands there, whatever the kind: a copy of the document takes none that does not fit
        connection.execute("ALTER TABLE statement DISABLE TRIGGER USER")
        connection.execute("UPDATE statement SET subkind_iri = NULL")
        connection.execute("ALTER TABLE statement ENABLE TRIGGER USER")
    run(url, lambda opened: write_map(opened, locked.whole.document))
    owner, _ = an_account(url, "Amt")
    entry = a_conversion(url, owner, b"\x07" * 32)
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE source SET owner_id = NULL, title = 'Physik im Register', rights_status = 'amtlich',"
            " rights_evidence = 'Impressum' WHERE id = %s",
            (entry["source"],),
        )
        work = add_entity(connection, "work")
        connection.execute("INSERT INTO work (id, title, region) VALUES (%s, 'Physik', 'DE-NW')", (work,))
    opened = a_curriculum(url, entry, work, LIGHT, title="Physik")
    freeze(url, opened, OPEN, published=True)
    return Stock(url, locked, entry, work, opened)


def add_hidden(stock: Stock) -> dict[str, UUID]:
    """What no other account may see, beside what they may; the documents by what hides them."""
    url, whole = stock.url, stock.locked.whole
    title = f"Physik der {HIDDEN_TITLE}"

    def curriculum(work: UUID = stock.work, **columns: Any) -> UUID:
        return a_curriculum(url, stock.entry, work, SECRET, **{"title": title} | columns)

    with psycopg.connect(url, autocommit=True) as connection:
        beside = add_entity(connection, "work")
        connection.execute(
            "INSERT INTO work (id, title, region) VALUES (%s, %s, 'DE-NW')", (beside, f"Werk der {title}")
        )  # known by hidden documents alone
    hidden = {
        "draft": curriculum(beside),
        "draft of a cell of its own": curriculum(regions=["DE-BY"], subject="Biologie"),
        # the edition that takes the place of the published one, and the next revision of that
        "never published": freeze(
            url, curriculum(supersedes_id=stock.open), "https://example.org/doc/neu", published=False
        ),
        "next revision": freeze(
            url, curriculum(iri=OPEN, revision=2, copy_of=stock.open), OPEN, published=False
        ),
        # told by a number alone: what was never written, and what no stage or school form is known of
        "never written for the map": freeze(
            url, curriculum(), "https://example.org/doc/ungezaehlt", published=False, written=False
        ),
        "of no known stage": freeze(
            url, curriculum(whom=""), "https://example.org/doc/ohne-stufe", published=False
        ),
        "taken back": freeze(
            url, curriculum(supersedes_id=stock.open, regions=["DE-NW", "DE-BY"]),
            "https://example.org/doc/zurueck", published=True,
        ),
        "taken back, of a cell of its own": freeze(
            url, curriculum(beside, regions=["DE-BY"], subject="Biologie"), "https://example.org/doc/allein",
            published=True,
        ),
    }  # fmt: skip
    # the marked document's later revisions: every mark of its wording is in each
    iri = "https://example.org/doc/ganz"
    second = run(url, lambda opened: copy_document(opened, whole.document))
    hidden["marked, never published"] = freeze(url, second, iri, published=False)
    third = run(url, lambda opened: copy_document(opened, second))
    hidden["marked, taken back"] = freeze(url, third, iri, published=True)
    hidden["marked, a draft"] = run(url, lambda opened: copy_document(opened, third))
    return hidden


def take_back(client: Any, url: str, documents: Iterable[UUID]) -> None:
    header = an_account(url, f"Redaktion {uuid4()}", ("redaktion",))[1]
    for document in documents:
        answer = client.delete(f"{PUBLIC}/api/v1/documents/{document}/publication", headers=header)
        assert answer.status_code == 204, answer.text


def said(client: Any, stock: Stock, callers: dict[str, Header], terms: Iterable[str] = TERMS) -> Said:
    """What each caller is answered: by every reading route, about the cells of schools, and by the search."""
    answers: Said = {}
    for who, header in callers.items():
        values = dict(stock.locked.values)
        asked = walk(client, values, header) | {
            each: ask(client, each, values, header) for each in OF_SCHOOLS
        }
        asked |= {
            each: ask(client, each, values | {"document_id": str(stock.open)}, header)
            for each in (f"{DOCUMENT}", f"{DOCUMENT}/tree", f"{DOCUMENT}/facets", f"{DOCUMENT}/kern.ttl")
        }
        for route, answer in asked.items():
            if route not in OF_THE_MOMENT:
                answers[who, route] = (answer.status, answer.heads, answer.body)
        for term in terms:
            found = client.post(f"{PUBLIC}{SEARCHED}", headers=header, json={"q": term})
            heads = [each for each in found.headers.multi_items() if each[0] != "x-request-id"]
            answers[who, f"{SEARCHED} {term}"] = (found.status_code, heads, found.json())
    return answers


def differing(before: Said, after: Said) -> list[tuple[str, str]]:
    assert before.keys() == after.keys()
    return [asked for asked, answer in before.items() if after[asked] != answer]


def callers(url: str) -> dict[str, Header]:
    return {"another account": an_account(url, "Fremd")[1], "a visitor": {}}


def test_a_hidden_document_changes_no_answer(url: str, stock: Stock, tmp_path: Path) -> None:
    who = callers(url)
    terms = (*TERMS, *(mark.text for mark in stock.locked.marks))
    with wide_open(url, tmp_path) as client:
        before = said(client, stock, who, terms)
        hidden = add_hidden(stock)
        back = [document for name, document in hidden.items() if "taken back" in name]
        shown = said(client, stock, who)
        take_back(client, url, back)
        after = said(client, stock, who, terms)

        assert differing(before, after) == []

        # nor is one there for who asks for it by its id
        strange = dict(stock.locked.values)
        for asked in (each for each in ANSWERS if "document_id" in each):
            nothing = ask(client, asked, strange | {"document_id": str(uuid4())}, who["another account"])
            for name, document in hidden.items():
                answer = ask(client, asked, strange | {"document_id": str(document)}, who["another account"])
                assert (answer.status, answer.heads, answer.body) == (
                    nothing.status, nothing.heads, nothing.body
                ), (name, asked)  # fmt: skip

    # and what was taken back had been told while it was published: the comparison sees what it looks for
    changed = {route for caller, route in differing({key: before[key] for key in shown}, shown)
               if caller == "another account"}  # fmt: skip
    assert changed >= {
        COVERAGE, PAGE, "/api/v1/documents", "/api/v1/works", f"{PAGE}?mapped=true&region&superseded=true",
        f"{PAGE}?mapped=true&sector=school&region=DE-BY&subject=biologie", f"{SEARCHED} {HIDDEN_WORD}",
        f"{SEARCHED} Optik",
    }  # fmt: skip


def test_a_withdrawn_document_leaves_every_number(url: str, stock: Stock, tmp_path: Path) -> None:
    """Each kind of it by itself: with all of them at once one could hide what another leaves."""
    who = callers(url)
    asked: list[tuple[str, dict[str, Any]]] = [
        ("alone in its cell", {"regions": ["DE-BY"], "subject": "Biologie"}),
        ("beside another in its cell", {}),
        ("in the place of another", {"supersedes_id": stock.open}),
        ("the next revision of another", {"iri": OPEN, "revision": 2, "copy_of": stock.open}),
    ]
    with wide_open(url, tmp_path) as client:
        before = said(client, stock, who)
        for name, columns in asked:
            draft = a_curriculum(url, stock.entry, stock.work, SECRET, title=HIDDEN_TITLE, **columns)
            document = freeze(
                url, draft, columns.get("iri", f"https://example.org/doc/{uuid4()}"), published=True
            )
            assert ("another account", COVERAGE) in differing(before, said(client, stock, who)) or (
                "revision" in columns  # as many as before, another title
            ), name
            take_back(client, url, [document])
            assert differing(before, said(client, stock, who)) == [], name


def test_a_locked_wording_changes_no_answer(
    url: str, stock: Stock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever it says, and however much: no number either tells one wording from another."""
    who = callers(url)
    with wide_open(url, tmp_path) as client:
        first = [mark.text for mark in stock.locked.marks if mark.column != "source_file"]
        with monkeypatch.context() as other:
            other.setattr(published_document, "MARK", "Brechung und Lichtstrahl, Andere")
            second = [mark.text for mark in reworded(url, stock.locked)]
        after = said(client, stock, who, (*TERMS, *first, *second))
        assert [mark.text for mark in reworded(url, stock.locked)] == first
        before = said(client, stock, who, (*TERMS, *first, *second))

    assert not set(first) & set(second)
    assert differing(before, after) == []
