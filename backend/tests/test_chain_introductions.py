"""The way of tests/test_chain_alignments.py with what Wikipedia says of an item (plan M3d D1): the operator's
commands take the introductions out of a dump of articles and load them. The editor proposes the content the
model named none for, and confirms it; its word is a homonym, which the rules leave open. The model chooses by
the introductions, the editor confirms its choice, and an account that only reads sees the alignment with the
article's words and their licence, which no download holds. Each step goes through the public API or the
command, each job is worked off by the worker's own step; a model and a transport stand in, and every article
and item is invented."""

import logging
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph

from app.api.app import create_app
from app.authority import load
from app.core.settings import Settings
from tests.authority.dumps import item, page, wikidata
from tests.authority.test_intros import DAY, a_run, part, record, take
from tests.authority.test_load import pinned
from tests.pipeline import n2_support
from tests.pipeline.n1_link_support import Asked
from tests.pipeline.n1_link_support import choice as linked
from tests.support import kept_logging, seed_token, selector_client, without_settings_variables
from tests.test_chain import PUBLIC, an_editor, chain_settings, extracted, frozen_of, statements_of, work_off
from tests.test_chain_alignments import (
    CLOSE,
    WIKIDATA,
    Aligning,
    Header,
    alignments_in,
    confirmed_concepts,
    to_decide,
)
from tests.test_chain_concepts import OBJECT
from tests.test_chain_concepts import Interpreting as Named

pytestmark = [pytest.mark.pg, pytest.mark.s3]
__all__ = ["chain_settings"]  # the fixture, shared with test_chain

# The content the model names, and the one it misses: a homonym, of a film and of a part of a machine
KNOWN, MISSING, UNNAMED = "Glimmerkette", "Flirrband", "den Aufbau"
BAND = "Q900000003"
NOTE = "Vorlage:Infobox Glanz/Wartung/Alte Parameter "
SAID = "Das Flirrband (auch Flirrriemen) ist ein erfundenes Bauteil."
OF_THE_FILM = "Flirrband ist ein erfundener Spielfilm."


class ByIntroduction(Aligning):
    """It names no content for ``UNNAMED``, and of the candidates it takes the one whose article tells of a
    part; without the articles' words it could take none."""

    def __init__(self) -> None:
        super().__init__()
        self.contents = {OBJECT: KNOWN, UNNAMED: ""}
        self.choosing = n2_support.Chooser(self.of_a_part)

    def chosen(self, asked: Asked) -> Any:
        return linked(asked) if asked.text == UNNAMED else Named.chosen(self, asked)

    @staticmethod
    def of_a_part(asked: n2_support.Asked) -> Any:
        fitting = [n for n, shown in enumerate(asked.candidates, start=1) if SAID in shown]
        return n2_support.choice(asked, fitting[0] if fitting else None)


def loaded(folder: Path, printed: pytest.CaptureFixture[str]) -> None:
    """What the operator does: the extract made of the dump, its list kept outside the folder, both loaded."""
    articles = [
        ("Glimmerkette", "Eine Glimmerkette ist erfunden."),
        ("Flirrband (Film)", OF_THE_FILM),
        ("Flirrband (Technik)", f"{NOTE}Das Flirrband [] (auch Flirrriemen) ist ein erfundenes Bauteil."),
    ]
    dump = folder / "dumps"
    dump.mkdir()
    records = [record(n, title=title, opening_text=text) for n, (title, text) in enumerate(articles, 1)]
    printed.readouterr()
    assert take(dump, a_run(part(*records))) == 0
    pins = folder / f"wikipedia-{DAY}.json"
    pins.write_text(printed.readouterr().out, encoding="utf-8")

    numbered = list(enumerate((title for title, _ in articles), 1))
    of_wikidata = wikidata(
        dump, [item(n, 900000000 + n) for n, _ in numbered], [page(n, title) for n, title in numbered]
    )
    assert load.main([str(dump), "wikidata"], dumps={"wikidata": pinned(dump, of_wikidata)}) == 0
    assert load.main([str(dump), "wikipedia", "--pins", str(pins)], dumps={}) == 0


