"""To read a published document is not to edit it (app/api/document_access.py; plan M4v A1): who only reads it
changes nothing through any route of the app and learns nothing of its working state, and an owner whose
entry was closed to them does not read on through what their changes answer.

The routes are the app's own list, so a new one joins by itself: one this file has no request for fails until
it is given one."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.api.app import create_app
from tests.api.interpreted import BASE, editor, stranger
from tests.api.test_document_units import a_run
from tests.api.test_documents import PUBLIC, a_conversion, an_account, hidden_from_its_owner, url
from tests.api.test_occupations import writing
from tests.api.test_statement_editing import NEW as NEW_STATEMENT
from tests.db.concept_rows import add_concept
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.db.l1 import CV, publish
from tests.db.occupation_rows import FALTER, KNICKER, a_link, directory
from tests.db.test_freeze_schema import filled
from tests.support import make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["editor", "stranger", "url"]  # the fixtures, shared

type Header = dict[str, str]
DOCUMENT = "/api/v1/documents/{document_id}"
CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# the parameters that name a document or a row of one; the others name accounts, keys, jobs, sources, batches
# and what the editors alone decide on (app/api/alignment_decisions.py, concept_decisions.py)
ROWS = frozenset({
    "document_id", "node_id", "statement_id", "specification_id", "assessment_id", "placement_id", "rule_id",
    "link_id",
})  # fmt: skip
OTHERS = frozenset({"account_id", "key_id", "job_id", "source_id", "alignment_id", "concept_id", "batch_id"})
NO_VALUES = {"expected_revision": 1, "level_assignments": [], "time_spans": [], "workloads": []}
SEEN = {"params": {"expected_revision": 1}}
# What answers with the row's id alone or with nothing of the document's words, and so asks for the right to
# edit it without the entry's content: a document is still its owner's to delete and to describe
WITHOUT_CONTENT = {("DELETE", DOCUMENT), ("PATCH", DOCUMENT)}
# What asks for the role before it looks at any document: the same answer whichever it names
ROLE_FIRST = {("POST", f"{DOCUMENT}/occupations/{{link_id}}/review"), ("PUT", f"{DOCUMENT}/occupations")}
# The working state, for who edits the document alone
WORKING = [
    f"{DOCUMENT}/runs", f"{DOCUMENT}/units", f"{DOCUMENT}/findings", f"{DOCUMENT}/interpretation",
    f"{DOCUMENT}/interpretation/next?kind=unreviewed", f"{DOCUMENT}/export.ttl",
    "/api/v1/concepts?q=Strom&document_id={document_id}",
]  # fmt: skip
CONTENT = [
    f"{DOCUMENT}/tree", f"{DOCUMENT}/rules", f"{DOCUMENT}/assessments", f"{DOCUMENT}/specifications",
    f"{DOCUMENT}/blocks?page=1", f"{DOCUMENT}/kern.ttl", f"{DOCUMENT}/concepts.ttl",
    f"{DOCUMENT}/occupations",
    f"{DOCUMENT}/interpretation/statements/{{statement_id}}", f"{DOCUMENT}/interpretation/nodes/{{node_id}}",
]  # fmt: skip


@dataclass(frozen=True)
class Published:
    owner: Header
    rows: dict[str, UUID]  # by the routes' parameters, and what the bodies name

    def at(self, path: str) -> str:
        return path.format_map({name: str(row) for name, row in self.rows.items()})


@pytest.fixture
def service(url: str, tmp_path: Path) -> Iterator[TestClient]:
    """A service that lets every account read the files of the entries of no account: what refuses a reader
    here is that they do not edit, not that the content is hidden."""
    settings = make_settings(
        database_url=url, storage_dir=tmp_path, interpretation_enabled=True, iri_base=BASE,
        third_party_markdown="accounts",
    )  # fmt: skip
    with selector_client(create_app(settings), base_url=PUBLIC) as client:
        yield client


@pytest.fixture
def closed(url: str, tmp_path: Path) -> Iterator[TestClient]:
    """The service by default: the content of an entry of no account is the editors' alone."""
    settings = make_settings(
        database_url=url, storage_dir=tmp_path, interpretation_enabled=True, iri_base=BASE
    )
    with selector_client(create_app(settings), base_url=PUBLIC) as client:
        yield client


@pytest.fixture
def published(url: str) -> Published:
    """A document with a row of every kind, frozen and published, its owner an editor too: they pass every
    question of the routes, so what refuses another refuses them for who they are."""
    made = a_filled(url, "nutzer", "redaktion")
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s",
            (f"{BASE}doc/1", made.rows["document_id"]),
        )
        publish(connection, made.rows["document_id"])
    hidden_from_its_owner(url, str(made.rows["document_id"]))
    return made


