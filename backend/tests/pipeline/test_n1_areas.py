"""The rule n1.area of interpret.link (plan M3c E1; app/pipeline/n1_areas.py): the titles of areas that recur
in a document become area concepts, their nodes linked to them, no model asked - and what a person decided on
stays (more of it: test_n1_areas_later.py). What the table takes: tests/db/test_area_links.py."""

from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from app.db import concept_review
from app.db.concept_links import Holder
from app.db.interpretation_status import linked_titles
from app.db.nodes import write_subtree
from tests.db.concept_rows import add_concept, merge
from tests.db.test_candidates import name
from tests.db.test_nodes import node
from tests.pipeline.n1_link_support import (
    NONE,
    Chooser,
    a_plan_of,
    concepts_of,
    linked,
    links_of,
    meanwhile,
    sync,
)
from tests.pipeline.n1_support import n1_context, n1_runs
from tests.pipeline.test_run import CV, a_document, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures

JUDGING = "Urteilskompetenz"
AREA = {"concept_class": "area"}
REJECTED = {"review_status_iri": CV + "rev_rejected"}


async def titled(
    connection: psycopg.AsyncConnection, document: Any, *titles: str, function: str = "fn_area", **more: Any
) -> list[UUID]:
    """Nodes of these titles at the document's end, each an area unless said."""
    return [
        await write_subtree(connection, document.id, node(function, original_title=title, **more))
        for title in titles
    ]


async def areas(connection: psycopg.AsyncConnection, document: Any) -> dict[UUID, UUID]:
    """The area each node is linked to."""
    return {link.holder.id: link.concept_id for link in await links_of(connection, document, "inArea")}


async def test_a_title_that_recurs_becomes_an_area(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_document(connection)
    first, second, _ = await titled(
        connection, document, "Urteils\N{SOFT HYPHEN}kompetenz", "die URTEILSKOMPETENZ", "Sachen"
    )

    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"

    [(concept, *said)] = await rows(
        connection,
        "SELECT c.id, c.concept_class, c.pref_label, c.origin_iri, c.rule_id, c.method_iri,"
        " c.review_status_iri, c.confidence, c.run_id = r.id FROM concept c, extraction_run r"
        " WHERE c.home_document_id = %s",
        document.id,
    )
    proposed = CV + "rev_proposed"
    assert said == [
        "area", JUDGING, CV + "orig_rule", "n1.area", CV + "meth_pattern", proposed, Decimal("0.9"), True,
    ]  # fmt: skip
    links = await links_of(connection, document, "inArea")
    assert {link.holder: link.mention_text for link in links} == {
        Holder("node", first): "Urteils\N{SOFT HYPHEN}kompetenz",
        Holder("node", second): "die URTEILSKOMPETENZ",
    }  # fmt: skip
    assert {
        (link.concept_id, link.origin, link.rule_id, link.method, link.review_status, link.stale)
        for link in links
    } == {(concept, CV + "orig_rule", "n1.area", CV + "meth_pattern", proposed, False)}
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["areas"], result["made"], result["counts"]) == ("done", 2, 0, NONE)
    # to review, as a title linked to a content is
    assert set((await linked_titles(connection, document.id)).unreviewed) == {first, second}

    # a second start finds nothing to do
    assert await linked(connection, document, context) == "done"
    assert len(await n1_runs(connection, document)) == 1


