"""A draft copy's interpretation, taken over from the revision it copies (app/db/interpretation_copy.py; plan
M3b B2, V15): where a statement or a node still reads the same, with what people decided - the concepts
proposed in that revision proposed in the copy, as no document names another's proposals."""

import asyncio
import uuid
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from app.db.area_work import areas_due
from app.db.concept_links import Holder, NewLink, add_links
from app.db.decompositions import due_statements, empty_answer
from app.db.draft_copy import copy_document
from app.db.freezing import freeze
from app.db.interpretation_copy import adopt_interpretation
from app.db.interpretations import Interpretation, interpretation_of
from app.db.nodes import write_subtree
from app.db.runs import finish_run
from app.db.source_queries import SERVICE
from app.domain.wording import text_hash
from tests.db.concept_rows import add_competency, add_concept, confirm, merge
from tests.db.test_decompositions import (
    CONFIRMED,
    MEASURE,
    REJECTED,
    WORDING,
    Copy,
    a_run,
    decomposed,
    mentions,
    reworded,
    statement_id,
    sync,
)
from tests.db.test_editing import document, one
from tests.db.test_freeze import BASE, checked, ready
from tests.db.test_nodes import CV, connection, node, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with test_decompositions


async def frozen(connection: psycopg.AsyncConnection, document: Any) -> uuid.UUID:
    """The document frozen, both its statements decomposed after; its top node, titled Optik."""
    top: uuid.UUID = await ready(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    for verbatim in (WORDING, "Sie prüfen."):
        await decomposed(connection, document, verbatim, MEASURE)
    return top


async def copied(connection: psycopg.AsyncConnection, document: Any) -> Copy:
    return Copy(await copy_document(connection, document.id), document.owner_id)


async def linked(
    connection: psycopg.AsyncConnection, document: Any, holder: Holder, concept: uuid.UUID, text: str
) -> None:
    assert await add_links(connection, document.id, [mentions(holder, concept, text)]) == 1


async def concept(connection: psycopg.AsyncConnection, concept_id: uuid.UUID) -> tuple[Any, ...]:
    return await one(
        connection,
        "SELECT home_document_id, concept_class, pref_label, review_status_iri, content_concept_id"
        " FROM concept WHERE id = %s",
        concept_id,
    )


async def test_a_draft_copy_takes_over_what_still_reads_the_same(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await frozen(connection, document)
    await connection.execute(
        "UPDATE decomposition SET review_status_iri = %s, origin_iri = %s, revision = 3",
        (CONFIRMED, CV + "orig_human"),
    )
    copy = await copied(connection, document)
    await reworded(connection, copy, await statement_id(connection, copy.id, "Sie prüfen."), "Sie testen.")

    assert await adopt_interpretation(connection, copy.id) == 1

    (taken,) = (await interpretation_of(connection, copy.id, SERVICE)).decompositions
    assert taken.statement_id == await statement_id(connection, copy.id, WORDING)
    assert (taken.action_text, taken.object_text, taken.operator_iri, taken.confidence) == (
        MEASURE.action_text, MEASURE.object_text, MEASURE.operator_iri, MEASURE.confidence,
    )  # fmt: skip
    assert (taken.origin, taken.review_status, taken.revision) == (CV + "orig_human", CONFIRMED, 3)
    assert not taken.stale
    assert await one(
        connection, "SELECT count(*) FROM decomposition WHERE document_id = %s AND run_id IS NULL", copy.id
    ) == (1,)
    assert [each.verbatim for each in await due_statements(connection, copy.id)] == ["Sie testen."]
    # the frozen revision keeps its own, and a second time there is nothing to take
    assert len((await interpretation_of(connection, document.id, SERVICE)).decompositions) == 2
    assert await adopt_interpretation(connection, copy.id) == 0


async def test_two_runs_at_once_take_it_over_once(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    await linked(connection, document, Holder("node", top), add_concept(sync, document.id), "Optik")
    copy = await copied(connection, document)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            assert await adopt_interpretation(other, copy.id) == 3
            waiting = asyncio.create_task(adopt_interpretation(connection, copy.id))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 0


async def test_what_an_edit_of_the_copy_changes_meanwhile_stays_behind(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    await frozen(connection, document)
    copy = await copied(connection, document)
    target = await statement_id(connection, copy.id, WORDING)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as editing,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with editing.transaction():
            await reworded(editing, copy, target, "Sie messen genau.")
            waiting = asyncio.create_task(adopt_interpretation(connection, copy.id))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 1  # the other statement's


async def test_a_document_that_is_no_copy_takes_nothing(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await frozen(connection, document)

    assert await adopt_interpretation(connection, document.id) == 0
    assert await adopt_interpretation(connection, uuid.uuid4()) == 0


async def test_what_the_copy_reads_otherwise_or_no_more_stays_behind(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await frozen(connection, document)
    copy = await copied(connection, document)
    first, second = [
        await statement_id(connection, copy.id, verbatim) for verbatim in (WORDING, "Sie prüfen.")
    ]
    await connection.execute(
        "UPDATE statement SET statement_kind_iri = %s WHERE id = %s", (CV + "kind_content", first)
    )
    await connection.execute("UPDATE statement SET review_status_iri = %s WHERE id = %s", (REJECTED, second))

    assert await adopt_interpretation(connection, copy.id) == 0


async def test_links_come_along_at_what_holds_them(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    general = add_concept(sync, None, "Licht")
    before = (await interpretation_of(connection, document.id, SERVICE)).decompositions[0]
    target = await statement_id(connection, document.id, "Sie prüfen.")
    await linked(connection, document, Holder("node", top), general, "Optik")
    await linked(connection, document, Holder("statement", target), general, "Sie prüfen.")
    await linked(connection, document, Holder("decomposition", before.id), general, WORDING)
    await connection.execute(
        "UPDATE concept_link SET review_status_iri = %s, method_iri = %s, revision = 2, candidate_rank = 4,"
        " mention_text = 'Licht'",
        (CONFIRMED, CV + "meth_manual"),
    )
    copy = await copied(connection, document)

    assert await adopt_interpretation(connection, copy.id) == 5  # two decompositions, three links

    read = await interpretation_of(connection, copy.id, SERVICE)
    links = [*read.links, *(link for each in read.decompositions for link in each.links)]
    assert {link.holder.kind for link in links} == {"node", "statement", "decomposition"}
    for link in links:
        assert (link.concept_id, link.mention_text, link.candidate_rank) == (general, "Licht", 4)
        assert (link.review_status, link.method, link.revision) == (CONFIRMED, CV + "meth_manual", 2)
        assert (link.stale, link.applies) == (False, True)


async def test_a_link_of_a_changed_title_or_addressee_stays_behind(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    content = add_concept(sync, None, "Licht")
    competency = add_competency(sync, None, content)
    before = (await interpretation_of(connection, document.id, SERVICE)).decompositions[0]
    await linked(connection, document, Holder("node", top), content, "Optik")
    expresses = NewLink(
        Holder("decomposition", before.id), "expresses", competency, text_hash(WORDING),
        origin=CV + "orig_rule", rule_id="n1.competency", method=CV + "meth_pattern",
    )  # fmt: skip
    assert await add_links(connection, document.id, [expresses]) == 1
    copy = await copied(connection, document)
    await connection.execute(
        "UPDATE node SET original_title = 'Mechanik' WHERE document_id = %s AND parent_id IS NULL", (copy.id,)
    )
    await connection.execute(
        "UPDATE statement_addressee SET addressee_iri = %s WHERE statement_id = %s",
        (CV + "addr_educator", await statement_id(connection, copy.id, WORDING)),
    )

    assert await adopt_interpretation(connection, copy.id) == 2  # the decompositions alone

    read = await interpretation_of(connection, copy.id, SERVICE)
    assert (read.links, [each.links for each in read.decompositions]) == ((), [(), ()])


async def test_a_proposal_linked_is_proposed_in_the_copy(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    before = (await interpretation_of(connection, document.id, SERVICE)).decompositions[0]
    holder = Holder("decomposition", before.id)
    content = add_concept(sync, document.id, "Strom", confidence=Decimal("0.5"))
    competency = add_competency(sync, document.id, content)
    unlinked = add_concept(sync, document.id, "Spannung")
    dropped = add_concept(sync, document.id, "Volt", review_status_iri=REJECTED)
    await linked(connection, document, holder, content, WORDING)
    expresses = NewLink(
        holder, "expresses", competency, text_hash(WORDING), origin=CV + "orig_model",
        method=CV + "meth_llmChoice",
    )  # fmt: skip
    assert await add_links(connection, document.id, [expresses]) == 1
    copy = await copied(connection, document)

    assert await adopt_interpretation(connection, copy.id) == 4

    links = _links(await interpretation_of(connection, copy.id, SERVICE))
    own = links["mentions"]
    assert own not in (content, unlinked)
    assert await concept(connection, own) == (copy.id, "content", "Strom", CV + "rev_proposed", None)
    assert await concept(connection, links["expresses"]) == (
        copy.id, "competency", "Stromstärke anwenden", CV + "rev_proposed", own,
    )  # fmt: skip
    # one the editors rejected is not to be proposed again; what nothing names is left where it is
    cursor = await connection.execute(
        "SELECT pref_label, review_status_iri FROM concept WHERE home_document_id = %s"
        " AND concept_class = 'content' ORDER BY 1",
        (copy.id,),
    )
    assert await cursor.fetchall() == [("Strom", CV + "rev_proposed"), ("Volt", REJECTED)]
    assert (await concept(connection, dropped))[0] == document.id

    # taken back in the copy, the rejection does not come over a second time
    await connection.execute(
        "UPDATE concept SET review_status_iri = %s WHERE home_document_id = %s",
        (CV + "rev_proposed", copy.id),
    )
    await adopt_interpretation(connection, copy.id)
    assert await one(
        connection,
        "SELECT count(*), count(*) FILTER (WHERE review_status_iri = %s) FROM concept"
        " WHERE home_document_id = %s",
        REJECTED,
        copy.id,
    ) == (3, 0)


def _links(read: Interpretation) -> dict[str, uuid.UUID]:
    return {link.relation: link.concept_id for each in read.decompositions for link in each.links}


async def test_a_draft_copy_keeps_its_areas(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    second = await write_subtree(connection, document.id, node(code="LF 2", original_title="Optik"))
    for code in ("LF 3", "LF 4"):
        await write_subtree(connection, document.id, node(code=code, original_title="Akustik"))
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    area = add_concept(sync, document.id, "Optik", concept_class="area")
    add_concept(sync, document.id, "Akustik", concept_class="area", review_status_iri=REJECTED)
    links = [
        NewLink(
            Holder("node", each), "inArea", area, text_hash("Optik"), origin=CV + "orig_rule",
            rule_id="n1.area", method=CV + "meth_pattern", review_status=status,
        )
        for each, status in ((top, CONFIRMED), (second, REJECTED))
    ]  # fmt: skip
    assert await add_links(connection, document.id, links) == 2
    copy = await copied(connection, document)
    assert (await areas_due(connection, copy.id)).anything  # before they are taken over

    assert await adopt_interpretation(connection, copy.id) == 2

    taken = (await interpretation_of(connection, copy.id, SERVICE)).links
    assert sorted(link.review_status for link in taken) == [CONFIRMED, REJECTED]
    assert {(link.relation, link.rule_id, link.stale) for link in taken} == {("inArea", "n1.area", False)}
    [own] = {link.concept_id for link in taken}
    assert await concept(connection, own) == (copy.id, "area", "Optik", CV + "rev_proposed", None)
    # nor is what was turned down there made again
    assert not (await areas_due(connection, copy.id)).anything


async def test_a_proposal_merged_is_named_by_what_it_was_merged_into(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    general, own = add_concept(sync, None, "Licht"), add_concept(sync, document.id, "Strahlen")
    twin = add_concept(sync, document.id, "Lichtstrahl")
    for each in (own, twin):
        await linked(connection, document, Holder("node", top), each, "Optik")
    merge(sync, own, general, uuid.uuid4())
    merge(sync, twin, own, uuid.uuid4())
    await connection.execute(
        "UPDATE concept_link SET review_status_iri = %s WHERE concept_id = %s", (CONFIRMED, twin)
    )
    copy = await copied(connection, document)

    assert await adopt_interpretation(connection, copy.id) == 3

    # two links to what is one concept now are one, the one a person decided on
    (link,) = (await interpretation_of(connection, copy.id, SERVICE)).links
    assert (link.concept_id, link.review_status) == (general, CONFIRMED)


async def test_a_concept_confirmed_since_is_named_as_it_is(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    own = add_concept(sync, document.id, "Licht")
    await linked(connection, document, Holder("node", top), own, "Optik")
    confirm(sync, own)
    merge(sync, own, add_concept(sync, None, "Beleuchtung"), uuid.uuid4())
    copy = await copied(connection, document)

    await adopt_interpretation(connection, copy.id)

    (link,) = (await interpretation_of(connection, copy.id, SERVICE)).links
    assert link.concept_id == own  # a merge taken back gives the link back as it was


async def test_a_copy_linked_before_there_were_areas_takes_what_was_decided_on_them(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    await write_subtree(connection, document.id, node(code="LF 2", original_title="Optik"))
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    copy = await copied(connection, document)
    of_titles = "SELECT id FROM node WHERE document_id = %s AND original_title = 'Optik' ORDER BY id"
    named, read_there = add_concept(sync, None, "Licht"), add_concept(sync, None, "Sehen")
    for each, content in ((document, named), (copy, read_there)):
        for (holder,) in sync.execute(of_titles, (each.id,)).fetchall():
            await linked(connection, each, Holder("node", holder), content, "Optik")
    area = add_concept(sync, document.id, "Optik", concept_class="area")
    links = [
        NewLink(
            Holder("node", holder), "inArea", area, text_hash("Optik"), origin=CV + "orig_rule",
            rule_id="n1.area", method=CV + "meth_pattern", review_status=REJECTED,
        )
        for (holder,) in sync.execute(of_titles, (document.id,)).fetchall()
    ]  # fmt: skip
    assert await add_links(connection, document.id, links) == 2
    assert (await areas_due(connection, copy.id)).anything

    assert await adopt_interpretation(connection, copy.id) == 2

    taken = (await interpretation_of(connection, copy.id, SERVICE)).links
    # its own reading of the titles stays alone, beside the word on the areas
    assert {link.concept_id for link in taken if link.relation == "mentions"} == {read_there}
    assert [link.review_status for link in taken if link.relation == "inArea"] == [REJECTED, REJECTED]
    assert not (await areas_due(connection, copy.id)).anything
    assert await adopt_interpretation(connection, copy.id) == 0


async def test_what_the_copy_read_itself_is_not_added_to(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    await linked(connection, document, Holder("node", top), add_concept(sync, None, "Licht"), "Optik")
    copy = await copied(connection, document)
    await decomposed(connection, copy, WORDING, MEASURE)
    (own,) = await one(
        connection, "SELECT id FROM node WHERE document_id = %s AND parent_id IS NULL", copy.id
    )
    other = add_concept(sync, None, "Optik")
    await linked(connection, copy, Holder("node", own), other, "Optik")

    assert await adopt_interpretation(connection, copy.id) == 1  # the other statement's

    read = await interpretation_of(connection, copy.id, SERVICE)
    assert (len(read.decompositions), [link.concept_id for link in read.links]) == (2, [other])


async def test_an_empty_answer_holds_for_the_copy_too(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    empty = [
        empty_answer(await statement_id(connection, document.id, verbatim), text_hash(verbatim))
        for verbatim in (WORDING, "Sie prüfen.")
    ]
    await finish_run(
        connection, await a_run(connection, document), "done", {"part": "decompose", "empty": empty}
    )
    assert await due_statements(connection, document.id) == []

    copy = await copied(connection, document)
    await reworded(connection, copy, await statement_id(connection, copy.id, WORDING), "Sie wiegen.")

    assert [each.verbatim for each in await due_statements(connection, copy.id)] == ["Sie wiegen."]