def a_filled(url: str, *roles: str) -> Published:
    owner, header = an_account(url, "Lehrkraft", roles)
    conversion = a_conversion(url, owner)
    with psycopg.connect(url, autocommit=True) as connection:
        made = filled(connection, conversion)
        document = made["document"]
        connection.execute(
            "UPDATE document SET sector_iri = %s WHERE id = %s", (CV + "sec_vocational", document)
        )
        connection.execute(
            "UPDATE frame_part SET part_kind = 'rules', content = %s WHERE id = %s",
            (Jsonb({"ruleKind": "selection"}), made["frame_part"]),
        )
        made["decomposition"] = add_decomposition(connection, document, made["statement"])
        made["concept"] = add_concept(connection, document, "Strom")
        made["concept_link"] = add_link(connection, document, "node_id", made["node"], made["concept"])

    async def occupied(connection: psycopg.AsyncConnection) -> UUID:
        await directory(connection, FALTER, KNICKER)
        return await a_link(connection, document, made["specification"])

    link = writing(url, occupied)
    for stage in ("X4", "X5"):
        a_run(url, str(document), stage)
    names = ("document", "node", "statement", "specification", "assessment", "placement", "concept")
    return Published(
        header,
        {f"{name}_id": made[name] for name in names}
        | {"rule_id": made["frame_part"], "link_id": link, "decomposition": made["decomposition"]},
    )


def requests(rows: dict[str, UUID]) -> dict[tuple[str, str], dict[str, Any]]:
    """A valid request to each route that changes a document or a row of one, by its method and path."""
    node = str(rows["node_id"])
    specification, concept = str(rows["specification_id"]), str(rows["concept_id"])
    holder = {"kind": "node", "id": node}
    edit = {"expected_revision": 1}
    return {
        ("DELETE", DOCUMENT): {},
        ("PATCH", DOCUMENT): {"json": {"title": "Neu"}},
        ("PATCH", f"{DOCUMENT}/work"): {
            "json": {"title": "Lehrplan Neu", "region": "DE-NW", "short_title": "lp-neu"}
        },
        ("POST", f"{DOCUMENT}/extraction"): {},
        ("POST", f"{DOCUMENT}/repair"): {},
        ("POST", f"{DOCUMENT}/check"): {},
        ("POST", f"{DOCUMENT}/freeze"): {},
        ("POST", f"{DOCUMENT}/draft-copy"): {},
        ("PUT", f"{DOCUMENT}/publication"): {"json": {"audience": "accounts"}},
        ("DELETE", f"{DOCUMENT}/publication"): {},
        ("PUT", f"{DOCUMENT}/facets/{{specification_id}}"): {"json": {"revision": None, "subject": "physik"}},
        ("POST", f"{DOCUMENT}/review"): {
            "json": {"status": "confirmed", "items": [{"kind": "node", "id": node, "revision": 1}]}
        },
        ("POST", f"{DOCUMENT}/nodes"): {
            "json": {"fields": {"original_title": "Neu", "function": CV + "fn_area"}}
        },
        ("PATCH", "/api/v1/nodes/{node_id}"): {"json": edit | {"fields": {"code": "2"}}},
        ("DELETE", "/api/v1/nodes/{node_id}"): SEEN,
        ("PUT", "/api/v1/nodes/{node_id}/values"): {"json": NO_VALUES},
        ("PUT", "/api/v1/nodes/{node_id}/placements"): {"json": edit | {"placements": []}},
        ("POST", "/api/v1/nodes/{node_id}/statements"): {
            "json": {"fields": NEW_STATEMENT, "anchors": [{"blocks": ["p1-b1"]}]}
        },
        ("PATCH", "/api/v1/statements/{statement_id}"): {"json": edit | {"fields": {"lead_in": "Neu"}}},
        ("DELETE", "/api/v1/statements/{statement_id}"): SEEN,
        ("PUT", "/api/v1/statements/{statement_id}/values"): {"json": NO_VALUES},
        ("PATCH", "/api/v1/specifications/{specification_id}"): {"json": edit | {"title": "Neu"}},
        ("PUT", "/api/v1/specifications/{specification_id}/values"): {"json": NO_VALUES | {"contexts": []}},
        ("POST", f"{DOCUMENT}/assessments"): {
            "json": {"parent_id": node, "assessment_kind": CV + "ak_exam"}
        },
        ("PATCH", "/api/v1/assessments/{assessment_id}"): {"json": edit | {"label": "Neu"}},
        ("DELETE", "/api/v1/assessments/{assessment_id}"): SEEN,
        ("PUT", "/api/v1/assessments/{assessment_id}/values"): {"json": NO_VALUES},
        ("PUT", "/api/v1/placements/{placement_id}/values"): {"json": NO_VALUES},
        ("POST", f"{DOCUMENT}/rules"): {
            "json": {"kind": "selection", "verbatim": "Eines davon.", "anchors": [{"blocks": ["p1-b1"]}]}
        },
        ("PATCH", "/api/v1/rules/{rule_id}"): {"json": edit | {"verbatim": "Neu."}},
        ("DELETE", "/api/v1/rules/{rule_id}"): SEEN,
        ("POST", f"{DOCUMENT}/interpretation"): {},
        ("POST", f"{DOCUMENT}/interpretation/review"): {
            "json": {
                "status": "confirmed",
                "items": [{"kind": "decomposition", "id": str(rows["decomposition"]), "revision": 1}],
            }
        },
        ("PUT", f"{DOCUMENT}/interpretation/links"): {"json": {"holder": holder, "concept_id": concept}},
        ("POST", f"{DOCUMENT}/interpretation/concepts"): {"json": {"holder": holder, "label": "Spannung"}},
        ("POST", f"{DOCUMENT}/occupations/{{link_id}}/review"): {
            "json": {"status": "confirmed", "revision": 1}
        },
        ("PUT", f"{DOCUMENT}/occupations"): {
            "json": {
                "specification_id": specification, "code": KNICKER.code, "name": KNICKER.name,
                "seen": [{"id": str(rows["link_id"]), "revision": 1}],
            }
        },
    }  # fmt: skip


