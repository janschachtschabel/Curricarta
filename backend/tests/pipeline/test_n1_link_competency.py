"""The competencies interpret.link makes by rule (plan M3b E5): of learners alone, one an operator and a
content, none the editors rejected."""

import uuid
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest

from app.db.concept_links import NewLink, add_links
from app.db.interpretation_review import set_link
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import add_conversion, add_document
from tests.pipeline.n1_link_support import (
    MEASURE,
    REJECTED,
    Chooser,
    a_plan_of,
    concepts_of,
    holder_of,
    labels_linked,
    linked,
    links_of,
    sync,
)
from tests.pipeline.n1_support import n1_context, n1_runs
from tests.pipeline.test_run import CV, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures


@pytest.mark.parametrize("addressee", ["addr_learner", "addr_educator"])
async def test_a_competency_is_made_for_learners_alone(
    setup: Any, tmp_path: Path, database_url: str, addressee: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE, addressee=addressee)

    assert await linked(connection, document, n1_context(pool, tmp_path, Chooser(), database_url)) == "done"

    [content] = await links_of(connection, document)
    [(_, result)] = await n1_runs(connection, document)
    if addressee != "addr_learner":
        assert await links_of(connection, document, "expresses") == []
        assert (result["competencies"], await concepts_of(connection, document.id)) == (0, ["Spannung"])
        return
    [competency] = await links_of(connection, document, "expresses")
    assert (competency.origin, competency.rule_id, competency.method, competency.confidence) == (
        CV + "orig_rule", "n1.competency", CV + "meth_pattern", Decimal("0.5"),
    )  # fmt: skip
    assert await rows(
        connection,
        "SELECT pref_label, concept_class, operator_iri, content_concept_id, rule_id FROM concept"
        " WHERE id = %s",
        competency.concept_id,
    ) == [("Spannung messen", "competency", MEASURE, content.concept_id, "n1.competency")]
    assert result["competencies"] == 1


