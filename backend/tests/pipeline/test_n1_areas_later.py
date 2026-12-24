"""The rule n1.area (app/pipeline/n1_areas.py) on what changed since: a link decided on, a node renamed or of
another function, an area renamed, and a run whose plan is out of date. The rule itself: test_n1_areas.py."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest

from app.db.area_work import areas_due
from app.db.concepts import lock_concepts
from app.db.nodes import lock_tree
from app.db.runs import RunStart, start_run
from app.domain.wording import text_hash
from app.pipeline import n1_areas
from tests.db.concept_rows import add_concept, confirm
from tests.db.test_candidates import name
from tests.pipeline.n1_link_support import (
    Chooser,
    concepts_of,
    linked,
    links_of,
    sync,
)
from tests.pipeline.n1_support import n1_context, n1_runs
from tests.pipeline.test_n1_areas import JUDGING, areas, titled
from tests.pipeline.test_run import CV, a_document, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures


@pytest.mark.parametrize("decided", [("orig_rule", "rev_rejected"), ("orig_rule", "rev_confirmed")])
async def test_a_link_decided_on_stays_whatever_its_node_says_by_now(
    setup: Any, tmp_path: Path, database_url: str, decided: tuple[str, str]
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    first, second = await titled(connection, document, JUDGING, JUDGING)
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    before = await areas(connection, document)
    await connection.execute(
        "UPDATE concept_link SET origin_iri = %s, review_status_iri = %s WHERE node_id = %s",
        (*(CV + each for each in decided), first),
    )
    await connection.execute("UPDATE node SET original_title = 'Sachkompetenz' WHERE id = %s", (first,))
    await titled(connection, document, "Sachkompetenz")

    assert await linked(connection, document, context) == "done"

    now = await areas(connection, document)
    assert (now[first], now[second]) == (before[first], before[second])
    # its title counts all the same: that recurs
    assert await concepts_of(connection, document.id) == ["Sachkompetenz", JUDGING]


@pytest.mark.parametrize("change", ["title", "function"])
async def test_a_link_of_what_a_node_was_goes(
    setup: Any, tmp_path: Path, database_url: str, change: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    first, second = await titled(connection, document, JUDGING, JUDGING)
    context = n1_context(pool, tmp_path, Chooser(lambda entry: None), database_url)
    assert await linked(connection, document, context) == "done"
    await connection.execute(
        "UPDATE node SET original_title = 'Sachkompetenz' WHERE id = %s"
        if change == "title"
        else "UPDATE node SET function_iri = 'https://w3id.org/wlo/curriculum/vocab#fn_unit' WHERE id = %s",
        (first,),
    )

    assert await linked(connection, document, context) == "done"

    assert set(await areas(connection, document)) == {second}


async def test_a_title_changed_is_linked_to_the_area_it_names_now(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    first, *_ = await titled(connection, document, JUDGING, JUDGING, "Sachkompetenz", "Sachkompetenz")
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    await connection.execute("UPDATE node SET original_title = 'Sachkompetenz' WHERE id = %s", (first,))

    assert await linked(connection, document, context) == "done"

    [link] = [link for link in await links_of(connection, document, "inArea") if link.holder.id == first]
    assert (link.stale, link.text_hash) == (False, text_hash("Sachkompetenz"))
    [(label,)] = await rows(connection, "SELECT pref_label FROM concept WHERE id = %s", link.concept_id)
    assert label == "Sachkompetenz"


@pytest.mark.parametrize(
    ("before", "after"),
    [("2.1 Urteilskompetenz", JUDGING), ("1. Weltkrieg", "Weltkrieg"), ("Maße", "Masse")],
)
async def test_a_title_changed_as_its_hash_does_not_see_is_of_one_area_with_its_like(
    setup: Any, tmp_path: Path, database_url: str, before: str, after: str
) -> None:
    """A wording's hash drops every numbering and joins "ß" and "ss"; an area's key tells them apart."""
    pool, connection = setup
    document = await a_document(connection)
    await titled(connection, document, before, before)
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    await connection.execute(
        "UPDATE node SET original_title = %s WHERE document_id = %s", (after, document.id)
    )
    await titled(connection, document, after)

    assert await linked(connection, document, context) == "done"

    now = await areas(connection, document)
    assert (len(now), len(set(now.values()))) == (3, 1)
    [(label,)] = await rows(connection, "SELECT pref_label FROM concept WHERE id = ANY(%s)", [*now.values()])
    assert label == after


async def test_an_area_decided_on_does_not_keep_a_topic_from_its_content(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    """An area made a unit since: its title is due a content, whatever was decided on the area."""
    pool, connection = setup
    document = await a_document(connection)
    first, _ = await titled(connection, document, JUDGING, JUDGING)
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    await connection.execute("UPDATE concept_link SET review_status_iri = %s", (CV + "rev_confirmed",))
    await connection.execute("UPDATE node SET function_iri = %s WHERE id = %s", (CV + "fn_unit", first))
    content = add_concept(sync, None, JUDGING)

    assert await linked(connection, document, context) == "done"

    assert [link.concept_id for link in await links_of(connection, document)] == [content]


async def test_a_renamed_area_keeps_its_label_and_its_nodes(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    await titled(connection, document, JUDGING, JUDGING)
    context = n1_context(pool, tmp_path, None, database_url)
    assert await linked(connection, document, context) == "done"
    [(area,)] = await rows(connection, "SELECT id FROM concept")
    confirm(sync, area)
    sync.execute("UPDATE concept SET pref_label = 'Urteilen', label_key = 'urteilen' WHERE id = %s", (area,))
    name(sync, area, JUDGING, "hidden")
    await titled(connection, document, JUDGING)

    assert await linked(connection, document, context) == "done"

    assert set((await areas(connection, document)).values()) == {area}
    assert len(await areas(connection, document)) == 3
    assert await rows(connection, "SELECT pref_label FROM concept") == [("Urteilen",)]


async def test_many_titles_are_linked_in_several_transactions(
    setup: Any, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    monkeypatch.setattr(n1_areas, "TITLES_AT_ONCE", 2)
    document = await a_document(connection)
    titles = [f"Bereich {letter}" for letter in "ABC"]
    nodes = await titled(connection, document, *titles, *titles)

    assert await linked(connection, document, n1_context(pool, tmp_path, None, database_url)) == "done"

    assert set(await areas(connection, document)) == set(nodes)
    assert await concepts_of(connection, document.id) == titles
    [(_, result)] = await n1_runs(connection, document)
    assert result["areas"] == 6


def writing_to(pool: Any, document: Any) -> Any:
    """A transaction as the step's writer opens it, under the locks of the tree and the concepts."""

    @asynccontextmanager
    async def writing() -> AsyncIterator[psycopg.AsyncConnection]:
        async with pool.connection() as own, own.transaction():
            await lock_tree(own, document.id)
            await lock_concepts(own)
            yield own

    return writing