def changing_routes(client: TestClient) -> list[tuple[str, str]]:
    """The app's routes that change what a parameter of ROWS names."""
    found = []
    for context in iter_route_contexts(client.app.routes):  # type: ignore[attr-defined]
        route = context.original_route
        if not isinstance(route, APIRoute):
            continue
        assert context.path is not None and route.methods is not None
        named = {part[1:-1] for part in context.path.split("/") if part.startswith("{")}
        for method in sorted(route.methods & CHANGING):
            assert named <= ROWS | OTHERS, f"{method} {context.path}: a row of a document, or not?"
            if named & ROWS:
                found.append((method, context.path))
    return found


def content_of(url: str, document: UUID) -> dict[str, Any]:
    """Every row that names the document, in every table that does, as one hash each; and the jobs."""
    with psycopg.connect(url) as connection:
        columns = connection.execute(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
            " AND column_name IN ('document_id', 'home_document_id', 'copy_of')"
        ).fetchall()
        summed: dict[str, Any] = {}
        for table, column in [*columns, ("document", "id")]:
            summed[f"{table}.{column}"] = connection.execute(
                f"SELECT count(*), md5(string_agg(t::text, '|' ORDER BY t::text)) FROM {table} t"  # noqa: S608
                f" WHERE {column} = %s",
                (document,),
            ).fetchone()
        summed["job"] = connection.execute("SELECT count(*) FROM job").fetchone()
    return summed


def test_who_only_reads_a_document_changes_nothing(
    service: TestClient, url: str, published: Published, stranger: Header
) -> None:
    document, asked = published.rows["document_id"], requests(published.rows)
    before = content_of(url, document)
    assert service.get(published.at(DOCUMENT), headers=stranger).status_code == 200

    refused, answered = {}, {}
    for route in changing_routes(service):
        method, path = route
        assert route in asked, f"{method} {path} has no request here"
        answer = service.request(method, published.at(path), headers=stranger, **asked[route])
        refused[route] = (answer.status_code, answer.json().get("code"))
        # a document they read, named so; a row of it is none they may edit
        if route in ROLE_FIRST:
            assert refused[route] == (403, "not_editor"), (route, answer.text)
        elif path.startswith(DOCUMENT):
            assert refused[route] == (403, "not_yours_to_edit"), (route, answer.text)
        else:
            assert answer.status_code == 404, (route, answer.text)
    assert content_of(url, document) == before

    # and each request reaches the row it names: who edits the document is refused for neither
    for route in refused:
        method, path = route
        if route == ("DELETE", DOCUMENT):
            continue
        answer = service.request(method, published.at(path), headers=published.owner, **asked[route])
        answered[route] = answer.status_code
    assert [route for route, status in answered.items() if status in (403, 404, 422)] == []


