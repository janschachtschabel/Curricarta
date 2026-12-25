"""The export of a frozen document's decompositions and concepts (app/api/concepts_export.py, plan M3b G1):
who reads the document and its entry's content downloads it, counted in a header, with the interpretation
switched off too, and made anew after each review; a draft, a build that did not end and too many exports a
minute, of any kind, are refused as the Kern export refuses them."""

import time
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from rdflib import RDF, Graph, URIRef

from app.api import concepts_export
from app.api.app import create_app
from app.core.settings import Settings
from app.exports import kern_export
from app.exports.kern_rdf import CUR
from tests.api.test_documents import PUBLIC, an_account, client, hidden_from_its_owner, url
from tests.api.test_exports import DOC, an_import
from tests.api.test_kern_export import kern, one_a_minute
from tests.db.alignment_rows import ITEM, add_alignment
from tests.db.concept_rows import add_concept
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.exports import kern_children
from tests.support import lock_held, make_settings, selector_client

pytestmark = pytest.mark.pg
CV = "https://w3id.org/wlo/curriculum/vocab#"
TRAINED = "occupations=0; unreviewed-occupations=0"  # no occupation to count
NONE = f"alignments=0; unreviewed-alignments=0; exact-as-close=0; {TRAINED}"  # and no alignment
__all__ = ["client", "one_a_minute", "url"]  # the fixtures, shared with test_documents and test_kern_export


def concepts(client: TestClient, document: str, header: dict[str, str]) -> Any:
    return client.get(f"/api/v1/documents/{document}/concepts.ttl", headers=header)


def interpreted(url: str, owner: UUID, made: str | None = None) -> tuple[str, UUID]:
    """A frozen document, an import unless one is ``made``, its statement decomposed and linked to a confirmed
    concept, nothing reviewed yet; its id and the link's."""
    document = UUID(made or an_import(url, owner))
    with psycopg.connect(url, autocommit=True) as connection:
        found = connection.execute("SELECT id FROM statement WHERE document_id = %s", (document,)).fetchone()
        assert found is not None
        decomposition = add_decomposition(connection, document, found[0])
        concept = add_concept(connection, None)
        link = add_link(connection, document, "decomposition_id", decomposition, concept)
    return str(document), link


def test_the_export_is_made_anew_after_a_review(client: TestClient, url: str) -> None:
    owner, header = an_account(url)
    document, link = interpreted(url, owner)

    before = concepts(client, document, header)
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE concept_link SET review_status_iri = %s WHERE id = %s", (CV + "rev_confirmed", link)
        )
        row = connection.execute("SELECT concept_id FROM concept_link WHERE id = %s", (link,)).fetchone()
        assert row is not None
        add_alignment(connection, row[0], review_status_iri=CV + "rev_confirmed")
    after = concepts(client, document, header)

    assert before.status_code == 200, before.text
    assert before.headers["content-type"] == "text/turtle; charset=utf-8"
    assert before.headers["content-disposition"] == f'attachment; filename="concepts-{document}-r1.ttl"'
    assert before.headers["cache-control"] == "private, no-store"
    assert (
        before.headers["curricarta-generated"]
        == f"generated=1; unreviewed=1; links=0; unreviewed-links=1; {NONE}"
    )
    assert (
        after.headers["curricarta-generated"]
        == "generated=1; unreviewed=1; links=1; unreviewed-links=0; alignments=1; "
        f"unreviewed-alignments=0; exact-as-close=0; {TRAINED}"
    )
    graph = Graph().parse(data=after.content, format="turtle")
    assert list(graph.objects(None, CUR.decomposes)) == [URIRef(DOC + "/1/s-1")]
    assert len(list(graph.subjects(RDF.type, CUR.ContentConcept))) == 1
    assert list(graph.objects(None, CUR.target)) == [URIRef(ITEM)]
    assert "urn:uuid:" not in after.text


def test_nothing_is_kept_in_the_store(client: TestClient, url: str, tmp_path: Path) -> None:
    owner, header = an_account(url)
    document, _ = interpreted(url, owner)

    assert concepts(client, document, header).status_code == 200
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]


