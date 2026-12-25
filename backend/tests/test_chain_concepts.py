"""The way of tests/test_chain.py, on to the concepts (plan M3b J1): the frozen document is interpreted - its
statements decomposed, their objects embedded, linked to concepts the model proposes, those embedded too -, an
editor confirms the concepts and what links to them, and the download of the concepts holds both under the
IRIs the freeze and the confirmation gave. Each step through the public API, each job by the worker's own step
with the real handlers; a model stands in, and for the embedding model one that reckons a vector of a text's
trigrams, in the child process they run in."""

import re
from collections.abc import Mapping
from functools import partial
from types import MappingProxyType
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo
from rdflib import RDF, Graph, Literal, URIRef

from app.api.app import create_app
from app.core.settings import Settings
from app.embedding.job import embed_document
from app.exports.kern_rdf import CUR
from tests.db.concept_rows import OP
from tests.embedding.support import standing_in
from tests.pipeline.n1_link_support import Asked, Chooser, choice, new_label
from tests.pipeline.n1_support import answered, entry
from tests.pipeline.test_x3_frame import prompt_of
from tests.support import selector_client
from tests.test_chain import (
    BASE,
    CV,
    PUBLIC,
    Quoting,
    an_editor,
    chain_settings,
    extracted,
    frozen_of,
    statements_of,
    work_off,
)

pytestmark = [pytest.mark.pg, pytest.mark.s3]
__all__ = ["chain_settings"]  # the fixture, shared with test_chain

OBJECT = "den Aufbau einer Steuerung"  # what the wording the model quotes asks to analyse
CONTENT = "Aufbau von Steuerungen"
_WORDING = re.compile(r"^(a\d+) \| .*\nWortlaut: (.*)$", re.M)


class Interpreting(Quoting):
    """Beside the questions of the extraction it answers those of the interpretation: each statement asks to
    analyse each of ``contents``, objects by the concept they name; a title names none."""

    def __init__(self, contents: Mapping[str, str] = MappingProxyType({OBJECT: CONTENT})) -> None:
        super().__init__()
        self.contents = contents
        self.decomposing: list[str] = []  # the wordings asked about
        self.linking = Chooser(self.chosen)

    def chosen(self, asked: Asked) -> Any:
        content = self.contents.get(asked.text)
        return choice(asked) if content is None else new_label(asked) | {"newLabel": content}

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> Any:
        prompt = prompt_of(messages)
        if "Kandidaten:" in prompt:
            return self.linking(messages, info)
        if wordings := _WORDING.findall(prompt):
            self.decomposing += [wording for _, wording in wordings]
            made = [entry(key, "analysieren", named) for key, _ in wordings for named in self.contents]
            return answered({"decompositions": made}, info)
        return super().__call__(messages, info)


