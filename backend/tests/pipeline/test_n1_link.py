"""The job interpret.link (plan M3b E5): a document's objects, titles and content linked to concepts - by
their labels where these name one, else as the model chooses. A model stands in (FunctionModel). What it
leaves alone: test_n1_link_left_alone.py; the competencies: test_n1_link_competency.py; where the model, the
account or the job fails: test_n1_link_provider.py; what changes meanwhile: test_n1_link_meanwhile.py."""

import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest

from app.db.concept_links import Holder
from app.pipeline import n1_link_batches
from tests.db.concept_rows import add_concept, confirm, merge
from tests.db.test_candidates import name
from tests.pipeline.n1_link_support import (
    MEASURE,
    NONE,
    REJECTED,
    Asked,
    Chooser,
    a_plan_of,
    choice,
    concepts_of,
    first_candidate,
    labels_linked,
    linked,
    links_of,
    new_label,
    sync,
)
from tests.pipeline.n1_support import n1_context, n1_runs
from tests.pipeline.provider_support import usage_rows
from tests.pipeline.test_run import CV, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures


async def test_a_known_label_is_linked_without_a_model(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    current = add_concept(sync, None, "Stromstärke")
    light = add_concept(sync, None, "Beleuchtung")
    name(sync, light, "Licht")
    document = await a_plan_of(
        connection, "die Stromstärke", titles=["Stromstärke", "\N{EN DASH}"], content=["Licht"]
    )

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    links = await links_of(connection, document)
    assert {(link.holder.kind, link.concept_id, link.mention_text) for link in links} == {
        ("decomposition", current, "die Stromstärke"), ("node", current, "Stromstärke"),
        ("statement", light, "Licht"),
    }  # fmt: skip
    assert {
        (link.origin, link.rule_id, link.method, link.candidate_rank, link.confidence, link.stale)
        for link in links
    } == {(CV + "orig_rule", "n1.label", CV + "meth_lookup", None, Decimal("0.9"), False)}
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result) == (
        "done",
        {
            "part": "link", "answered": False, "empty": [], "cut": [], "unformed": [], "too_long": [],
            "asked": 0, "made": 3,
            "competencies": 0, "areas": 0, "occupations": 0, "occupations_open": 0, "dropped": 0,
            "reasons": {},
            "counts": NONE | {"known": 2, "nameless": 1},
        },
    )  # fmt: skip
    assert await rows(connection, "SELECT count(*) FROM llm_usage") == [(0,)]


