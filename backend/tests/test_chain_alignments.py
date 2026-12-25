"""The way of tests/test_chain.py, on to the authority data (plan M3c G2): dumps are loaded by the operator's
command, a vocational document is extracted, frozen and interpreted, its concepts and the occupation it
trains for are confirmed. They are looked up by rule, and by the model where that leaves a case open; the
editor decides, and the download of the concepts holds what they confirmed and nothing else. Each step goes
through the public API or the command, each job is worked off by the worker's own step with the real handlers;
a model stands in, and every entry of the dumps is invented."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo
from rdflib import RDF, SKOS, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS

from app.api.app import create_app
from app.authority.load import main as load_command
from app.core.settings import Settings
from app.exports.alignments_rdf import ESCO_NOTICE
from app.exports.kern_rdf import CUR
from app.exports.occupations_rdf import BERUF, KLDB_SOURCE
from tests.authority.dumps import dump, gnd, item, page, preferred, record, wikidata
from tests.authority.test_load import Dumps, pinned
from tests.authority.workbooks import workbook
from tests.pipeline import n2_support
from tests.pipeline.test_x3_frame import prompt_of
from tests.support import kept_logging, selector_client, without_settings_variables
from tests.test_chain import (
    BASE,
    CV,
    PUBLIC,
    an_editor,
    chain_settings,
    extracted,
    frozen_of,
    statements_of,
    work_off,
)
from tests.test_chain_concepts import OBJECT, Interpreting, by_class, rows_of

pytestmark = [pytest.mark.pg, pytest.mark.s3]
__all__ = ["chain_settings"]  # the fixture, shared with test_chain

# Three contents: the only title of its word, a homonym, and one whose title means another thing
RULED, HOMONYM, MISTAKEN = "Glimmerkette", "Flirrband", "Schimmerrad"
# What the wording the model quotes names, and the content it is read as
OBJECTS = {OBJECT: RULED, "den Aufbau": HOMONYM, "einer Steuerung": MISTAKEN}
CLOSE, EXACT = CV + "rel_closeMatch", CV + "rel_exactMatch"
WIKIDATA, GND = "http://www.wikidata.org/entity/", "https://d-nb.info/gnd/"
ESCO = "http://data.europa.eu/esco"
SKILL, TRADE = f"{ESCO}/skill/00000000-0001", f"{ESCO}/occupation/00000000-0002"
RULED_ITEM, FILM, BAND, WHEEL = (f"{WIKIDATA}Q90000000{number}" for number in range(1, 5))
Header = dict[str, str]


class Aligning(Interpreting):
    """Beside the questions of the interpretation it answers those of the choice: of the candidates the one
    of technology, none where there is none."""

    def __init__(self) -> None:
        super().__init__(OBJECTS)
        self.document_type = "KMK-Rahmenlehrplan"
        self.choosing = n2_support.Chooser(self.of_technology)

    @staticmethod
    def of_technology(asked: n2_support.Asked) -> Any:
        fitting = [n for n, shown in enumerate(asked.candidates, start=1) if "(Technik)" in shown]
        return n2_support.choice(asked, fitting[0] if fitting else None)

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> Any:
        if n2_support.asked_in(messages):
            assert "Bezeichnung:" in prompt_of(messages)
            return self.choosing(messages, info)
        return super().__call__(messages, info)


def dumps_in(folder: Path) -> Dumps:
    """A dump of each source in the form its own has, all of invented entries."""
    titles = (RULED, f"{HOMONYM} (Film)", f"{HOMONYM} (Technik)", MISTAKEN)
    of_wikidata = wikidata(
        folder,
        [item(number, 900000000 + number) for number, _ in enumerate(titles, 1)],
        [page(number, title) for number, title in enumerate(titles, 1)],
    )
    of_gnd = gnd(folder, record("1-0", preferred("Glimmerketten"), f"owl:sameAs <{RULED_ITEM}>"))
    head = "conceptUri,preferredLabel,altLabels,description"
    for name, text in (
        ("skills_de.csv", f"{head}\n{SKILL},{RULED} analysieren,,\n"),
        ("occupations_de.csv", f"{head},iscoGroup\n{TRADE},Glimmerfalter,,,9998\n"),
        ("ISCOGroups_de.csv", f"{head},code\n{ESCO}/isco/C9998,Glimmerberufe,,,9998\n"),
    ):
        (folder / name).write_text(text, encoding="utf-8")
    workbook(folder / "systematic.xlsx", [["KldB", "Langbezeichnung"], ["99998", "Glimmerkunde"]])
    workbook(folder / "names.xlsx", [["Berufsbenennung", "KldB"], ["Glimmerfalter/in", "99998"]])
    workbook(folder / "key-isco08.xlsx", [["KldB", "ISCO", "Schwerpunkt"], ["99998", "9998", 1]])
    return {
        "wikidata": pinned(folder, of_wikidata),
        "gnd": pinned(folder, of_gnd),
        "esco": pinned(folder, dump("esco", "skills_de.csv", "occupations_de.csv", "ISCOGroups_de.csv")),
        "kldb": pinned(folder, dump("kldb", "systematic.xlsx", "names.xlsx", "key-isco08.xlsx")),
    }


def test_the_chain_ends_at_the_alignments(
    chain_settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = chain_settings.model_copy(update={"interpretation_enabled": True})
    dumps, model = dumps_in(tmp_path), Aligning()
    with without_settings_variables(), kept_logging(), monkeypatch.context() as environment:
        environment.setenv("DATABASE_URL", settings.database_url.get_secret_value())
        assert load_command([str(tmp_path)], dumps=dumps) == 0

    with selector_client(create_app(settings), base_url=PUBLIC) as client:
        editor = an_editor(client, settings)

        def ok(answer: Any, status: int = 200) -> Any:
            assert answer.status_code == status, answer.text
            return answer.json()

        # as test_chain goes, but for vocational education, and the editor says which occupation it is for
        document = extracted(client, settings, editor, model, "vocational")
        path = f"/api/v1/documents/{document}"
        [specification] = ok(client.get(f"{path}/specifications", headers=editor))["specifications"]
        ok(client.patch(f"/api/v1/specifications/{specification['id']}", headers=editor, json={
            "expected_revision": specification["revision"], "field_text": "Glimmerfalter/in"}))  # fmt: skip
        iri = frozen_of(client, settings, editor, model, document)
        ok(client.post(f"{path}/interpretation", headers=editor), 202)
        assert work_off(settings, model) == ["interpret.run", "interpret.link"]

        # confirmed: each content before the competency of it, what the statements say, and the occupation
        named = confirmed_concepts(client, editor, path)
        contents = {RULED, HOMONYM, MISTAKEN}
        assert set(named) == contents | {f"{content} analysieren" for content in contents}
        [trained] = ok(client.get(f"{path}/occupations", headers=editor))["specifications"]
        [link] = trained["links"]
        assert (link["occupation"]["code"], link["mention_text"]) == ("99998", "Glimmerfalter/in")
        verdict = {"status": "confirmed", "revision": link["revision"]}
        ok(client.post(f"{path}/occupations/{link['id']}/review", headers=editor, json=verdict))

        # looked up by rule, without the model: what one entry alone can mean is proposed, the homonym open
        ok(client.post("/api/v1/alignments/run", headers=editor, json={"model": False}), 202)
        assert work_off(settings, model) == ["align.run"]
        assert model.choosing.asked == []
        by_rule = {
            (RULED, RULED_ITEM), (RULED, f"{GND}1-0"), (MISTAKEN, WHEEL),
            (f"{RULED} analysieren", SKILL), ("Glimmerfalter/in", TRADE),
        }  # fmt: skip
        waiting = to_decide(client, editor)
        assert set(waiting) == {*by_rule, *((label, None) for label in left_open(named))}

        # the model chooses among the homonym's titles, and nothing of either run goes out unreviewed
        ok(client.post("/api/v1/alignments/run", headers=editor, json={"model": True}), 202)
        assert work_off(settings, model) == ["align.choose"]
        assert HOMONYM in {asked.label for request in model.choosing.asked for asked in request}
        waiting = to_decide(client, editor)
        assert {key for key in waiting if key[1]} == {*by_rule, (HOMONYM, BAND)}
        unreviewed = client.get(f"{path}/concepts.ttl", headers=editor)
        assert " alignments=0; unreviewed-alignments=6;" in unreviewed.headers["curricarta-generated"]
        assert not any(target in unreviewed.text for _, target in waiting if target)

        # decided on: one rejected, one the same as its entry, the others as they were proposed
        for key, found in waiting.items():
            if found["alignment"] is None:
                continue
            body = {"status": "confirmed", "revision": found["alignment"]["revision"],
                    "concept": {name: found["concept"][name] for name in ("id", "revision")}}  # fmt: skip
            if key == (MISTAKEN, WHEEL):
                body["status"] = "rejected"
            if key == (RULED, RULED_ITEM):
                body["relation"] = EXACT
            ok(
                client.post(
                    f"/api/v1/alignments/{found['alignment']['id']}/review", headers=editor, json=body
                )
            )

        # downloaded: the confirmed ones at their concepts and at the occupation, no trace of the others
        told = client.get(f"{path}/concepts.ttl", headers=editor)
        assert told.status_code == 200, told.text
        assert " alignments=5; unreviewed-alignments=0;" in told.headers["curricarta-generated"]
        graph = Graph().parse(data=told.content, format="turtle")
        [occupation] = graph.subjects(RDF.type, CUR.Occupation)
        assert alignments_in(graph) == {
            (named[RULED], RULED_ITEM, EXACT, "Wikidata"), (named[RULED], f"{GND}1-0", CLOSE, "GND"),
            (named[HOMONYM], BAND, CLOSE, "Wikidata"),
            (named[f"{RULED} analysieren"], SKILL, CLOSE, "ESCO"), (str(occupation), TRADE, CLOSE, "ESCO"),
        }  # fmt: skip
        assert (URIRef(named[RULED]), SKOS.exactMatch, URIRef(RULED_ITEM)) in graph
        assert (URIRef(named[HOMONYM]), SKOS.closeMatch, URIRef(BAND)) in graph
        assert FILM not in told.text and WHEEL not in told.text and "urn:uuid:" not in told.text
        assert set(graph.objects(None, CUR.reviewStatus)) == {URIRef(CV + "rev_confirmed")}

        # the occupation stands at the frozen specification, by its code and the document's own words
        [of] = graph.subjects(CUR.occupation, occupation)
        assert str(of).startswith(f"{iri}/spec/") and str(occupation).startswith(f"{BASE}occupation/")
        assert set(graph.objects(occupation, BERUF.kldbCode)) == {Literal("99998")}
        assert set(graph.objects(occupation, DCTERMS.source)) == {Literal(KLDB_SOURCE), Literal(ESCO_NOTICE)}

        # looked up once more: what was rejected is not proposed again, nor is anything decided undone
        ok(client.post("/api/v1/alignments/run", headers=editor, json={"model": False}), 202)
        assert work_off(settings, model) == ["align.run"]
        assert {key for key in to_decide(client, editor) if key[1]} == set()
        again = Graph().parse(
            data=client.get(f"{path}/concepts.ttl", headers=editor).content, format="turtle"
        )
        assert alignments_in(again) == alignments_in(graph)


def confirmed_concepts(client: TestClient, editor: Header, path: str) -> dict[str, str]:
    """Every concept the document proposes confirmed, with all its statements were read to say; the concepts'
    IRIs by their labels."""
    groups = client.get("/api/v1/concepts/review", headers=editor).json()["groups"]
    named = {}
    for group in by_class(groups):
        proposals = [{"id": each["id"], "revision": each["revision"]} for each in group["proposals"]]
        body = {"proposals": proposals, "label": group["label"]}
        made = client.post("/api/v1/concepts/confirm", headers=editor, json=body)
        assert made.status_code == 200, made.text
        named[group["label"]] = made.json()["iri"]
    said = statements_of(client.get(f"{path}/tree", headers=editor).json()["nodes"])
    items = [row for each in said for row in rows_of(client, editor, path, each["id"])]
    body = {"status": "confirmed", "items": items}
    reviewed = client.post(f"{path}/interpretation/review", headers=editor, json=body)
    assert reviewed.status_code == 200, reviewed.text
    return named


def to_decide(client: TestClient, editor: Header) -> dict[tuple[str, str | None], dict[str, Any]]:
    """What the editors' list has, by the concept's label and the entry proposed, None for an open case."""
    answer = client.get("/api/v1/alignments/review", headers=editor, params={"limit": 50})
    assert answer.status_code == 200 and answer.json()["next"] is None, answer.text
    return {
        (each["concept"]["label"], each["alignment"] and each["alignment"]["target"]["iri"]): each
        for each in answer.json()["items"]
    }


def left_open(named: dict[str, str]) -> set[str]:
    """The homonym, and the competencies whose operator alone is in a skill's name."""
    return {HOMONYM} | {label for label in named if label.endswith(" analysieren")} - {f"{RULED} analysieren"}


def alignments_in(graph: Graph) -> set[tuple[str, str, str, str]]:
    """Each alignment the graph states: its source, its target, its relation and the system."""
    stated = (CUR.source, CUR.target, CUR.relation, CUR.targetSystem)
    found = [
        tuple(str(graph.value(each, predicate)) for predicate in stated)
        for each in graph.subjects(RDF.type, CUR.Alignment)
    ]
    assert len(set(found)) == len(found)
    return {(source, target, relation, system) for source, target, relation, system in found}