async def test_a_title_that_stands_once_does_not(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_document(connection)
    await titled(
        connection, document, JUDGING, "Sachkompetenz", "\N{EN DASH}", "\N{EN DASH}", "x " * 300, "x " * 300
    )
    await titled(connection, document, "2", "2", "2.1", "2.1")  # nor do digits alone name an area
    await titled(connection, document, JUDGING, review_status=CV + "rev_rejected")
    add_to_another = await a_document(connection)
    await titled(connection, add_to_another, JUDGING)

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert await concepts_of(connection, document.id) == []
    assert await n1_runs(connection, document) == []


async def test_titles_of_several_sections_are_one_area(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_document(connection)
    nodes = await titled(connection, document, "2.1 Urteilskompetenz", "3.1.2. Urteilskompetenz", JUDGING)

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert set(await areas(connection, document)) == set(nodes)
    assert await concepts_of(connection, document.id) == [JUDGING]


async def test_a_unit_of_the_same_title_is_no_area(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, titles=[JUDGING])
    [area] = await titled(connection, document, JUDGING)
    model = Chooser(lambda entry: None)
    context = n1_context(pool, tmp_path, model, database_url)

    assert await linked(connection, document, context) == "done"
    assert await concepts_of(connection, document.id) == []

    [again] = await titled(connection, document, JUDGING)
    assert await linked(connection, document, context) == "done"
    assert set(await areas(connection, document)) == {area, again}


async def test_a_confirmed_area_is_taken_at_its_first_node(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    judging = add_concept(sync, None, JUDGING, **AREA)
    methods = add_concept(sync, None, "Methodenkompetenz", **AREA)
    name(sync, methods, "Methoden")
    add_concept(sync, None, "Sachkompetenz")  # a content of an area's title is none
    document = await a_document(connection)
    first, second, _ = await titled(connection, document, JUDGING, "Methoden", "Sachkompetenz")

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert await areas(connection, document) == {first: judging, second: methods}
    assert await concepts_of(connection, document.id) == []


async def test_a_confirmed_area_goes_before_the_document_s_own_proposal(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    add_concept(sync, document.id, JUDGING, **AREA)
    judging = add_concept(sync, None, JUDGING, **AREA)
    [only] = await titled(connection, document, JUDGING)

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert await areas(connection, document) == {only: judging}


async def test_another_document_s_proposal_is_not_taken(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    other = await a_document(connection)
    foreign = add_concept(sync, other.id, JUDGING, **AREA)
    document = await a_document(connection)
    nodes = await titled(connection, document, JUDGING)
    context = n1_context(pool, tmp_path, None, database_url)

    assert await linked(connection, document, context) == "done"
    assert await areas(connection, document) == {}

    # merged into a confirmed one, its label leads there
    target = add_concept(sync, None, "Urteilen", **AREA)
    merge(sync, foreign, target, uuid4())
    assert await linked(connection, document, context) == "done"
    assert await areas(connection, document) == {nodes[0]: target}


async def test_only_areas_due_is_work_enough(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_document(connection)
    await titled(connection, document, JUDGING, JUDGING)
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert (model.asked, len(await areas(connection, document))) == ([], 2)
    [(outcome, result)] = await n1_runs(connection, document)
    assert (outcome, result["asked"], result["areas"]) == ("done", 0, 2)


async def test_no_model_is_needed_for_areas(setup: Any, tmp_path: Path, database_url: str) -> None:
    """Where one is needed for the rest, the areas are made before it is missed."""
    pool, connection = setup
    document = await a_plan_of(connection, "Strom")
    await titled(connection, document, JUDGING, JUDGING)

    ended = await linked(connection, document, n1_context(pool, tmp_path, None, database_url))

    assert ended != "done"
    assert len(await areas(connection, document)) == 2


async def test_areas_come_before_the_first_request(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom")
    await titled(connection, document, JUDGING, JUDGING)
    seen: list[int] = []

    async def look() -> None:
        seen.append(len(await areas(connection, document)))

    model = Chooser()
    context = n1_context(pool, tmp_path, meanwhile(model, look), database_url)
    assert await linked(connection, document, context) == "done"

    assert seen == [2]


async def test_a_rejected_area_is_not_made_again(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    await titled(connection, document, JUDGING, JUDGING)
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    [(area, revision)] = await rows(connection, "SELECT id, revision FROM concept")
    await concept_review.reject(connection, {area: revision})
    before = await areas(connection, document)

    await titled(connection, document, JUDGING)
    assert await linked(connection, document, context) == "done"
    # nor is one confirmed for another document since put in the place of what was turned down here
    add_concept(sync, None, JUDGING, **AREA)
    assert await linked(connection, document, context) == "done"

    assert await areas(connection, document) == before
    assert await concepts_of(connection, document.id) == [JUDGING]
    assert len(await n1_runs(connection, document)) == 1


async def test_a_rejected_area_s_other_name_is_not_proposed(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    name(sync, add_concept(sync, document.id, "Urteilen", **AREA, **REJECTED), JUDGING)
    await titled(connection, document, JUDGING, JUDGING)

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert await concepts_of(connection, document.id) == ["Urteilen"]
    assert await n1_runs(connection, document) == []


async def test_a_proposal_alone_makes_no_area_of_a_title_that_stands_once(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    area = add_concept(sync, document.id, JUDGING, **AREA)
    await titled(connection, document, JUDGING)
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    assert await areas(connection, document) == {}

    await titled(connection, document, JUDGING)
    assert await linked(connection, document, context) == "done"
    assert list((await areas(connection, document)).values()) == [area, area]