async def test_a_title_changed_since_the_plan_is_no_area(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    """It stands once by now: nothing is proposed for the one left."""
    pool, connection = setup
    document = await a_document(connection)
    _, changed = await titled(connection, document, JUDGING, JUDGING)
    due = await areas_due(connection, document.id)
    run = await start_run(connection, RunStart(document.id, None, None, "N1", None, None, None, None))
    await connection.execute("UPDATE node SET original_title = 'Sachen' WHERE id = %s", (changed,))

    assert await n1_areas.link_areas(writing_to(pool, document), document.id, run, due) == 0

    assert await concepts_of(connection, document.id) == []
    assert await areas(connection, document) == {}


async def test_two_workers_at_once_propose_an_area_once(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    """Of a run whose plan is out of date by the time it holds the locks nothing is made twice. What it pins
    ``propose`` and ``add_links`` see to by themselves, without the second look under the locks: that has the
    test before this one."""
    pool, connection = setup
    document = await a_document(connection)
    nodes = await titled(connection, document, JUDGING, JUDGING)
    due = await areas_due(connection, document.id)
    runs = [
        await start_run(connection, RunStart(document.id, None, None, "N1", None, None, None, None))
        for _ in range(2)
    ]

    made = await asyncio.gather(
        *(n1_areas.link_areas(writing_to(pool, document), document.id, run, due) for run in runs)
    )

    assert sorted(made) == [0, 2]
    assert await concepts_of(connection, document.id) == [JUDGING]
    assert set(await areas(connection, document)) == set(nodes)