def test_the_chain_goes_from_a_dump_of_articles_to_what_a_reader_sees(
    chain_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = chain_settings.model_copy(update={"interpretation_enabled": True})
    url, model = settings.database_url.get_secret_value(), ByIntroduction()
    with without_settings_variables(), kept_logging(), monkeypatch.context() as environment:
        environment.setenv("DATABASE_URL", url)
        loaded(tmp_path, capsys)

    with (
        kept_logging(),
        selector_client(create_app(settings), base_url=PUBLIC) as client,
        caplog.at_level(logging.DEBUG),
    ):
        editor = an_editor(client, settings)
        reader = {"Authorization": f"Bearer {seed_token(url, 'Lesen', ['nutzer'])}"}

        def ok(answer: Any, status: int = 200) -> Any:
            assert answer.status_code == status, answer.text
            return answer.json()

        document = extracted(client, settings, editor, model, "vocational")
        path = f"/api/v1/documents/{document}"
        frozen_of(client, settings, editor, model, document)
        ok(client.post(f"{path}/interpretation", headers=editor), 202)
        assert work_off(settings, model) == ["interpret.run", "interpret.link"]

        # the content the model named none for is proposed by hand, and confirmed with the others
        assert MISSING not in {group["label"] for group in proposed(client, editor)}
        for holder in without_content(client, editor, path):
            ok(client.post(f"{path}/interpretation/concepts", headers=editor, json={
                "holder": {"kind": "decomposition", "id": holder}, "label": MISSING}))  # fmt: skip
        [by_hand] = [group for group in proposed(client, editor) if group["label"] == MISSING]
        assert (by_hand["concept_class"], by_hand["count"]) == ("content", 1)
        named = confirmed_concepts(client, editor, path)
        assert {KNOWN, MISSING} <= set(named)

        # by rule the homonym stays open, and the editor reads there what the articles say
        ok(client.post("/api/v1/alignments/run", headers=editor, json={"model": False}), 202)
        assert work_off(settings, model) == ["align.run"]
        waiting = to_decide(client, editor)
        assert (MISSING, None) in waiting and (KNOWN, f"{WIKIDATA}Q900000001") in waiting

        # the model is shown both articles' words and chooses by them
        ok(client.post("/api/v1/alignments/run", headers=editor, json={"model": True}), 202)
        assert work_off(settings, model) == ["align.choose"]
        [asked] = [each for some in model.choosing.asked for each in some if each.label == MISSING]
        assert [text in " ".join(asked.candidates) for text in (SAID, OF_THE_FILM)] == [True, True]
        chosen = to_decide(client, editor)[(MISSING, f"{WIKIDATA}{BAND}")]
        assert chosen["introduction"]["text"] == SAID
        concept, alignment = chosen["concept"], chosen["alignment"]

        # a reader sees neither before it is confirmed, and then both, the text with its licence
        seen = ok(client.get(f"/api/v1/concepts/{concept['id']}", headers=reader))
        assert (seen["alignments"], seen["introductions"]) == ([], {})
        ok(client.post(f"/api/v1/alignments/{alignment['id']}/review", headers=editor, json={
            "status": "confirmed", "revision": alignment["revision"],
            "concept": {name: concept[name] for name in ("id", "revision")}}))  # fmt: skip
        seen = ok(client.get(f"/api/v1/concepts/{concept['id']}", headers=reader))
        [shown] = seen["alignments"]
        assert shown["target"]["iri"] == f"{WIKIDATA}{BAND}"
        assert seen["introductions"] == {shown["id"]: {
            "title": "Flirrband (Technik)", "text": SAID, "released_on": "2026-12-20",
            "url": "https://de.wikipedia.org/wiki/Flirrband_%28Technik%29",
            "license": "CC BY-SA 4.0", "license_url": "https://creativecommons.org/licenses/by-sa/4.0/deed.de",
        }}  # fmt: skip

        # downloaded: the alignment, and nothing of the article
        told = client.get(f"{path}/concepts.ttl", headers=editor)
        assert told.status_code == 200, told.text
        graph = Graph().parse(data=told.content, format="turtle")
        assert alignments_in(graph) == {(named[MISSING], f"{WIKIDATA}{BAND}", CLOSE, "Wikidata")}
        kern = client.get(f"{path}/kern.ttl", headers=editor)
        assert kern.status_code == 200, kern.text
        for text in (told.text, kern.text):
            assert not re.search(r"wikipedia|Flirrriemen|Bauteil", text, re.I)

        # nor does a log hold it: not of the job, nor of a route it was read by
        by_concept = client.get(f"/api/v1/concepts/{concept['id']}/alignments", headers=editor)
        assert SAID in by_concept.text
        assert to_decide(client, editor)[(KNOWN, f"{WIKIDATA}Q900000001")]["introduction"] is not None
        lines = [f"{line.getMessage()} {line.__dict__}" for line in caplog.records]
        assert {"app.pipeline", "app.api"} <= {".".join(r.name.split(".")[:2]) for r in caplog.records}
        assert not [line for line in lines if re.search(r"Flirrriemen|Bauteil|Spielfilm|ist erfunden", line)]


def proposed(client: TestClient, editor: Header) -> list[dict[str, Any]]:
    answer = client.get("/api/v1/concepts/review", headers=editor)
    assert answer.status_code == 200, answer.text
    return [*answer.json()["groups"]]


def without_content(client: TestClient, editor: Header, path: str) -> list[str]:
    """The decompositions that lead to no concept."""
    found = []
    for each in statements_of(client.get(f"{path}/tree", headers=editor).json()["nodes"]):
        answer = client.get(f"{path}/interpretation/statements/{each['id']}", headers=editor)
        assert answer.status_code == 200, answer.text
        found += [made for made in answer.json()["decompositions"] if not made["links"]]
    assert found and {made["object_text"] for made in found} == {UNNAMED}
    return [made["id"] for made in found]
