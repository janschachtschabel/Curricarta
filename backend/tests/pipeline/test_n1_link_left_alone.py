"""What interpret.link leaves as it is (plan M3b E5): what a person decided on, what the editors rejected, and
what does not stand - and what it links anew, a title that changed."""

import uuid
from pathlib import Path
from typing import Any

import psycopg
import pytest

from app.db import concept_review
from app.db.concept_by_hand import link_by_label
from app.db.concept_links import Holder, NewLink, add_links
from app.db.interpretation_review import set_link
from app.db.nodes import write_subtree
from app.domain.wording import text_hash
from tests.db.concept_rows import add_concept, merge
from tests.db.test_nodes import node
from tests.pipeline.n1_link_support import (
    MEASURE,
    NONE,
    REJECTED,
    Chooser,
    a_plan_of,
    choice,
    concepts_of,
    first_candidate,
    holder_of,
    linked,
    links_of,
    meanwhile,
    sync,
)
from tests.pipeline.n1_support import n1_context, n1_runs
from tests.pipeline.test_run import CV, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures


async def test_a_rejected_concept_does_not_come_back(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Ampere", "die Ampere im Netz", "Volt")
    end = add_concept(sync, None, "Strom")
    refused = add_concept(sync, document.id, "Ampere", **REJECTED)
    # a label of the document's own that leads there, whatever that was merged into
    merge(sync, add_concept(sync, document.id, "Volt"), refused, uuid.uuid4())
    merge(sync, refused, end, uuid.uuid4())
    model = Chooser(lambda entry: choice(entry, newLabel="Ampere"))
    context = n1_context(pool, tmp_path, model, database_url)

    for _ in range(2):  # nor is it paid for again
        assert await linked(connection, document, context) == "done"

    assert model.texts == [["die Ampere im Netz"]]
    assert "Ampere" not in model.asked[0][0].candidates
    assert (await links_of(connection, document), await concepts_of(connection, document.id)) == (
        [], ["Ampere", "Volt"],
    )  # fmt: skip
    [(_, result)] = await n1_runs(connection, document)
    assert result["counts"] == NONE | {"rejected": 3}


async def test_what_a_person_decided_on_is_left_alone(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", "Licht", operator=MEASURE)
    voltage, wrong = add_concept(sync, None, "Spannung"), add_concept(sync, None, "Kraft")
    by_hand, _ = await set_link(
        connection, document.id, await holder_of(connection, document, "Spannung"), wrong, replaces=None
    )
    context = n1_context(pool, tmp_path, Chooser(), database_url)
    assert await linked(connection, document, context) == "done"
    await connection.execute(
        "UPDATE concept_link SET review_status_iri = %s WHERE id <> %s AND relation = 'mentions'",
        (CV + "rev_rejected", by_hand),
    )
    before = await links_of(connection, document)
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert (model.asked, await links_of(connection, document)) == ([], before)
    assert voltage not in {link.concept_id for link in before} and len(before) == 2
    # the content set by hand says a competency; the one rejected says none, nor any longer
    [expressed] = await links_of(connection, document, "expresses")
    assert expressed.holder == await holder_of(connection, document, "Spannung")
    assert await rows(connection, "SELECT pref_label FROM concept WHERE id = %s", expressed.concept_id) == [
        ("Kraft messen",)
    ]


async def test_a_run_leaves_the_concept_proposed_by_hand(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung", "Potenzial")
    holder = await holder_of(connection, document, "Spannung")
    by_hand, _ = await link_by_label(connection, document.id, holder, "Potenzial", replaces=None)
    concepts = "SELECT * FROM concept"
    before = await rows(connection, concepts)
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    # neither the text it was set for nor the other, which its label names, is asked about
    assert (model.asked, await rows(connection, concepts)) == ([], before)
    links = {link.holder: link for link in await links_of(connection, document)}
    assert len(links) == 2 and {link.concept_id for link in links.values()} == {before[0][0]}
    assert (links[holder].id, links[holder].origin, links[holder].revision) == (by_hand, CV + "orig_human", 1)


async def test_a_title_changed_since_is_linked_anew_in_place_of_what_it_said(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, titles=["Spannung", "Licht"])
    voltage = add_concept(sync, None, "Spannung")
    context = n1_context(pool, tmp_path, Chooser(lambda entry: choice(entry)), database_url)
    [(unit,)] = await rows(connection, "SELECT id FROM node WHERE original_title = 'Spannung'")
    assert await linked(connection, document, context) == "done"
    assert [link.concept_id for link in await links_of(connection, document)] == [voltage]

    current = add_concept(sync, None, "Strom")
    await connection.execute("UPDATE node SET original_title = 'Strom' WHERE id = %s", (unit,))
    assert await linked(connection, document, context) == "done"
    [link] = await links_of(connection, document)
    assert (link.concept_id, link.stale, link.text_hash) == (current, False, text_hash("Strom"))

    await connection.execute("UPDATE node SET original_title = 'Aufgaben' WHERE id = %s", (unit,))
    assert await linked(connection, document, context) == "done"  # it names none by now
    assert await links_of(connection, document) == []


async def test_a_rejected_node_and_an_area_s_title_are_not_linked(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, titles=["Licht"])
    await write_subtree(
        connection, document.id, node("fn_unit", original_title="Schatten", review_status=CV + "rev_rejected")
    )
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert model.texts == [["Licht"]]


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE decomposition SET review_status_iri = %(rejected)s",
        "UPDATE decomposition SET text_hash = repeat('0', 64)",
        "UPDATE statement SET review_status_iri = %(rejected)s WHERE statement_kind_iri <> %(content)s",
    ],
    ids=["rejected", "of another wording", "of a rejected statement"],
)
async def test_a_decomposition_that_does_not_stand_is_not_linked(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, change: Any
) -> None:
    pool, connection = setup
    voltage = add_concept(sync, None, "Spannung")
    document = await a_plan_of(connection, "Strom", "Spannung", operator=MEASURE)
    holder = await holder_of(connection, document, "Spannung")
    [(hashed,)] = await rows(connection, "SELECT text_hash FROM decomposition WHERE id = %s", holder.id)
    link = NewLink(holder, "mentions", voltage, hashed, CV + "orig_model", CV + "meth_llmChoice")
    assert await add_links(connection, document.id, [link]) == 1
    values = {"rejected": CV + "rev_rejected", "content": CV + "kind_content"}
    await connection.execute(change, values)
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert (model.asked, await n1_runs(connection, document)) == ([], [])  # nor is a competency made


async def test_a_rejected_statement_of_content_is_not_linked(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, content=["Licht", "Schatten"])
    await connection.execute(
        "UPDATE statement SET review_status_iri = %s WHERE verbatim = 'Schatten'", (CV + "rev_rejected",)
    )
    model = Chooser()
    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"
    assert model.texts == [["Licht"]]


@pytest.mark.parametrize("decided", [("orig_human", "rev_proposed"), ("orig_model", "rev_rejected")])
async def test_a_link_a_person_set_or_rejected_settles_its_holder_whatever_that_reads_by_now(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, decided: tuple[str, str]
) -> None:
    pool, connection = setup
    voltage = add_concept(sync, None, "Spannung")
    document = await a_plan_of(connection, "Spannung", titles=["Spannung"], operator=MEASURE)
    [(unit,)] = await rows(connection, "SELECT id FROM node WHERE original_title = 'Spannung'")
    [(hashed,)] = await rows(connection, "SELECT text_hash FROM decomposition")
    held = [
        (Holder("node", unit), text_hash("Spannung")),
        (await holder_of(connection, document, "Spannung"), hashed),
    ]
    links = [
        NewLink(holder, "mentions", voltage, read, CV + "orig_model", CV + "meth_llmChoice")
        for holder, read in held
    ]
    assert await add_links(connection, document.id, links) == 2
    await connection.execute(
        "UPDATE concept_link SET origin_iri = %s, review_status_iri = %s", [CV + each for each in decided]
    )
    await connection.execute("UPDATE node SET original_title = 'Kraft' WHERE id = %s", (unit,))
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert model.asked == []
    assert len(await links_of(connection, document)) == 2
    # by hand is still a content linked, and says its competency; one rejected leaves nothing to do
    expected = 1 if decided[0] == "orig_human" else 0
    assert len(await links_of(connection, document, "expresses")) == expected
    assert len(await n1_runs(connection, document)) == expected


async def test_a_decomposition_a_person_wrote_is_linked_as_a_run_s(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    add_concept(sync, None, "Spannung")
    document = await a_plan_of(connection, "Spannung", "Licht", operator=MEASURE)
    await connection.execute(
        "UPDATE decomposition SET origin_iri = %s, review_status_iri = %s",
        (CV + "orig_human", CV + "rev_confirmed"),
    )
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert model.texts == [["Licht"]]
    assert len(await links_of(connection, document)) == 2
    assert len(await links_of(connection, document, "expresses")) == 2


async def test_a_text_noted_to_name_none_is_linked_once_a_concept_bears_its_label(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Spannung")
    model = Chooser(choice)
    context = n1_context(pool, tmp_path, model, database_url)
    assert await linked(connection, document, context) == "done"
    assert await links_of(connection, document) == []

    voltage = add_concept(sync, None, "Spannung")
    assert await linked(connection, document, context) == "done"

    assert (len(model.asked), [link.concept_id for link in await links_of(connection, document)]) == (
        1, [voltage],
    )  # fmt: skip


@pytest.mark.parametrize("by", ["candidate", "label"])
async def test_a_text_that_named_a_rejected_concept_is_asked_again_once_that_is_open_again(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, by: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom im Netz")
    refused = add_concept(sync, document.id, "Strom")

    async def reject() -> None:
        [(revision,)] = await rows(connection, "SELECT revision FROM concept WHERE id = %s", refused)
        await concept_review.reject(connection, {refused: revision})

    model = Chooser(first_candidate if by == "candidate" else lambda entry: choice(entry, newLabel="Strom"))
    context = n1_context(pool, tmp_path, meanwhile(model, reject), database_url)
    for _ in range(2):  # not asked again while the rejection stands
        assert await linked(connection, document, context) == "done"
    assert (len(model.asked), await links_of(connection, document)) == (1, [])

    [(revision,)] = await rows(connection, "SELECT revision FROM concept WHERE id = %s", refused)
    await concept_review.reopen(connection, {refused: revision})
    assert await linked(connection, document, context) == "done"

    assert len(model.asked) == 2
    assert [link.concept_id for link in await links_of(connection, document)] == [refused]