def test_the_chain_ends_at_the_concepts(chain_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = chain_settings.model_copy(update={"interpretation_enabled": True, "embedding_models": "moz"})
    monkeypatch.setattr("app.embedding.base.installed", lambda: True)
    trigrams = standing_in()
    monkeypatch.setattr("app.embedding.job.embed_document", partial(embed_document, model=trigrams))
    monkeypatch.setattr("app.pipeline.n1_link_batches.MOZ", trigrams)
    model = Interpreting()
    with selector_client(create_app(settings), base_url=PUBLIC) as client:
        editor = an_editor(client, settings)

        def ok(answer: Any, status: int = 200) -> Any:
            assert answer.status_code == status, answer.text
            return answer.json()

        # as test_chain goes: uploaded, converted, extracted, checked, frozen
        document = extracted(client, settings, editor, model)
        iri = frozen_of(client, settings, editor, model, document)
        path = f"/api/v1/documents/{document}"
        kern = client.get(f"{path}/kern.ttl", headers=editor).content

        # interpreted, frozen as it is: the steps follow one another by themselves
        ok(client.post(f"{path}/interpretation", headers=editor), 202)
        assert work_off(settings, model) == ["interpret.run", "embed.run", "interpret.link", "embed.run"]
        state = ok(client.get(f"{path}/interpretation", headers=editor))
        assert (state["step"]["kind"], state["step"]["status"]) == ("embed.run", "done")
        assert (state["statements"]["decomposed"], state["statements"]["due"]) == (len(model.quoted), 0)
        assert {run["part"]: run["outcome"] for run in state["runs"]} == {"decompose": "done", "link": "done"}
        assert sorted(model.decomposing) == sorted(model.quoted)

        # proposed is one content and, by the rule, one competency; nothing of it goes out unreviewed
        [content, competency] = by_class(ok(client.get("/api/v1/concepts/review", headers=editor))["groups"])
        assert (content["label"], competency["label"]) == (CONTENT, f"{CONTENT} analysieren")
        unreviewed = client.get(f"{path}/concepts.ttl", headers=editor)
        assert " links=0;" in unreviewed.headers["curricarta-generated"]
        assert CONTENT not in unreviewed.text
        assert vectors_of(settings, content) == {"moz"}  # by the last embed

        # confirmed: the concepts first, then what each statement was read to say, with its links
        confirmed = [
            ok(client.post("/api/v1/concepts/confirm", headers=editor, json={
                "proposals": [{"id": it["id"], "revision": it["revision"]} for it in group["proposals"]],
                "label": group["label"],
            })) for group in (content, competency)
        ]  # fmt: skip
        said = statements_of(ok(client.get(f"{path}/tree", headers=editor))["nodes"])
        items = [item for each in said for item in rows_of(client, editor, path, each["id"])]
        ok(client.post(f"{path}/interpretation/review", headers=editor, json={
            "status": "confirmed", "items": items}))  # fmt: skip

        # downloaded: the concepts under IRIs of their own, named by the frozen document's statements
        told = client.get(f"{path}/concepts.ttl", headers=editor)
        assert told.status_code == 200, told.text
        graph = Graph().parse(data=told.content, format="turtle")
        content_iri, competency_iri = (URIRef(each["iri"]) for each in confirmed)
        assert str(content_iri).startswith(f"{BASE}concept/") and "urn:uuid:" not in told.text
        assert (content_iri, RDF.type, CUR.ContentConcept) in graph
        assert (competency_iri, CUR.content, content_iri) in graph
        assert (competency_iri, CUR.action, URIRef(OP + "analysieren")) in graph
        statements = {URIRef(each["iri"]) for each in said}
        assert statements and all(str(each).startswith(iri + "/") for each in statements)
        assert set(graph.objects(None, CUR.decomposes)) == statements
        assert set(graph.objects(None, CUR.objectText)) == {Literal(OBJECT)}
        for relation, concept in ((CUR.mentions, content_iri), (CUR.expresses, competency_iri)):
            linked = graph.subjects(relation, concept)  # the decompositions
            assert {graph.value(each, CUR.decomposes) for each in linked} == statements
        assert set(graph.objects(None, CUR.reviewStatus)) == {URIRef(CV + "rev_confirmed")}

        # found by everybody's search, and the curriculum's own export as it was
        found = ok(client.get("/api/v1/concepts", headers=editor, params={"q": "Steuer"}))
        assert CONTENT in str(found)
        assert client.get(f"{path}/kern.ttl", headers=editor).content == kern

        # started once more, it asks the model nothing: all is decided
        asked = len(model.decomposing), len(model.linking.asked)
        ok(client.post(f"{path}/interpretation", headers=editor), 202)
        work_off(settings, model)
        assert (len(model.decomposing), len(model.linking.asked)) == asked


def by_class(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The content's before the competency's, which cannot be confirmed before it."""
    return sorted(groups, key=lambda group: str(group["concept_class"]), reverse=True)


def rows_of(client: TestClient, editor: dict[str, str], path: str, statement: str) -> list[dict[str, Any]]:
    """The statement's decompositions and their links, as a review names them."""
    answer = client.get(f"{path}/interpretation/statements/{statement}", headers=editor)
    assert answer.status_code == 200, answer.text
    items = []
    for made in answer.json()["decompositions"]:
        assert [link["relation"] for link in made["links"]] and not made["checks"]
        items.append({"kind": "decomposition", "id": made["id"], "revision": made["revision"]})
        items += [
            {"kind": "concept_link", "id": link["id"], "revision": link["revision"]} for link in made["links"]
        ]
    return items


def vectors_of(settings: Settings, group: dict[str, Any]) -> set[str]:
    """The models that have a vector of the group's first proposal."""
    with psycopg.connect(settings.database_url.get_secret_value()) as connection:
        found = connection.execute(
            "SELECT model FROM embedding WHERE subject_id = %s AND vector IS NOT NULL",
            (group["proposals"][0]["id"],),
        )
        return {row[0] for row in found}
