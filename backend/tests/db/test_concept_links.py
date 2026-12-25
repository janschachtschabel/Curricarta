"""The links of nodes, statements and decompositions to the concepts (app/db/concept_links.py; plan M3b B2):
written where their text still reads as it did, once however many write them, and never against the locks of
a review of the concepts."""

import asyncio
import uuid
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.concept_links import Holder, NewLink, add_links
from app.db.concepts import lock_concepts
from app.db.interpretations import interpretation_of
from app.db.nodes import lock_tree
from app.db.source_queries import SERVICE
from app.db.statement_editing import edit_statement
from app.domain.wording import text_hash
from tests.db.concept_rows import add_competency, add_concept
from tests.db.l1 import add_conversion, add_document
from tests.db.test_decompositions import (
    CONFIRMED,
    MEASURE,
    WORDING,
    decomposed,
    mentions,
    reworded,
    statement_id,
    sync,
)
from tests.db.test_editing import document, one
from tests.db.test_freeze import ready
from tests.db.test_nodes import CV, connection, owner, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with test_decompositions


async def test_links_are_written_where_their_text_reads_as_it_did(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    target = await decomposed(connection, document, WORDING, MEASURE)
    (first,) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    checking = await statement_id(connection, document.id, "Sie prüfen.")
    concept = add_concept(sync, document.id)
    links = [
        mentions(Holder("node", top), concept, "Optik"),
        mentions(Holder("statement", checking), concept, "Sie prüfen."),
        mentions(Holder("decomposition", first.id), concept, WORDING),
    ]
    changed = [
        mentions(Holder("node", top), concept, "Mechanik"),
        mentions(Holder("statement", target), concept, "Sie wiegen."),
        mentions(Holder("decomposition", first.id), concept, "Sie wiegen."),
        mentions(Holder("statement", uuid.uuid4()), concept, WORDING),
    ]

    assert await add_links(connection, document.id, changed) == 0
    assert await add_links(connection, document.id, [*links, links[0]]) == 3
    assert await add_links(connection, document.id, links) == 0  # there already
    assert await add_links(connection, document.id, []) == 0

    read = await interpretation_of(connection, document.id, SERVICE)
    assert {link.holder for link in read.links} == {links[0].holder, links[1].holder}
    assert not any(link.stale for link in read.links)
    of_one = await interpretation_of(connection, document.id, SERVICE, statement_ids=[checking])
    assert (of_one.decompositions, [link.holder for link in of_one.links]) == ((), [links[1].holder])

    # texts changed: every link still there says so, and a decomposition of the old wording takes none
    await reworded(connection, document, target, "Sie messen genau.")
    await reworded(connection, document, checking, "Sie prüfen genau.")
    await connection.execute("UPDATE node SET original_title = 'Mechanik' WHERE id = %s", (top,))
    read = await interpretation_of(connection, document.id, SERVICE)
    assert [link.stale for link in (*read.links, *read.decompositions[0].links)] == [True] * 3
    other = add_concept(sync, document.id, "Strom")
    late = mentions(Holder("decomposition", first.id), other, WORDING)
    assert await add_links(connection, document.id, [late]) == 0


async def test_a_competency_is_expressed_for_learners_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    target = await decomposed(connection, document, WORDING, MEASURE)
    (first,) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    competency = add_competency(sync, document.id, add_concept(sync, document.id))
    link = NewLink(
        Holder("decomposition", first.id), "expresses", competency, text_hash(WORDING),
        origin=CV + "orig_rule", rule_id="n1.competency", method=CV + "meth_pattern",
    )  # fmt: skip
    assert await add_links(connection, document.id, [link]) == 1

    # changed since, by the editors of the draft: what stands stays and says it applies no more
    (revision,) = await one(connection, "SELECT revision FROM statement WHERE id = %s", target)
    revision = await edit_statement(
        connection, owner(document), target, revision, {"addressees": [CV + "addr_educator"]}
    )
    (now,) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    assert (now.applies, now.stale, [each.applies for each in now.links]) == (True, False, [False])

    # and none is written, nor does the batch it is in fail
    await connection.execute("DELETE FROM concept_link")
    assert await add_links(connection, document.id, [link]) == 0
    assert revision is not None
    await edit_statement(
        connection, owner(document), target, revision, {"statement_kind": CV + "kind_content"}
    )
    (now,) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    assert (now.applies, now.stale) == (False, False)


async def test_a_proposal_of_another_document_is_no_concept_to_link(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    concept = add_concept(sync, add_document(sync, add_conversion(sync, b"\x05" * 32)))

    with pytest.raises(errors.CheckViolation) as error:
        await add_links(connection, document.id, [mentions(Holder("node", top), concept, "Optik")])

    assert error.value.diag.constraint_name == "concept_link_home_fits"


async def test_links_wait_for_a_review_of_the_concepts_before_a_row_is_locked(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    # the review changes the two concepts the other way round than the links name them: without the
    # concepts' lock first, each of the two would hold what the other waits for
    top = await ready(connection, document)
    first, second = add_concept(sync, document.id, "Strom"), add_concept(sync, document.id, "Spannung")
    change = "UPDATE concept SET iri = 'https://example.org/concept/' || id, home_document_id = NULL," \
        " review_status_iri = %s WHERE id = %s"  # fmt: skip
    links = [mentions(Holder("node", top), concept, "Optik") for concept in (first, second)]
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as review,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with review.transaction():
            await lock_concepts(review)
            await review.execute(change, (CONFIRMED, second))
            waiting = asyncio.create_task(add_links(connection, document.id, links))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
            await review.execute(change, (CONFIRMED, first))
        assert await waiting == 2


async def test_a_link_waits_for_an_edit_and_reads_what_it_left(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    target = await statement_id(connection, document.id, WORDING)
    link = mentions(Holder("statement", target), add_concept(sync, document.id), WORDING)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as editing,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with editing.transaction():
            await reworded(editing, document, target, "Sie messen genau.")
            waiting = asyncio.create_task(add_links(connection, document.id, [link]))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 0


async def test_two_link_writers_name_a_concept_once(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    link = mentions(Holder("node", top), add_concept(sync, document.id), "Optik")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await lock_tree(other, document.id)
            assert await add_links(other, document.id, [link]) == 1
            waiting = asyncio.create_task(add_links(connection, document.id, [link]))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 0
