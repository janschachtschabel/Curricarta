"""No reading route tells a third party a wording that is not cleared (plan M4v A6): every GET route of the
app, asked as an account that has no part in the document and as a visitor, about a published document with a
mark in every field of its wording, the service set as open as it can be. The routes are the app's own list:
one without an entry in ``ASKED`` fails, as does a parameter nobody asks with. What each has to answer is said
there too - else a refusal would prove as much as an answer -, and the same walk over an official wording
finds every mark."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.internal import INTERNAL_PATHS
from app.core.storage import FileSystemStorage
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED
from tests.answer_models import text_fields, told
from tests.api.reading import HIDDEN_WORDS, Header, opened, rights
from tests.api.test_documents import PUBLIC, an_account, url
from tests.db.concept_rows import add_concept
from tests.db.l1 import add_entity
from tests.filled_document import FROZEN, UNTOLD
from tests.reading_routes import (
    DOCUMENT,
    INTERNAL,
    MARK,
    Published,
    everything,
    published_document,
    query_parameters,
    reading_routes,
    until_ready,
)
from tests.wording_fields import WORDING

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared
KERN, CONCEPTS = f"{DOCUMENT}/kern.ttl", f"{DOCUMENT}/concepts.ttl"
STATEMENT = f"{DOCUMENT}/interpretation/statements/{{statement_id}}"
NODE = f"{DOCUMENT}/interpretation/nodes/{{node_id}}"
SOURCE = "/api/v1/sources/{source_id}"
REGISTER = "/api/v1/sources?status&provenance&country&q=Ganz&candidates=false"
LIST = "/api/v1/documents/page?q=Ganz&region&sector&published=true"
SEARCH = "/api/v1/concepts?q&concept_class=content"
NO_TOKEN = "401 unauthorized"  # noqa: S105 - an answer
# what another account and a visitor are answered, and by which routes: "closed | open", where the rights of
# the entry decide it. A name after "?" is a parameter of the query, asked with its value or the one given
ASKED: dict[tuple[str, str], list[str]] = {
    ("200", "200"): ["/openapi.json", *sorted(INTERNAL_PATHS), "/api/v1/info"],
    ("200", NO_TOKEN): [
        "/api/v1/me", "/api/v1/me/usage", "/api/v1/profiles/{sector}/form",
        "/api/v1/sources", REGISTER, SOURCE,
        "/api/v1/documents/page", LIST, "/api/v1/documents", "/api/v1/documents?source_id",
        "/api/v1/documents?work_id", "/api/v1/works", "/api/v1/works?q=Werk",
        DOCUMENT, f"{DOCUMENT}/tree", f"{DOCUMENT}/specifications", f"{DOCUMENT}/assessments",
        f"{DOCUMENT}/rules", f"{DOCUMENT}/occupations", STATEMENT, NODE,
        "/api/v1/concepts?q", SEARCH, "/api/v1/concepts/{concept_id}",
    ],
    ("403 wording_hidden | 200", NO_TOKEN): [KERN, CONCEPTS, f"{DOCUMENT}/blocks?page"],
    ("403 file_hidden | 200", f"{NO_TOKEN} | 200"): [
        f"{SOURCE}/file", f"{SOURCE}/conversion", f"{SOURCE}/conversion?engine=pdfplumber",
        f"{SOURCE}/conversion/blocks?page", f"{SOURCE}/conversion/blocks?page&engine=pdfplumber",
    ],
    ("403 not_yours_to_edit", NO_TOKEN): [
        f"{DOCUMENT}/export.ttl", f"{DOCUMENT}/runs", f"{DOCUMENT}/units", f"{DOCUMENT}/findings",
        f"{DOCUMENT}/interpretation", f"{DOCUMENT}/interpretation/next?kind",
        "/api/v1/concepts?q&document_id",
    ],
    ("403 not_editor", NO_TOKEN): [
        f"{DOCUMENT}/occupations/open", "/api/v1/occupations?q",
        "/api/v1/concepts/review?concept_class=content", "/api/v1/concepts/{concept_id}/alignments",
        "/api/v1/alignments/run", "/api/v1/alignments/counts", "/api/v1/alignments/review?system",
        "/api/v1/authority/{system}?q&kind=item",
        "/api/v1/lexicon/review", "/api/v1/lexicon/terms",
        "/api/v1/batches", "/api/v1/batches/{batch_id}?state=waiting",
    ],
    ("403 forbidden", NO_TOKEN): [
        "/api/v1/accounts", "/api/v1/accounts/{account_id}", "/api/v1/accounts/{account_id}/keys",
        "/api/v1/mem/plans?region&land=x&subject=x&title=x",
    ],
    ("404 not_found", NO_TOKEN): ["/api/v1/jobs/{job_id}"],
}  # fmt: skip
ANSWERS = {asked: answers for answers, each in ASKED.items() for asked in each}
# parameters that only cut an answer short or say where it goes on
CUTTING = {"limit", "offset", "after", "direction"}
# what an answer about the document names, so that it is none about nothing: a row of it
NAMES = {
    "/api/v1/sources": "source", REGISTER: "source", SOURCE: "source",
    "/api/v1/documents/page": "document", LIST: "document", "/api/v1/documents": "document",
    "/api/v1/documents?source_id": "document", "/api/v1/documents?work_id": "document",
    "/api/v1/works": "work", "/api/v1/works?q=Werk": "work", DOCUMENT: "document",
    f"{DOCUMENT}/tree": "statement open", f"{DOCUMENT}/specifications": "specification",
    f"{DOCUMENT}/assessments": "assessment part", f"{DOCUMENT}/rules": "rule open",
    f"{DOCUMENT}/occupations": "occupation link", STATEMENT: "decomposition", NODE: "link of the node",
    "/api/v1/concepts?q": "concept", SEARCH: "concept", "/api/v1/concepts/{concept_id}": "concept",
}  # fmt: skip
OF_NO_DOCUMENT = {
    "/openapi.json", *INTERNAL_PATHS, "/api/v1/info", "/api/v1/me", "/api/v1/me/usage",
    "/api/v1/profiles/{sector}/form",
}  # fmt: skip
# the searches, and their answers where nothing fits
NOTHING_FOUND: dict[str, Any] = {
    "/api/v1/sources?q": {"entries": [], "total": 0, "limit": 50, "offset": 0},
    "/api/v1/documents/page?q": {"entries": [], "total": 0, "limit": 50, "offset": 0},
    "/api/v1/works?q": {"works": [], "truncated": False},
    "/api/v1/concepts?q": [],
}
# where each column's marks are told once the wording is official
PAGES = {
    "statement": f"{DOCUMENT}/tree", "anchor": f"{DOCUMENT}/tree", "frame_part": f"{DOCUMENT}/rules",
    "assessment": f"{DOCUMENT}/assessments", "specification": f"{DOCUMENT}/specifications",
    "applicability_context": f"{DOCUMENT}/specifications", "decomposition": STATEMENT,
    "concept_link": STATEMENT, "occupation_link": f"{DOCUMENT}/occupations",
    "document_block": f"{DOCUMENT}/blocks?page", "source_file": f"{SOURCE}/file",
}  # fmt: skip
CONTENT = {"statement", "anchor", "frame_part", "assessment", "applicability_context"}
# of the content's columns those the core has no property for
NOT_IN_THE_FILE = {"applicability_context.institution_text", "applicability_context.target_group_text"}


@dataclass(frozen=True)
class Answer:
    status: str  # with the code of a refusal
    said: str  # the headers and the body as they were sent
    body: Any


def ask(client: Any, asked: str, values: dict[str, str], header: Header) -> Answer:
    path, _, query = asked.partition("?")
    pairs = [each.partition("=") for each in query.split("&") if each]
    answer = client.get(
        (INTERNAL if path in INTERNAL_PATHS else PUBLIC) + path.format_map(values),
        headers=header,
        params={name: value if given else values[name] for name, given, value in pairs},
    )
    is_json = answer.headers.get("content-type", "").startswith("application/json")
    body = answer.json() if is_json else answer.text
    refused = "" if answer.status_code == 200 else f" {body['code']}"
    heads = "\n".join(f"{name}: {value}" for name, value in answer.headers.multi_items())
    return Answer(f"{answer.status_code}{refused}", f"{heads}\n\n{answer.text}", body)


def walk(client: Any, values: dict[str, str], header: Header) -> dict[str, Answer]:
    """What the caller is answered by every route, held to be every one, with every parameter."""
    routes = dict(reading_routes(client.app))
    listed: dict[str, set[str]] = {}
    for asked in ANSWERS:
        path, _, query = asked.partition("?")
        listed.setdefault(path, set()).update(each.partition("=")[0] for each in query.split("&") if each)
    assert listed.keys() == routes.keys(), "each reading route has its answers in ASKED, and no other"
    for path, declared in query_parameters(client.app).items():
        assert set(declared) - CUTTING == listed[path] - CUTTING, f"{path}: asked with each of its parameters"
    return {asked: ask(client, asked, values, header) for asked in ANSWERS}


def expected(who: int, *, cleared: bool) -> dict[str, str]:
    """The status and code of each answer to another account (0) or a visitor (1)."""
    return {asked: answers[who].split(" | ")[-1 if cleared else 0] for asked, answers in ANSWERS.items()}


def statuses(answers: dict[str, Answer]) -> dict[str, str]:
    return {asked: answer.status for asked, answer in answers.items()}


@contextmanager
def wide_open(url: str, store: Path) -> Iterator[TestClient]:
    """A service that hides nothing by its settings: what is hidden is so by the rights of the entry."""
    with opened(
        url, store, third_party_markdown="public", third_party_verbatim="full", public_access="search",
        exports_per_minute=1000,
    ) as client:  # fmt: skip
        until_ready(client)
        yield client


def names_its_row(made: Published, answers: dict[str, Answer]) -> None:
    """Each answer to another account is about the document, or of a route that is about none."""
    rows = {name: row for row, name in made.whole.named().items()}
    told_of = {asked for asked, answer in answers.items() if answer.status == "200"}
    closed = {asked for asked, status in expected(0, cleared=False).items() if status == "200"}
    assert closed <= told_of and closed == NAMES.keys() | OF_NO_DOCUMENT
    assert [asked for asked, name in NAMES.items() if rows[name] not in answers[asked].said] == []


@pytest.mark.parametrize("status", ["unklar", "geschuetzt"])
def test_no_reading_route_tells_a_third_party_a_hidden_wording(url: str, tmp_path: Path, status: str) -> None:
    made = published_document(url, FileSystemStorage(tmp_path))
    values, stranger = dict(made.values), an_account(url, "Fremd")[1]
    with wide_open(url, tmp_path) as client:
        # what was told while the wording was cleared lies in the store and is not given out from there
        rights(url, made.whole, "amtlich")
        assert MARK in ask(client, KERN, values, stranger).said
        rights(url, made.whole, status)

        answers = [walk(client, values, header) for header in (stranger, {})]
        # nor does a search by its words say that they are there
        asked_for = values | {"q": next(m.text for m in made.marks if m.column == "statement.verbatim")}
        found = {asked: ask(client, asked, asked_for, stranger).body for asked in NOTHING_FOUND}

    assert found == NOTHING_FOUND
    # by its beginning too: a wording cut short is one
    words = [MARK, UNTOLD, *HIDDEN_WORDS, *(mark.text for mark in made.marks)]
    for who, given in enumerate(answers):
        found_in = {asked: [word for word in words if word in answer.said] for asked, answer in given.items()}
        assert {asked: found for asked, found in found_in.items() if found} == {}
        assert statuses(given) == expected(who, cleared=False)
    names_its_row(made, answers[0])


def test_an_official_wording_is_told(url: str, tmp_path: Path) -> None:
    """The walk above finds what there is to find: every mark is told, each on its route."""
    made = published_document(url, FileSystemStorage(tmp_path))
    rights(url, made.whole, "amtlich")
    stranger = an_account(url, "Fremd")[1]
    with wide_open(url, tmp_path) as client:
        others, visitors = (walk(client, dict(made.values), header) for header in (stranger, {}))
        app: Any = client.app

    assert statuses(others) == expected(0, cleared=True)
    assert statuses(visitors) == expected(1, cleared=True)
    names_its_row(made, others)

    # a mark in every column of the wording, on a confirmed row and on a proposed one where the row has a
    # status, and what is told of the interpretation on a confirmed one
    marked = {".".join(mark.column.split(".")[:2]) for mark in made.marks}
    assert marked == {name for name in WORDING if name.islower()} | {"source_file"}
    for column in marked:
        on = {mark.status for mark in made.marks if mark.column.startswith(column) and mark.told}
        if column.partition(".")[0] in CONTENT:
            assert on == {CONFIRMED, PROPOSED}, column

    for mark in made.marks:
        table = mark.column.partition(".")[0]
        page = NODE if mark.row == "link of the node" else PAGES.get(table, KERN)
        files = {KERN: table in {*CONTENT, "specification"} and mark.column not in NOT_IN_THE_FILE,
                 CONCEPTS: table == "decomposition"}  # fmt: skip
        if mark.told:
            assert mark.text in others[page].said, (mark, page)
            assert [
                path for path, holds in files.items() if holds and mark.text not in others[path].said
            ] == [], mark
        else:
            assert [asked for asked, answer in others.items() if mark.text in answer.said] == [], mark
    for asked, answer in others.items():
        assert [word for word in (UNTOLD, *HIDDEN_WORDS) if word in answer.said] == [], asked
    # a visitor reads the entry's own content alone
    assert {asked for asked, answer in visitors.items() if MARK in answer.said} == {
        f"{SOURCE}/file", f"{SOURCE}/conversion/blocks?page",
        f"{SOURCE}/conversion/blocks?page&engine=pdfplumber",
    }  # fmt: skip

    # and in every field of the answers that is wording
    found = set()
    for asked in {*PAGES.values(), NODE} - {f"{SOURCE}/file"}:
        for field, values in told(app, asked.partition("?")[0], others[asked].body).items():
            if any(mark.text in str(values) for mark in made.marks):
                found.add(field)
    assert sorted(WORDING & text_fields(app) - found) == []


def test_an_import_from_mem_leaves_no_trace_for_others(url: str, tmp_path: Path) -> None:
    """It cannot be published: every answer is the same, word for word, as once it is gone."""
    values = everything(url, FileSystemStorage(tmp_path))
    with psycopg.connect(url, autocommit=True) as connection:
        document, work = values["document_id"], add_entity(connection, "work")
        connection.execute(
            "INSERT INTO work (id, title, region, short_title, owner_id)"
            " VALUES (%s, 'Strom im Werk', 'DE', 'strom', %s)", (work, values["account_id"]),
        )  # fmt: skip
        connection.execute("ALTER TABLE document DISABLE TRIGGER USER")  # frozen
        connection.execute("UPDATE document SET work_id = %s WHERE id = %s", (work, document))
        connection.execute("ALTER TABLE document ENABLE TRIGGER USER")
        proposed = add_concept(connection, UUID(document), "Stromkreis")
    values |= {
        "work_id": str(work), "region": "DE-NW", "country": "DE-NW", "status": "acquired",
        "provenance": "upload", "system": "wikidata",
    }  # fmt: skip
    editors, stranger = (an_account(url, *who)[1] for who in (("Redaktion", ("redaktion",)), ("Fremd",)))

    with wide_open(url, tmp_path) as client:
        # it is there, and those who may find it do
        for asked, row in (("/api/v1/documents/page", document), ("/api/v1/works", str(work)),
                           ("/api/v1/sources", values["source_id"]),
                           ("/api/v1/concepts?q&document_id", str(proposed))):  # fmt: skip
            assert row in ask(client, asked, values, editors).said, asked
        before = [walk(client, values, header) for header in (stranger, {})]
        gone(url, values)
        after = [walk(client, values, header) for header in (stranger, {})]

    of_the_import = {asked for asked in ANSWERS if "document_id" in asked or "{source_id}" in asked}
    for who, (given, later) in enumerate(zip(before, after, strict=True)):
        answers = expected(who, cleared=False)
        if who == 0:
            answers |= {asked: "404 no_document" if "document_id" in asked else "404 not_found"
                        for asked in of_the_import - {f"{DOCUMENT}/occupations/open"}}  # fmt: skip
        assert statuses(given) == answers
        for asked, answer in given.items():
            if asked not in INTERNAL_PATHS:  # /metrics counts the requests of this very walk
                assert answer.body == later[asked].body, asked


def gone(url: str, values: dict[str, str]) -> None:
    """The import and all that came with it taken out of the database."""
    with psycopg.connect(url, autocommit=True) as connection:
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        connection.execute("DELETE FROM concept WHERE home_document_id = %s", (values["document_id"],))
        for table, row in (("document", "document_id"), ("source", "source_id"), ("work", "work_id"),
                           ("job", "job_id")):  # fmt: skip
            deleted = connection.execute(f"DELETE FROM {table} WHERE id = %s", (values[row],))  # noqa: S608
            assert deleted.rowcount == 1, table