def test_a_document_nobody_interpreted_gives_an_empty_graph(client: TestClient, url: str) -> None:
    owner, header = an_account(url)
    document = an_import(url, owner)

    answer = concepts(client, document, header)

    assert answer.status_code == 200, answer.text
    assert (
        answer.headers["curricarta-generated"]
        == f"generated=0; unreviewed=0; links=0; unreviewed-links=0; {NONE}"
    )
    assert len(Graph().parse(data=answer.content, format="turtle")) == 0


def test_with_the_interpretation_switched_on_or_off_and_without_a_base_what_is_there_is_exported(
    url: str, tmp_path: Path
) -> None:
    # reading is no model run; the IRIs were given when the document was frozen and the concept confirmed
    owner, header = an_account(url)
    document, _ = interpreted(url, owner)

    def exported(settings: Settings) -> bytes:
        with selector_client(create_app(settings), base_url=PUBLIC) as test_client:
            answer = concepts(test_client, document, header)
        assert answer.status_code == 200, answer.text
        return bytes(answer.content)

    off, on = (
        make_settings(database_url=url, storage_dir=tmp_path, iri_base=None, interpretation_enabled=enabled)
        for enabled in (False, True)
    )
    assert exported(off) == exported(on)


def test_a_stranger_gets_404_and_a_hidden_entry_403(client: TestClient, url: str) -> None:
    owner, header = an_account(url)
    document, _ = interpreted(url, owner)
    _, stranger = an_account(url, "Fremd")

    answer = concepts(client, document, stranger)
    assert (answer.status_code, answer.json()["code"]) == (404, "no_document")

    hidden_from_its_owner(url, document)
    answer = concepts(client, document, header)
    assert (answer.status_code, answer.json()["code"]) == (403, "file_hidden")


def test_a_draft_is_not_exported(client: TestClient, url: str) -> None:
    owner, header = an_account(url)
    document = an_import(url, owner, frozen=False)

    answer = concepts(client, document, header)

    assert (answer.status_code, answer.json()["code"]) == (409, "export_not_frozen")


@pytest.mark.parametrize("child", ["sleeping", "breaking"])
def test_a_build_that_did_not_end_answers_503_with_when_to_try_again(
    client: TestClient, url: str, monkeypatch: pytest.MonkeyPatch, child: str
) -> None:
    monkeypatch.setattr(concepts_export, "build_child", getattr(kern_children, child))
    client.app.state.kern_exporter._timeout_s = 3.0  # type: ignore[attr-defined]
    owner, header = an_account(url)
    document, _ = interpreted(url, owner)

    answer = concepts(client, document, header)

    assert (answer.status_code, answer.json()["code"]) == (503, "export_unavailable")
    assert answer.headers["retry-after"]


def test_rows_that_do_not_come_keep_the_place_no_longer_than_a_wait(
    client: TestClient, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, header = an_account(url)
    document, _ = interpreted(url, owner)
    monkeypatch.setattr(kern_export, "MIN_WAIT_S", 1.0)
    monkeypatch.setattr(kern_export, "REQUEST_S", 0.0)

    with lock_held(url, "LOCK concept_link IN ACCESS EXCLUSIVE MODE", at_most_s=15):
        started = time.monotonic()
        answer = concepts(client, document, header)
        took = time.monotonic() - started

    assert (answer.status_code, answer.json()["code"]) == (503, "export_unavailable"), took
    assert answer.headers["retry-after"]
    assert took < 10
    monkeypatch.undo()
    assert concepts(client, document, header).status_code == 200  # the place is free again


def test_it_counts_with_the_other_exports_against_one_limit(one_a_minute: TestClient, url: str) -> None:
    owner, header = an_account(url)
    document, _ = interpreted(url, owner)

    first, second = kern(one_a_minute, document, header), concepts(one_a_minute, document, header)

    assert first.status_code == 200
    assert (second.status_code, second.json()["code"]) == (429, "too_many_exports")
    assert second.headers["retry-after"]


def test_the_export_s_refusals_are_in_the_spec(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    responses = paths["/api/v1/documents/{document_id}/concepts.ttl"]["get"]["responses"]

    assert {"200", "403", "404", "409", "429", "503"} <= set(responses)
    assert set(responses["200"]["content"]) == {"text/turtle"}
    assert "export_not_frozen" in responses["409"]["description"]
