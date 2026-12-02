"""The second layer's way through the service (plan M3a), each step through the public API, the check run by
the worker's own step: a value an editor set is found on by X5, named with its holder and counted at its node;
two revisions of a document name what did not change by the same IRIs in their Kern exports."""

from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from rdflib import RDF, Graph, URIRef

from app.api.app import create_app
from app.core.settings import Settings
from app.exports.kern_rdf import CUR
from tests.api.test_documents import PUBLIC, an_account, rows, url
from tests.api.test_freeze import BASE, ready
from tests.db.l1 import add_specification
from tests.support import make_settings, selector_client
from tests.test_chain import LVL, Quoting, second_layer, values, work_off

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared with test_documents
NAMED = ("Document", "Curriculum", "CurriculumNode", "Statement", "CompletionRule", "Assessment", "Placement")
VALUES = ("Workload", "TimeSpan", "LevelAssignment")  # blank nodes, at their holders


@pytest.fixture
def settings(url: str, tmp_path: Path) -> Settings:
    return make_settings(database_url=url, storage_dir=tmp_path, iri_base=BASE)


@pytest.fixture
def service(settings: Settings) -> Iterator[TestClient]:
    with selector_client(create_app(settings), base_url=PUBLIC) as client:
        yield client


def ok(answer: Any, *statuses: int) -> dict[str, Any]:
    assert answer.status_code in (statuses or (200,)), answer.text
    return dict(answer.json())


def checked(client: TestClient, settings: Settings, editor: dict[str, str], document: str) -> None:
    started = ok(client.post(f"/api/v1/documents/{document}/check", headers=editor), 202)
    assert work_off(settings, Quoting()) == ["extract.check"]
    url = settings.database_url.get_secret_value()  # the job is the owner's, not the editor's to read
    assert rows(url, "SELECT status FROM job WHERE id = %s", started["id"]) == [("done",)]


def one_statement(client: TestClient, editor: dict[str, str], document: str) -> tuple[Any, Any]:
    [node] = ok(client.get(f"/api/v1/documents/{document}/tree", headers=editor))["nodes"]
    [said] = node["statements"]
    return node, said


def test_a_value_the_form_takes_and_x5_finds_on_is_named_with_its_holder_and_counted_at_its_node(
    service: TestClient, settings: Settings, url: str
) -> None:
    # a requirement level (AFB) at a statement: no editor's is the source's, so the core's
    # LevelAssignmentTaskDemandShape warns, and no rule of the form refuses it (LEVEL_RULES)
    _, editor = an_account(url, "Redaktion", ("redaktion",))
    document, _ = ready(service, url, editor)
    node, said = one_statement(service, editor, document)
    put = values(said["revision"], level_assignments=[{"level": LVL + "afb-II"}])
    saved = ok(service.put(f"/api/v1/statements/{said['id']}/values", headers=editor, json=put))
    [level] = saved["values"]["level_assignments"]

    checked(service, settings, editor, document)

    read = ok(service.get(f"/api/v1/documents/{document}/findings", headers=editor))
    [found] = [each for each in read["findings"] if each["focus"]["id"] == level["id"]]
    assert (found["severity"], found["stage"], found["message_lang"]) == ("warning", "X5", "de")
    assert found["message"].startswith("Anforderungsbereich an einer Aussage ohne Herkunft source")
    assert found["focus"] == {
        "kind": "level_assignment", "id": level["id"], "label": said["fields"]["verbatim"],
        "holder_kind": "statement", "holder_id": said["id"], "placed_node_id": None,
    }  # fmt: skip
    # the tree counts it at the statement's node, among all that stand there
    there = {node["id"], said["id"], level["id"]}
    warned = [each for each in read["findings"] if each["severity"] == "warning"]
    after, _ = one_statement(service, editor, document)
    assert after["findings"]["warning"] == len([each for each in warned if each["focus"]["id"] in there])
    # taken back, the next check finds it no more, and the node's count falls by it
    again = values(saved["revision"])
    ok(service.put(f"/api/v1/statements/{said['id']}/values", headers=editor, json=again))
    checked(service, settings, editor, document)
    last, _ = one_statement(service, editor, document)
    assert last["findings"]["warning"] == after["findings"]["warning"] - 1


def exported(client: TestClient, editor: dict[str, str], document: str) -> dict[str, set[str]]:
    """The subjects of the document's Kern export by the local name of their class; of a value's class, which
    has no name of its own, what holds it."""
    answer = client.get(f"/api/v1/documents/{document}/kern.ttl", headers=editor)
    assert answer.status_code == 200, answer.text
    graph = Graph().parse(data=answer.content, format="turtle")
    subjects: dict[str, set[str]] = defaultdict(set)
    for subject, of_type in graph.subject_objects(RDF.type):
        if not str(of_type).startswith(str(CUR)):
            continue
        kind = str(of_type).removeprefix(str(CUR))
        if kind in VALUES:
            subjects[kind] |= {f"{holder} {path}" for holder, path in graph.subject_predicates(subject)}
        elif isinstance(subject, URIRef):
            subjects[kind].add(str(subject))
    return subjects


def frozen(client: TestClient, editor: dict[str, str], document: str) -> str:
    answer = client.post(
        f"/api/v1/documents/{document}/freeze", headers=editor, json={"accept_violations": True}
    )
    return str(ok(answer)["iri"])


def test_two_revisions_name_what_did_not_change_by_the_same_iris_in_their_exports(
    service: TestClient, settings: Settings, url: str
) -> None:
    _, editor = an_account(url, "Redaktion", ("redaktion",))
    document, _ = ready(service, url, editor)
    with psycopg.connect(url, autocommit=True) as connection:
        add_specification(connection, UUID(document), key="lp", title="Physik")
    second_layer(service, editor, document, block="p1-b1")
    checked(service, settings, editor, document)
    iri = frozen(service, editor, document)
    first = exported(service, editor, document)

    copied = ok(service.post(f"/api/v1/documents/{document}/draft-copy", headers=editor), 200, 201)
    copy = copied["id"]
    _, said = one_statement(service, editor, copy)
    changed = {"expected_revision": said["revision"], "fields": {"lead_in": "Die Lernenden"}}
    ok(service.patch(f"/api/v1/statements/{said['id']}", headers=editor, json=changed))
    checked(service, settings, editor, copy)
    again = frozen(service, editor, copy)
    second = exported(service, editor, copy)

    assert (iri, rows(url, "SELECT revision FROM document WHERE id = %s", copy)) == (again, [(2,)])
    assert first.keys() >= {*NAMED, *VALUES}
    assert first == second  # the changed statement keeps its IRI too
    assert not [subject for kind in first.values() for subject in kind if subject.startswith("urn:uuid:")]
