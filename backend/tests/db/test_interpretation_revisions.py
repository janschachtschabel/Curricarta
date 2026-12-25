"""An interpretation taken over past a revision nobody interpreted (app/db/interpretation_copy.py; plan M3b
B2, V15): the nearest revision that read the same tells it, the rejected proposals come once, and nothing
comes from a document of another owner."""

import asyncio
import uuid
from typing import Any

import psycopg
import pytest

from app.db.concept_links import Holder, NewLink, add_links
from app.db.decompositions import MODEL, NewDecomposition, due_statements
from app.db.freezing import freeze
from app.db.interpretation_copy import adopt_interpretation
from app.db.interpretations import interpretation_of
from app.db.nodes import lock_tree
from app.db.source_queries import SERVICE
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import add_conversion
from tests.db.test_decompositions import (
    CONFIRMED,
    REJECTED,
    WORDING,
    Copy,
    decomposed,
    mentions,
    reworded,
    statement_id,
    sync,
)
from tests.db.test_editing import document, one
from tests.db.test_freeze import BASE, checked
from tests.db.test_interpretation_copy import copied, frozen
from tests.db.test_nodes import CV, connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with test_decompositions


async def next_revision(connection: psycopg.AsyncConnection, document: Any) -> Copy:
    """The document's draft copy frozen as it is."""
    copy = await copied(connection, document)
    await freeze_it(connection, copy)
    return copy


async def freeze_it(connection: psycopg.AsyncConnection, copy: Copy) -> None:
    # an anchor of a wording changed is found again
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = %s, match_kind_iri = %s WHERE document_id = %s",
        (CV + "MatchKinds", CV + "match_exact", copy.id),
    )
    await checked(connection, copy)
    await freeze(connection, copy.id, BASE, accept_violations=False)


