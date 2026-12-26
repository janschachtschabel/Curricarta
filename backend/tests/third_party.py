"""What a third party is answered by each reading route of the app - an account that has no part in the
document and a visitor -, and how it is asked: what tests/test_third_party_reading.py and
tests/test_third_party_import.py walk with (plan M4v A6). The routes are the app's own list: one without an
entry in ``ASKED`` fails, as does a parameter nobody asks with. The reading routes, each answer to a GET:
what a route that changes something refuses a third party with is not asked here."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.api.internal import INTERNAL_PATHS
from tests.answer_models import SEARCH as SEARCHED
from tests.api.reading import Header, opened
from tests.api.test_documents import PUBLIC
from tests.published_document import Mark, Published
from tests.reading_routes import DOCUMENT, INTERNAL, query_parameters, reading_routes, until_ready

KERN, CONCEPTS = f"{DOCUMENT}/kern.ttl", f"{DOCUMENT}/concepts.ttl"
STATEMENT = f"{DOCUMENT}/interpretation/statements/{{statement_id}}"
NODE = f"{DOCUMENT}/interpretation/nodes/{{node_id}}"
SOURCE = "/api/v1/sources/{source_id}"
REGISTER = "/api/v1/sources?status&provenance&country&q={title}&candidates=false"
LIST = "/api/v1/documents/page?q={title}&region&sector"
PUBLISHED, DRAFTS = (f"/api/v1/documents/page?published={each}" for each in ("true", "false"))
SETTLING = "/api/v1/documents/settling"
SETTLING_ONE = f"{SETTLING}?region&sector&state=ready&proposals=false&document={{document_id}}"
# a cell of the map with its list and what the register knows of it: the document is on the map, its entry
# in the register where it is of no account
COVERAGE, KNOWN = "/api/v1/coverage", "/api/v1/coverage/register"
FILTERED = "sector&stage=none&school_form=none"
CELL = f"{COVERAGE}?{FILTERED}&superseded=true"
MAPPED = "/api/v1/documents/page?mapped=true&region&superseded=true"
BEHIND = f"/api/v1/documents/page?mapped=true&subject=none&{FILTERED}"
KNOWN_OF = f"{KNOWN}?region&subject=none&{FILTERED}"
SEARCH = "/api/v1/concepts?q&concept_class=content"
NO_TOKEN = "401 unauthorized"  # noqa: S105 - an answer
# what another account and a visitor are answered, and by which routes: "closed | open", where the rights of
# the entry decide it. A name after "?" is a parameter of the query, asked with its value or the one given
ASKED: dict[tuple[str, str], list[str]] = {
    ("200", "200"): ["/openapi.json", *sorted(INTERNAL_PATHS), "/api/v1/info"],
    ("200", NO_TOKEN): [
        "/api/v1/me", "/api/v1/me/usage", "/api/v1/profiles/{sector}/form",
        "/api/v1/sources", REGISTER, SOURCE,
        "/api/v1/documents/page", LIST, PUBLISHED, DRAFTS, "/api/v1/documents",
        MAPPED, BEHIND, COVERAGE, CELL, KNOWN, KNOWN_OF, f"{DOCUMENT}/facets",
        "/api/v1/documents?source_id", "/api/v1/documents?work_id", "/api/v1/works", "/api/v1/works?q=Werk",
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
        "/api/v1/lexicon/review", "/api/v1/lexicon/terms", SETTLING, SETTLING_ONE,
        # what sources are read together, and what for: the editors' work and the payer's money
        "/api/v1/batches", "/api/v1/batches/{batch_id}?state=waiting",
    ],
    ("403 forbidden", NO_TOKEN): [
        "/api/v1/accounts", "/api/v1/accounts/{account_id}", "/api/v1/accounts/{account_id}/keys",
        "/api/v1/mem/plans?region&land=x&subject=x&title=x",
    ],
    ("404 not_found", NO_TOKEN): ["/api/v1/jobs/{job_id}"],
}  # fmt: skip
ANSWERS = {asked: answers for answers, each in ASKED.items() for asked in each}
# parameters that only cut an answer short or say where it goes on, by the routes that have them
CUTTING = {
    **dict.fromkeys(("/api/v1/accounts", "/api/v1/sources", "/api/v1/mem/plans", "/api/v1/documents/page",
                     "/api/v1/batches", "/api/v1/batches/{batch_id}", SETTLING, KNOWN),
                    frozenset({"limit", "offset"})),
    **dict.fromkeys(("/api/v1/works", "/api/v1/concepts"), frozenset({"limit"})),
    **dict.fromkeys(("/api/v1/concepts/review", "/api/v1/alignments/review"), frozenset({"after", "limit"})),
    f"{DOCUMENT}/interpretation/next": frozenset({"after", "direction"}),
}  # fmt: skip
# what an answer about the document names, so that it is none about nothing: a row of it
NAMES = {
    "/api/v1/sources": "source", REGISTER: "source", SOURCE: "source",
    "/api/v1/documents/page": "document", LIST: "document", PUBLISHED: "document",
    MAPPED: "document", BEHIND: "document", f"{DOCUMENT}/facets": "specification",
    "/api/v1/documents": "document",
    "/api/v1/documents?source_id": "document", "/api/v1/documents?work_id": "document",
    "/api/v1/works": "work", "/api/v1/works?q=Werk": "work", DOCUMENT: "document",
    f"{DOCUMENT}/tree": "statement open", f"{DOCUMENT}/specifications": "specification",
    f"{DOCUMENT}/assessments": "assessment part", f"{DOCUMENT}/rules": "rule open",
    f"{DOCUMENT}/occupations": "occupation link", STATEMENT: "decomposition", NODE: "link of the node",
    "/api/v1/concepts?q": "concept", SEARCH: "concept", "/api/v1/concepts/{concept_id}": "concept",
}  # fmt: skip
# the routes that answer another account and name no row of it, each with the reason
OF_NO_DOCUMENT = {
    "/openapi.json": "the description of the API, the same whatever the database holds",
    "/health": "that the process is there",
    "/ready": "whether the database and the store answer",
    "/metrics": "counts and times of the service, on the internal port alone",
    "/api/v1/info": "the service's name and version, and what is switched on",
    "/api/v1/me": "the caller's own account",
    "/api/v1/me/usage": "the caller's own usage",
    "/api/v1/profiles/{sector}/form": "the fields of a sector's form, from the vocabularies",
    COVERAGE: "how many published curricula there are, the same for every account",
    CELL: "how many of them a filter lets through",
    KNOWN: "addresses of the register's entries of no account, which every account sees there",
    KNOWN_OF: "those of one cell",
    DRAFTS: "what is not published, listed to who edits it: a page with nothing on it",
}
# the searches, and their answers where nothing fits
NOTHING_FOUND: dict[str, Any] = {
    "/api/v1/sources?q": {"entries": [], "total": 0, "limit": 50, "offset": 0},
    "/api/v1/documents/page?q": {"entries": [], "total": 0, "limit": 50, "offset": 0},
    "/api/v1/works?q": {"works": [], "truncated": False},
    "/api/v1/concepts?q": [],
}
# rows that others are not shown, asked for by their own ids: as rows that are not there
HIDDEN_ROWS = [
    ("/api/v1/concepts/{concept_id}", "concept open", "404 no_concept"),
    (DOCUMENT, "edition before", "404 no_document"),
    *((STATEMENT, name, "404 no_statement") for name in ("statement rejected", "statement under it")),
    *((NODE, name, "404 no_node") for name in ("node rejected", "node under it")),
]


@dataclass(frozen=True)
class Answer:
    status: str  # with the code of a refusal
    said: str  # the headers and the body as they were sent
    heads: list[tuple[str, str]]  # but for the request's own id
    body: Any

    def names(self, words: Iterable[str]) -> list[str]:
        """Those of ``words`` it says, in capitals or not."""
        said = self.said.casefold()
        return [word for word in words if word.casefold() in said]


def ask(client: Any, asked: str, values: dict[str, str], header: Header) -> Answer:
    path, _, query = asked.partition("?")
    pairs = [each.partition("=") for each in query.split("&") if each]
    if path == "/ready":
        until_ready(client)
    answer = client.get(
        (INTERNAL if path in INTERNAL_PATHS else PUBLIC) + path.format_map(values),
        headers=header,
        params={name: value.format_map(values) if given else values[name] for name, given, value in pairs},
    )
    is_json = answer.headers.get("content-type", "").startswith("application/json")
    body = answer.json() if is_json else answer.text
    if isinstance(body, dict):
        body.pop("as_of", None)  # when it was read
    refused = "" if answer.status_code == 200 else f" {body['code']}"
    heads = answer.headers.multi_items()
    sent = "\n".join(f"{name}: {value}" for name, value in heads)
    return Answer(
        f"{answer.status_code}{refused}", f"{sent}\n\n{answer.text}",
        [head for head in heads if head[0] != "x-request-id"], body,
    )  # fmt: skip


def walk(client: Any, values: dict[str, str], header: Header) -> dict[str, Answer]:
    """What the caller is answered by every route, held to be every one, with every parameter."""
    routes = dict(reading_routes(client.app))
    listed: dict[str, set[str]] = {}
    for asked in ANSWERS:
        path, _, query = asked.partition("?")
        listed.setdefault(path, set()).update(each.partition("=")[0] for each in query.split("&") if each)
    assert listed.keys() == routes.keys(), "each reading route has its answers in ASKED, and no other"
    for path, declared in query_parameters(client.app).items():
        assert set(declared) - CUTTING.get(path, frozenset()) == listed[path], (
            f"{path}: asked with each parameter"
        )
    return {asked: ask(client, asked, values, header) for asked in ANSWERS}


def expected(who: int, *, cleared: bool, private: bool = False) -> dict[str, str]:
    """The status and code of each answer to another account (0) or a visitor (1): of a private entry there is
    none to either, whatever its rights."""
    told = {asked: answers[who].split(" | ")[-1 if cleared else 0] for asked, answers in ANSWERS.items()}
    none = ("404 not_found", NO_TOKEN)[who]
    return told | {asked: none for asked in ANSWERS if private and asked.startswith(SOURCE)}


def statuses(answers: dict[str, Answer]) -> dict[str, str]:
    return {asked: answer.status for asked, answer in answers.items()}


@contextmanager
def wide_open(url: str, store: Path, verbatim: str = "full") -> Iterator[TestClient]:
    """A service that hides nothing by its settings but what ``verbatim`` does: what is hidden besides is so
    by the rights of the entry."""
    with opened(
        url, store, third_party_markdown="public", third_party_verbatim=verbatim,
        public_access="search", exports_per_minute=1000,
    ) as client:  # fmt: skip
        until_ready(client)
        yield client


def names_its_row(made: Published, answers: dict[str, Answer]) -> None:
    """Each answer to another account is about the document, or of a route that is about none."""
    rows = {name: row for row, name in made.whole.named().items()}
    told_of = {asked for asked, answer in answers.items() if answer.status == "200"}
    closed = {asked for asked, status in expected(0, cleared=False).items() if status == "200"}
    assert closed == NAMES.keys() | OF_NO_DOCUMENT.keys() and not NAMES.keys() & OF_NO_DOCUMENT.keys()
    # a private entry is in no list and has no page
    named = {asked: name for asked, name in NAMES.items() if not (made.private and name == "source")}
    assert named.keys() <= told_of
    assert [asked for asked, name in named.items() if rows[name] not in answers[asked].said] == []
    assert made.private or answers[REGISTER].body["total"] == 1
    assert answers[DRAFTS].body == {"entries": [], "total": 0, "limit": 50, "offset": 0}
    for asked in ("/api/v1/sources", REGISTER) if made.private else ():
        assert answers[asked].body["entries"] == []


def asks_for_hidden_rows(made: Published, client: Any, stranger: Header) -> None:
    """The rows others are not shown are to them as rows that are not there."""
    for path, name, none in HIDDEN_ROWS:
        parameter = path.rpartition("{")[2].partition("}")[0]
        asked = dict(made.values) | {parameter: str(made.whole.rows[name])}
        assert [ask(client, path, asked, header).status for header in (stranger, {})] == [none, NO_TOKEN], (
            name
        )


def searched_by(client: Any, marks: Iterable[Mark], header: Header) -> dict[Mark, Answer]:
    """What a search for each mark's own text answers (POST /api/v1/search, plan M4 A5)."""
    answers = {}
    for mark in marks:
        answer = client.post(f"{PUBLIC}{SEARCHED}", headers=header, json={"q": mark.text})
        heads = answer.headers.multi_items()
        answers[mark] = Answer(str(answer.status_code), answer.text, heads, answer.json())
    return answers