async def test_a_decomposition_without_a_lemma_says_no_competency(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung")
    assert await linked(connection, document, n1_context(pool, tmp_path, Chooser(), database_url)) == "done"
    assert await links_of(connection, document, "expresses") == []


@pytest.mark.parametrize("standing", ["confirmed", "of a content merged since", "rejected", "merged"])
async def test_a_competency_there_is_none_to_make_again(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, standing: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)
    content = add_concept(sync, None, "Spannung")
    if standing == "of a content merged since":
        former = add_concept(sync, None, "Elektrische Spannung")
        there = add_competency(sync, None, former, operator_iri=MEASURE)
        merge(sync, former, content, uuid.uuid4())
    elif standing == "rejected":
        there = add_competency(sync, document.id, content, operator_iri=MEASURE, **REJECTED)
        add_competency(sync, None, content, operator_iri=MEASURE)  # nor does the confirmed one stand in
    else:
        there = add_competency(sync, None, content, operator_iri=MEASURE)
    if standing == "merged":
        own = add_competency(sync, document.id, content, operator_iri=MEASURE)
        merge(sync, own, there, uuid.uuid4())
    [before] = await rows(connection, "SELECT count(*) FROM concept")

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    expressed = [link.concept_id for link in await links_of(connection, document, "expresses")]
    assert expressed == ([] if standing == "rejected" else [there])
    assert await rows(connection, "SELECT count(*) FROM concept") == [before]
    # a start with nothing left to ask or to link leaves no run, a rejected competency among it: it is settled
    [(_, result)] = await n1_runs(connection, document)
    assert result["reasons"] == ({"competency_rejected": 1} if standing == "rejected" else {})
    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"
    assert len(await n1_runs(connection, document)) == 1


async def test_a_competency_whose_label_would_be_too_long_is_told_and_tried_no_more(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    label = "Strom " * 82 + "Strom"  # 497 signs, " messen" makes them too many
    add_concept(sync, None, label)
    document = await a_plan_of(connection, label, operator=MEASURE)

    for _ in range(2):
        assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["made"], result["reasons"]) == ("done", 1, {"competency_unnamed": 1})
    assert await links_of(connection, document, "expresses") == []


async def test_a_worker_without_a_model_still_makes_the_competencies_of_what_the_rules_link(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    add_concept(sync, None, "Strom")
    document = await a_plan_of(connection, "Strom", "Licht", operator=MEASURE)
    context = replace(n1_context(pool, tmp_path, None, database_url), model=None, llm=None)

    assert await linked(connection, document, context) == "model_not_configured"

    assert await labels_linked(connection, document) == {"Strom": ["Strom"]}
    assert len(await links_of(connection, document, "expresses")) == 1
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["failure"]) == ("failed", "model_not_configured")


async def test_a_competency_a_run_before_did_not_come_to_is_made(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)
    content = add_concept(sync, None, "Spannung")
    holder = await holder_of(connection, document, "Spannung")
    [(hashed,)] = await rows(connection, "SELECT text_hash FROM decomposition")
    link = NewLink(holder, "mentions", content, hashed, CV + "orig_model", CV + "meth_llmChoice")
    assert await add_links(connection, document.id, [link]) == 1

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert len(await links_of(connection, document, "expresses")) == 1


async def test_a_competency_another_document_proposes_is_not_taken(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    content = add_concept(sync, None, "Spannung")
    stranger = add_document(sync, add_conversion(sync, b"\x05" * 32))
    foreign = add_competency(sync, stranger, content, operator_iri=MEASURE)
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    [link] = await links_of(connection, document, "expresses")
    assert link.concept_id != foreign
    assert await concepts_of(connection, document.id) == ["Spannung messen"]


async def test_no_competency_is_made_of_a_content_rejected_since(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", "Strom", operator=MEASURE)
    rejected, stands = add_concept(sync, document.id, "Spannung"), add_concept(sync, None, "Strom")
    for text, concept in (("Spannung", rejected), ("Strom", stands)):
        holder = await holder_of(connection, document, text)
        [(hashed,)] = await rows(connection, "SELECT text_hash FROM decomposition WHERE id = %s", holder.id)
        link = NewLink(holder, "mentions", concept, hashed, CV + "orig_model", CV + "meth_llmChoice")
        assert await add_links(connection, document.id, [link]) == 1
    sync.execute("UPDATE concept SET review_status_iri = %s WHERE id = %s", (CV + "rev_rejected", rejected))

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    [expressed] = await links_of(connection, document, "expresses")
    assert expressed.holder == await holder_of(connection, document, "Strom")
    [(_, result)] = await n1_runs(connection, document)
    assert result["reasons"] == {"competency_rejected": 1}


async def expressed_labels(connection: psycopg.AsyncConnection, document: Any) -> list[str]:
    links = [link.concept_id for link in await links_of(connection, document, "expresses")]
    found = await rows(connection, "SELECT pref_label FROM concept WHERE id = ANY(%s) ORDER BY 1", links)
    return [label for (label,) in found]


async def test_a_content_a_person_put_in_place_of_another_gets_its_competency(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)
    add_concept(sync, None, "Spannung")
    force = add_concept(sync, None, "Kraft")
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    assert await expressed_labels(connection, document) == ["Spannung messen"]

    [wrong] = await links_of(connection, document)
    await set_link(connection, document.id, wrong.holder, force, replaces=(wrong.id, wrong.revision))
    assert await linked(connection, document, context) == "done"

    assert await expressed_labels(connection, document) == ["Kraft messen"]
    # what was proposed for the other stays, open: whether it is a concept is the editors' to say
    assert await concepts_of(connection, document.id) == ["Kraft messen", "Spannung messen"]
    before = len(await n1_runs(connection, document))
    assert await linked(connection, document, context) == "done"
    assert len(await n1_runs(connection, document)) == before


async def test_a_content_a_person_confirmed_or_added_gets_its_competency_beside_the_other(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)
    force, voltage = add_concept(sync, None, "Kraft"), add_concept(sync, None, "Spannung")
    context = n1_context(pool, tmp_path, None, database_url)
    holder = await holder_of(connection, document, "Spannung")
    await set_link(connection, document.id, holder, voltage, replaces=None)
    assert await linked(connection, document, context) == "done"
    assert await expressed_labels(connection, document) == ["Spannung messen"]
    [first] = await links_of(connection, document, "expresses")

    await set_link(connection, document.id, holder, force, replaces=None)
    assert await linked(connection, document, context) == "done"

    assert await expressed_labels(connection, document) == ["Kraft messen", "Spannung messen"]
    assert first in await links_of(connection, document, "expresses")


@pytest.mark.parametrize("decided", [("orig_human", "rev_proposed"), ("orig_rule", "rev_confirmed"),
                                     ("orig_rule", "rev_rejected")])  # fmt: skip
async def test_a_competency_a_person_decided_on_stays_whatever_the_content_is_by_now(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, decided: tuple[str, str]
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)
    add_concept(sync, None, "Spannung")
    force = add_concept(sync, None, "Kraft")
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    await connection.execute(
        "UPDATE concept_link SET origin_iri = %s, review_status_iri = %s,"
        " rule_id = CASE WHEN %s = 'orig_rule' THEN rule_id END WHERE relation = 'expresses'",
        (CV + decided[0], CV + decided[1], decided[0]),
    )
    before = await links_of(connection, document, "expresses")
    [wrong] = await links_of(connection, document)
    await set_link(connection, document.id, wrong.holder, force, replaces=(wrong.id, wrong.revision))

    assert await linked(connection, document, context) == "done"

    assert await links_of(connection, document, "expresses") == before
    assert len(await n1_runs(connection, document)) == 1


@pytest.mark.parametrize("since", ["its content rejected", "it rejected", "merged into another's"])
async def test_a_competency_linked_is_settled_whatever_becomes_of_the_concepts(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, since: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)
    voltage = add_concept(sync, document.id, "Spannung")
    context = n1_context(pool, tmp_path, None, database_url)
    if since == "merged into another's":  # the link names it, though its content is another
        force = add_competency(sync, None, add_concept(sync, None, "Kraft"), operator_iri=MEASURE)
        merge(sync, add_competency(sync, document.id, voltage, operator_iri=MEASURE), force, uuid.uuid4())
    assert await linked(connection, document, context) == "done"
    [link] = before = await links_of(connection, document, "expresses")
    if since != "merged into another's":
        sync.execute(
            "UPDATE concept SET review_status_iri = %s WHERE id = %s",
            (CV + "rev_rejected", voltage if since == "its content rejected" else link.concept_id),
        )

    assert await linked(connection, document, context) == "done"

    assert await links_of(connection, document, "expresses") == before
    assert len(await n1_runs(connection, document)) == 1


async def test_a_competency_is_as_sure_as_the_less_sure_of_its_two_parts(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", operator=MEASURE)
    add_concept(sync, None, "Spannung")  # linked by its label: 0.9
    await connection.execute("UPDATE decomposition SET confidence = 0.3")

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    [link] = await links_of(connection, document, "expresses")
    assert link.confidence == Decimal("0.3")