def test_an_owner_whose_entry_was_closed_edits_nothing(closed: TestClient, url: str) -> None:
    mine = a_filled(url, "nutzer", "redaktion")
    document = mine.rows["document_id"]
    with psycopg.connect(url, autocommit=True) as connection:  # an owner alone: the editors read every entry
        connection.execute("DELETE FROM role_grant WHERE role = 'redaktion'")
    hidden_from_its_owner(url, str(document))
    asked, before = requests(mine.rows), content_of(url, document)

    for route in changing_routes(closed):
        method, path = route
        if route in WITHOUT_CONTENT:
            continue
        answer = closed.request(method, mine.at(path), headers=mine.owner, **asked[route])
        # the editors' own routes refuse the role, before or after
        assert answer.status_code == 403, (route, answer.text)
        assert answer.json()["code"] in {"file_hidden", "not_editor"}, (route, answer.text)

    assert content_of(url, document) == before
    changed = closed.patch(mine.at(DOCUMENT), headers=mine.owner, json={"title": "Neu"})
    assert changed.status_code == 200, changed.text


@pytest.mark.parametrize("path", WORKING)
def test_the_working_state_is_for_who_edits_the_document(
    service: TestClient, published: Published, editor: Header, stranger: Header, path: str
) -> None:
    refused = service.get(published.at(path), headers=stranger)

    assert (refused.status_code, refused.json()["code"]) == (403, "not_yours_to_edit")
    for header in (published.owner, editor):
        told = service.get(published.at(path), headers=header)
        assert told.status_code in {200, 409}, told.text  # 409: no import's export


def test_what_no_occupation_tells_yet_is_for_the_editors_alone(
    service: TestClient, published: Published, editor: Header, stranger: Header
) -> None:
    path = published.at(f"{DOCUMENT}/occupations/open")

    refused = service.get(path, headers=stranger)

    assert (refused.status_code, refused.json()["code"]) == (403, "not_editor")
    assert service.get(path, headers=editor).status_code == 200


def test_a_proposal_is_no_concept_to_who_only_reads_its_document(
    service: TestClient, published: Published, editor: Header, stranger: Header
) -> None:
    path = published.at("/api/v1/concepts/{concept_id}")

    refused = service.get(path, headers=stranger)

    assert (refused.status_code, refused.json()["code"]) == (404, "no_concept")
    assert service.get(path, headers=editor).status_code == 200


def test_who_reads_a_published_document_is_told_it_and_not_its_hidden_content(
    closed: TestClient, published: Published, stranger: Header
) -> None:
    """The publication suffices to read it, as far as its wording is told (tests/api/test_wording.py); its
    blocks are the entry's content, and the files made of it hold its wording."""
    listed = closed.get("/api/v1/documents", headers=stranger)

    assert [row["id"] for row in listed.json()] == [str(published.rows["document_id"])]
    assert closed.get(published.at(DOCUMENT), headers=stranger).json()["own"] is False
    refused = {f"{DOCUMENT}/blocks?page=1", f"{DOCUMENT}/kern.ttl", f"{DOCUMENT}/concepts.ttl"}
    for path in CONTENT:
        answer = closed.get(published.at(path), headers=stranger)
        if path not in refused:
            assert (answer.status_code, answer.json()["wording"]) == (200, "hidden"), (path, answer.text)
        else:
            assert (answer.status_code, answer.json()["code"]) == (403, "wording_hidden"), (path, answer.text)


def test_a_document_not_published_is_none_through_any_route(
    service: TestClient, url: str, stranger: Header
) -> None:
    mine = a_filled(url, "nutzer")
    hidden_from_its_owner(url, str(mine.rows["document_id"]))
    asked = requests(mine.rows)

    changes = [
        service.request(method, mine.at(path), headers=stranger, **asked[method, path])
        for method, path in changing_routes(service)
        if (method, path) not in ROLE_FIRST
    ]
    reads = [service.get(mine.at(path), headers=stranger) for path in [DOCUMENT, *WORKING, *CONTENT]]

    # as to one that is not there
    nowhere = service.get(DOCUMENT.format(document_id=uuid.uuid4()), headers=stranger).json()
    assert {answer.status_code for answer in changes + reads} == {404}
    assert {answer.json()["code"] for answer in reads} == {"no_document"} == {nowhere["code"]}


def test_the_refusal_stands_at_every_route_of_a_document_that_asks_for_the_right_to_edit(
    service: TestClient,
) -> None:
    paths = service.app.openapi()["paths"]  # type: ignore[attr-defined]
    asking = [
        (method, path)
        for method, path in changing_routes(service)
        if path.startswith(DOCUMENT) and (method, path) not in ROLE_FIRST
    ]
    asking += [("GET", path.split("?")[0]) for path in WORKING]

    lacking = [
        (method, path)
        for method, path in asking
        if "not_yours_to_edit"
        not in paths[path][method.lower()]["responses"].get("403", {}).get("description", "")
    ]

    assert lacking == []