async def test_a_text_the_model_is_asked_about_is_linked_as_it_chooses(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    current = add_concept(sync, None, "Stromstärke")
    document = await a_plan_of(connection, "die Stromstärke im Haushalt", "Licht", titles=["Aufgaben"])

    def choose(entry: Asked) -> Any:
        if entry.text == "Aufgaben":
            return choice(entry)
        if entry.text == "Licht":
            return choice(entry, newLabel="Sichtbares Licht", granularity="topic")
        return choice(entry, candidate=1, mentionText="Stromstärke")

    model = Chooser(choose)
    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    # the document's order: the top's statements, then its units
    assert model.texts == [["die Stromstärke im Haushalt", "Licht", "Aufgaben"]]
    assert [(each.kinds, each.context) for each in model.asked[0]] == [
        ("Gegenstand", "Elektrik"), ("Gegenstand", "Elektrik"), ("Titel", "Elektrik"),
    ]  # fmt: skip
    chosen, proposed = sorted(
        await links_of(connection, document), key=lambda link: link.candidate_rank is None
    )
    assert (chosen.concept_id, chosen.candidate_rank, chosen.mention_text, chosen.confidence) == (
        current, 1, "Stromstärke", Decimal("0.7"),
    )  # fmt: skip
    assert (chosen.origin, chosen.rule_id, chosen.method) == (CV + "orig_model", None, CV + "meth_llmChoice")
    assert (proposed.candidate_rank, proposed.confidence) == (None, Decimal("0.5"))
    [(run_id,)] = await rows(connection, "SELECT id FROM extraction_run")
    assert await rows(
        connection,
        "SELECT id, pref_label, granularity_iri, origin_iri, method_iri, run_id, confidence FROM concept"
        " WHERE home_document_id = %s",
        document.id,
    ) == [
        (
            proposed.concept_id, "Sichtbares Licht", CV + "gran_topic", CV + "orig_model",
            CV + "meth_llmChoice", run_id, Decimal("0.5"),
        )
    ]  # fmt: skip
    [(_, result)] = await n1_runs(connection, document)
    assert (result["asked"], result["made"], result["counts"]) == (3, 2, NONE | {"linked": 2, "none": 1})
    [(job_id, progress)] = await rows(
        connection, "SELECT id, progress FROM job WHERE kind = 'interpret.link'"
    )
    assert progress == {"code": "interpret_link", "params": {"done": 3, "total": 3}}
    job = type("Job", (), {"id": job_id})
    assert await usage_rows(connection, job, "n1.link") == [(1, 1_100, False), ("held", 0)]
    assert await rows(connection, "SELECT prompt_version FROM extraction_run") == [("n1-link/1",)]

    # what names no concept is not paid for again
    again = Chooser()
    assert await linked(connection, document, n1_context(pool, tmp_path, again, database_url)) == "done"
    assert (again.asked, len(await n1_runs(connection, document))) == ([], 1)


@pytest.mark.parametrize("why", ["two", "a qualifier", "ambiguous", "one rejected"])
async def test_a_homonym_is_asked_not_guessed(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, why: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Bank")
    bank = add_concept(sync, None, "Bank", qualifier="Geldinstitut" if why != "ambiguous" else "")
    if why == "two":
        add_concept(sync, None, "Bank", qualifier="Möbel")
    if why == "ambiguous":
        name(sync, add_concept(sync, None, "Sitzbank"), "Bank", "ambiguous")
    if why == "one rejected":
        sync.execute("UPDATE concept SET qualifier = ''")
        add_concept(sync, document.id, "Bank", **REJECTED)

    def choose(entry: Asked) -> Any:
        [number] = [
            number for number, label in enumerate(entry.candidates, 1)
            if label in ("Bank", "Bank (Geldinstitut)")
        ]  # fmt: skip
        return choice(entry, candidate=number)

    model = Chooser(choose)
    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert model.texts == [["Bank"]]
    if why == "two":
        assert set(model.asked[0][0].candidates) == {"Bank (Geldinstitut)", "Bank (Möbel)"}
    assert [link.concept_id for link in await links_of(connection, document)] == [bank]


async def test_a_label_the_editors_led_to_a_qualified_concept_names_it(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Bank", "Geldhaus")
    bank = add_concept(sync, None, "Bank", qualifier="Geldinstitut")
    name(sync, bank, "Geldhaus")
    merge(sync, add_concept(sync, document.id, "Bank"), bank, uuid.uuid4())

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert {link.concept_id for link in await links_of(connection, document)} == {bank}


async def test_a_later_batch_sees_what_an_earlier_one_proposed(
    setup: Any, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    monkeypatch.setattr(n1_link_batches, "ENTRIES_PER_REQUEST", 1)
    document = await a_plan_of(connection, "Stromstärke", "die Stromstärke im Haushalt")
    model = Chooser(first_candidate)

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert [request[0].candidates for request in model.asked] == [(), ("Stromstärke",)]
    assert await concepts_of(connection, document.id) == ["Stromstärke"]
    assert len({link.concept_id for link in await links_of(connection, document)}) == 1


async def test_a_text_said_twice_is_asked_once(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "die Spannung", titles=["Spannung"])
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert [(each.text, each.kinds) for each in model.asked[0]] == [("die Spannung", "Gegenstand und Titel")]
    # each names it by its own words
    assert {(link.holder.kind, link.mention_text) for link in await links_of(connection, document)} == {
        ("decomposition", "die Spannung"), ("node", "Spannung"),
    }  # fmt: skip


async def test_a_new_label_lies_under_what_the_answer_names_and_changes_no_concept_of_all(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom im Haushalt", "Strom im Betrieb")
    above = add_concept(sync, None, "Strom")
    general = add_concept(sync, None, "Gewerbestrom")  # the search does not find it

    def choose(entry: Asked) -> Any:
        label = "Haushaltsstrom" if entry.text.endswith("Haushalt") else "Gewerbestrom"
        return choice(entry, newLabel=label, broader=entry.candidates.index("Strom") + 1)

    model = Chooser(choose)
    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert await concepts_of(connection, document.id) == ["Haushaltsstrom"]
    assert general in {link.concept_id for link in await links_of(connection, document)}
    assert await rows(
        connection,
        "SELECT c.pref_label, b.broader_id FROM concept_broader b JOIN concept c ON c.id = b.concept_id",
    ) == [("Haushaltsstrom", above)]


async def test_a_mention_of_several_concepts_links_each(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom und Spannung", operator=MEASURE)
    model = Chooser(
        lambda entry: [
            choice(entry, newLabel="Strom", mentionText="Strom"),
            choice(entry, newLabel="Spannung", mentionText="Spannung"),
            choice(entry, candidate=7),
        ]
    )

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert await labels_linked(connection, document) == {"Strom und Spannung": ["Spannung", "Strom"]}
    assert len(await links_of(connection, document, "expresses")) == 2
    [(_, result)] = await n1_runs(connection, document)
    assert (result["dropped"], result["reasons"]) == (1, {"unknown_candidate": 1})


async def test_a_proposal_confirmed_since_is_known_to_the_next_document(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    first = await a_plan_of(connection, "Spannung")
    assert await linked(connection, first, n1_context(pool, tmp_path, Chooser(new_label), database_url))
    [link] = await links_of(connection, first)
    confirm(sync, link.concept_id)
    second = await a_plan_of(connection, titles=["Spannung"])

    assert await linked(connection, second, n1_context(pool, tmp_path, None, database_url)) == "done"

    [found] = await links_of(connection, second)
    assert (found.concept_id, found.holder.kind) == (link.concept_id, Holder("node", found.holder.id).kind)