async def test_decisions_outlive_a_revision_nobody_interpreted(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    concept = add_concept(sync, document.id, "Licht")
    dropped = add_concept(sync, document.id, "Volt", review_status_iri=REJECTED)
    first = (await interpretation_of(connection, document.id, SERVICE)).decompositions[0]
    links = [mentions(Holder("node", top), concept, "Optik"),
             mentions(Holder("decomposition", first.id), concept, WORDING)]  # fmt: skip
    assert await add_links(connection, document.id, links) == 2
    for table in ("decomposition", "concept_link"):
        await connection.execute(f"UPDATE {table} SET review_status_iri = %s", (CONFIRMED,))  # noqa: S608
    third = await copied(connection, await next_revision(connection, document))

    assert await adopt_interpretation(connection, third.id) == 4

    read = await interpretation_of(connection, third.id, SERVICE)
    assert {each.review_status for each in read.decompositions} == {CONFIRMED}
    assert [link.review_status for link in read.links] == [CONFIRMED]
    assert await due_statements(connection, third.id) == []
    cursor = await connection.execute(
        "SELECT pref_label, review_status_iri FROM concept WHERE home_document_id = %s ORDER BY 1",
        (third.id,),
    )
    assert await cursor.fetchall() == [("Licht", CV + "rev_proposed"), ("Volt", REJECTED)]
    assert dropped != concept


async def test_the_nearest_revision_that_reads_the_same_tells(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    old, new = add_concept(sync, None, "Licht"), add_concept(sync, None, "Optik")
    assert await add_links(connection, document.id, [mentions(Holder("node", top), old, "Optik")]) == 1
    second = await copied(connection, document)
    other = await statement_id(connection, second.id, "Sie prüfen.")
    await reworded(connection, second, other, "Sie testen.")
    await decomposed(connection, second, "Sie testen.", NewDecomposition("testen", None))
    await decomposed(connection, second, WORDING, NewDecomposition("wiegen", None))
    (node,) = await one(
        connection, "SELECT id FROM node WHERE document_id = %s AND parent_id IS NULL", second.id
    )
    assert await add_links(connection, second.id, [mentions(Holder("node", node), new, "Optik")]) == 1
    await freeze_it(connection, second)
    third = await copied(connection, second)
    # worded as in the first revision again
    await reworded(connection, third, await statement_id(connection, third.id, "Sie testen."), "Sie prüfen.")

    assert await adopt_interpretation(connection, third.id) == 3

    read = await interpretation_of(connection, third.id, SERVICE)
    assert sorted(str(each.action_text) for each in read.decompositions) == ["messen", "wiegen"]
    assert [link.concept_id for link in read.links] == [new]


async def test_a_review_of_an_older_revision_is_waited_for(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    await frozen(connection, document)
    third = await copied(connection, await next_revision(connection, document))
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as reviewing,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with reviewing.transaction():
            await lock_tree(reviewing, document.id)
            await reviewing.execute("UPDATE decomposition SET review_status_iri = %s", (CONFIRMED,))
            waiting = asyncio.create_task(adopt_interpretation(connection, third.id))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 2
    read = await interpretation_of(connection, third.id, SERVICE)
    assert {each.review_status for each in read.decompositions} == {CONFIRMED}


@pytest.mark.parametrize(
    "change",
    ["UPDATE document SET owner_id = %(owner)s WHERE id = %(copy)s",
     "UPDATE document SET source_id = %(source)s WHERE id = %(copy)s"],
    ids=["owner", "entry"],
)  # fmt: skip
async def test_nothing_comes_from_a_document_of_another_owner_or_entry(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, change: str
) -> None:
    # a copy keeps its owner and entry, so every reader of it reads what it copies; were it otherwise, the
    # labels and texts there would be read by those who may not
    await frozen(connection, document)
    copy = await copied(connection, document)
    await connection.execute(change, add_conversion(sync, b"\x07" * 32) | {"copy": copy.id})

    assert await adopt_interpretation(connection, copy.id) == 0


async def test_a_node_rejected_in_the_copy_takes_no_link(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    link = mentions(Holder("node", top), add_concept(sync, None, "Licht"), "Optik")
    assert await add_links(connection, document.id, [link]) == 1
    copy = await copied(connection, document)
    await connection.execute(
        "UPDATE node SET review_status_iri = %s WHERE document_id = %s", (REJECTED, copy.id)
    )

    assert await adopt_interpretation(connection, copy.id) == 2  # the statements' decompositions
    assert (await interpretation_of(connection, copy.id, SERVICE)).links == ()


async def test_of_competencies_that_became_one_the_rejected_one_tells(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    (first, _) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    kept, merged = add_concept(sync, document.id, "Licht"), add_concept(sync, document.id, "Strahlen")
    linked = add_competency(sync, document.id, kept)
    add_competency(sync, document.id, merged, review_status_iri=REJECTED)
    merge(sync, merged, kept, uuid.uuid4())
    holder = Holder("decomposition", first.id)
    assert first.text_hash is not None
    link = NewLink(holder, "expresses", linked, first.text_hash, MODEL, CV + "meth_llmChoice")
    assert await add_links(connection, document.id, [link]) == 1
    copy = await copied(connection, document)

    await adopt_interpretation(connection, copy.id)

    cursor = await connection.execute(
        "SELECT concept_class, review_status_iri FROM concept WHERE home_document_id = %s ORDER BY 1",
        (copy.id,),
    )
    assert await cursor.fetchall() == [("competency", REJECTED), ("content", CV + "rev_proposed")]


async def rejected_in(connection: psycopg.AsyncConnection, document_id: uuid.UUID) -> list[str]:
    cursor = await connection.execute(
        "SELECT pref_label FROM concept WHERE home_document_id = %s AND review_status_iri = %s ORDER BY 1",
        (document_id, REJECTED),
    )
    return [label for (label,) in await cursor.fetchall()]


async def test_a_rejected_proposal_confirmed_elsewhere_since_does_not_come_along(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    add_concept(sync, document.id, "Volt", review_status_iri=REJECTED)
    add_concept(sync, document.id, "Ampere", review_status_iri=REJECTED)
    add_concept(sync, document.id, "Ohm", review_status_iri=REJECTED)
    content = add_concept(sync, None, "Strom")
    add_competency(sync, document.id, content, review_status_iri=REJECTED)
    # confirmed out of another document meanwhile: by its label, another of its names, its parts
    add_concept(sync, None, "Volt")
    sync.execute(
        "INSERT INTO concept_label (concept_id, label, label_key, role)"
        " VALUES (%s, 'Ampere', 'ampere', 'alt')",
        (content,),
    )
    add_competency(sync, None, content)
    copy = await copied(connection, document)

    await adopt_interpretation(connection, copy.id)

    assert await rejected_in(connection, copy.id) == ["Ohm"]


async def test_the_rejected_proposals_are_brought_once(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    content = add_concept(sync, document.id, "Volt", review_status_iri=REJECTED)
    add_competency(sync, document.id, content, review_status_iri=REJECTED)
    copy = await copied(connection, document)
    await adopt_interpretation(connection, copy.id)
    assert await rejected_in(connection, copy.id) == ["Stromstärke anwenden", "Volt"]
    brought = (
        "SELECT array_agg((id, content_concept_id, revision, updated_at)::text ORDER BY id) FROM concept"
    )
    before = sync.execute(brought).fetchone()

    assert await adopt_interpretation(connection, copy.id) == 0
    assert sync.execute(brought).fetchone() == before
    (of,) = await one(
        connection,
        "SELECT c.home_document_id FROM concept k JOIN concept c ON c.id = k.content_concept_id"
        " WHERE k.home_document_id = %s",
        copy.id,
    )
    assert of == copy.id
