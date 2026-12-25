"""The review of what N1 read of a document (app/db/interpretation_review.py; plan M3b F1): rows confirmed or
rejected on the revision they were seen at, a link set by hand in place of another, and what a run does
then."""

import asyncio
import uuid
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from app.db.concept_links import Holder, NewLink, add_links
from app.db.concept_merging import merge, undo_merge
from app.db.concept_review import reject
from app.db.concept_standing import ConceptDecided, NoConcept
from app.db.decompositions import replace_decompositions
from app.db.freezing import freeze
from app.db.interpretation_review import (
    HolderUnfit,
    InterpretationItem,
    LinkUnfit,
    NoLink,
    StaleInterpretation,
    review_interpretation,
    set_link,
)
from app.db.interpretations import DecompositionRow, LinkRow, interpretation_of
from app.db.source_queries import SERVICE
from app.db.statement_editing import edit_statement
from app.domain.wording import text_hash
from app.vocab.form_values import FieldError
from tests.db.concept_rows import add_competency, add_concept
from tests.db.test_concept_review import homes
from tests.db.test_decompositions import (
    CONFIRMED,
    MEASURE,
    PROPOSED,
    REJECTED,
    WORDING,
    a_run,
    decomposed,
    mentions,
    reworded,
    sync,
)
from tests.db.test_editing import document, one
from tests.db.test_freeze import BASE, ready
from tests.db.test_nodes import CV, connection, owner, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "homes", "sync", "url"]  # the fixtures, shared with test_decompositions


async def measured(connection: psycopg.AsyncConnection, document: Any) -> DecompositionRow:
    """The one decomposition of the document, as it stands."""
    (found,) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    return found


async def linked(
    connection: psycopg.AsyncConnection, document: Any, concept: uuid.UUID, **columns: Any
) -> LinkRow:
    """The document's decomposition, made now, linked by the model to ``concept``, its second candidate."""
    await ready(connection, document)
    await decomposed(connection, document, WORDING, MEASURE)
    holder = Holder("decomposition", (await measured(connection, document)).id)
    values: dict[str, Any] = {"candidate_rank": 2, "mention_text": "Strom", "confidence": Decimal("0.7")}
    link = mentions(holder, concept, WORDING, **values | columns)
    assert await add_links(connection, document.id, [link]) == 1
    (made,) = (await measured(connection, document)).links
    return made


async def test_a_review_of_a_frozen_document_s_interpretation_is_taken(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    link = await linked(connection, document, add_concept(sync, document.id))
    decomposition = await measured(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    items = [
        InterpretationItem("decomposition", decomposition.id, 1),
        InterpretationItem("concept_link", link.id, 1),
    ]

    after = await review_interpretation(connection, document.id, items, CONFIRMED)

    assert after == {decomposition.id: 2, link.id: 2}
    now = await measured(connection, document)
    assert (now.review_status, now.origin, now.links[0].review_status) == (
        CONFIRMED, CV + "orig_model", CONFIRMED,
    )  # fmt: skip
    # there already: as it is
    again = [InterpretationItem(item.kind, item.id, 2) for item in items]
    assert await review_interpretation(connection, document.id, [*again, items[0]], CONFIRMED) == after
    await set_link(connection, document.id, link.holder, add_concept(sync, None), replaces=(link.id, 2))


async def test_a_review_is_all_or_nothing_on_the_revisions_seen(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, homes: list[uuid.UUID]
) -> None:
    link = await linked(connection, document, add_concept(sync, document.id))
    decomposition = await measured(connection, document)
    gone = uuid.uuid4()
    items = [
        InterpretationItem("decomposition", decomposition.id, 1),
        InterpretationItem("concept_link", link.id, 2),
        InterpretationItem("decomposition", gone, 1),
    ]

    with pytest.raises(StaleInterpretation) as stale:
        await review_interpretation(connection, document.id, items, REJECTED)
    assert stale.value.current == {link.id: 1, gone: None}
    with pytest.raises(StaleInterpretation) as stale:  # another document's are none of this one
        await review_interpretation(connection, homes[0], items[:1], REJECTED)
    assert stale.value.current == {decomposition.id: None}
    with pytest.raises(FieldError):
        await review_interpretation(connection, document.id, items[:1], CV + "orig_human")

    assert (await measured(connection, document)).review_status == PROPOSED


async def test_a_review_beside_a_run_s_answer_is_not_lost(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    target = await decomposed(connection, document, WORDING, MEASURE)
    made = await measured(connection, document)
    run = await a_run(connection, document)
    item = InterpretationItem("decomposition", made.id, 1)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await review_interpretation(other, document.id, [item], CONFIRMED)
            answer = replace_decompositions(
                connection, document.id, run, target, text_hash(WORDING), [MEASURE]
            )
            waiting = asyncio.create_task(answer)
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 0  # decided on: it stays
        assert (await measured(connection, document)).id == made.id

        async with other.transaction():
            await other.execute("UPDATE decomposition SET review_status_iri = %s", (PROPOSED,))
            await replace_decompositions(other, document.id, run, target, text_hash(WORDING), [MEASURE])
            review = review_interpretation(
                connection, document.id, [InterpretationItem("decomposition", made.id, 2)], CONFIRMED
            )
            waiting_too = asyncio.create_task(review)
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(StaleInterpretation):
            await waiting_too


async def test_a_link_set_by_hand_takes_the_place_of_the_model_s(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    wrong, right = add_concept(sync, None), add_concept(sync, None, "Strom")
    link = await linked(connection, document, wrong)

    made, _ = await set_link(connection, document.id, link.holder, right, replaces=(link.id, link.revision))

    links = {each.id: each for each in (await measured(connection, document)).links}
    assert (links[link.id].review_status, links[link.id].origin, links[link.id].revision) == (
        REJECTED, CV + "orig_model", 2,
    )  # fmt: skip
    new = links[made]
    assert (new.concept_id, new.origin, new.method, new.review_status, new.candidate_rank, new.stale) == (
        right, CV + "orig_human", CV + "meth_manual", CONFIRMED, None, False,
    )  # fmt: skip
    # the next run brings neither back
    assert await add_links(
        connection, document.id, [mentions(link.holder, each, WORDING) for each in (wrong, right)]
    ) == 0  # fmt: skip


async def test_a_concept_proposed_there_keeps_its_rank(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    # rejected before, or by now merged into the one chosen: the same link, now the person's
    concept, into = add_concept(sync, None), add_concept(sync, None, "Strom")
    link = await linked(connection, document, concept, origin=CV + "orig_rule", rule_id="n1.label")
    item = InterpretationItem("concept_link", link.id, 1)
    await review_interpretation(connection, document.id, [item], REJECTED)
    await merge(connection, concept, into, 1)

    made = await set_link(connection, document.id, link.holder, into, replaces=(link.id, 2))
    assert made == (link.id, True)

    (now,) = (await measured(connection, document)).links
    assert (now.candidate_rank, now.concept_id, now.origin, now.rule_id, now.method, now.review_status) == (
        2, into, CV + "orig_human", None, CV + "meth_manual", CONFIRMED,
    )  # fmt: skip
    assert (now.mention_text, now.confidence) == ("Strom", None)
    # what the person chose stays, whatever becomes of the merge
    await undo_merge(connection, concept, 2)
    assert (await measured(connection, document)).links[0].concept_id == into


async def test_a_link_set_to_a_text_changed_since_is_of_the_text_there_is(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    concept, holder = add_concept(sync, document.id), Holder("node", top)
    await add_links(connection, document.id, [mentions(holder, concept, "Optik", mention_text="Optik")])
    await connection.execute("UPDATE node SET original_title = 'Strom' WHERE id = %s", (top,))

    await set_link(connection, document.id, holder, concept, replaces=None)

    (now,) = (await interpretation_of(connection, document.id, SERVICE)).links
    assert (now.stale, now.text_hash, now.mention_text) == (False, text_hash("Strom"), None)


async def test_a_competency_is_set_for_learners_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    content = add_concept(sync, None)
    first = add_competency(sync, None, content)
    second = add_competency(sync, document.id, content)
    link = await linked(connection, document, content)
    by_rule = NewLink(
        link.holder, "expresses", first, text_hash(WORDING),
        origin=CV + "orig_rule", rule_id="n1.competency", method=CV + "meth_pattern",
    )  # fmt: skip
    await add_links(connection, document.id, [by_rule])
    (found,) = [each for each in (await measured(connection, document)).links if each.relation == "expresses"]
    made, _ = await set_link(connection, document.id, link.holder, second, replaces=(found.id, 1))
    (relation,) = await one(connection, "SELECT relation FROM concept_link WHERE id = %s", made)
    assert relation == "expresses"

    target = (await measured(connection, document)).statement_id
    (revision,) = await one(connection, "SELECT revision FROM statement WHERE id = %s", target)
    addressed = {"addressees": [CV + "addr_educator"]}
    await edit_statement(connection, owner(document), target, revision, addressed)
    for concept in (first, second):
        with pytest.raises(LinkUnfit) as refused:
            await set_link(connection, document.id, link.holder, concept, replaces=None)
        assert refused.value.reason == "addressee"


async def test_what_is_not_linked_is_refused_by_name(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, homes: list[uuid.UUID]
) -> None:
    content, area = add_concept(sync, None), add_concept(sync, None, concept_class="area")
    competency, foreign = add_competency(sync, None, content), add_concept(sync, homes[0])
    down = add_concept(sync, document.id, "Ladung", review_status_iri=REJECTED)
    link = await linked(connection, document, content)
    decomposition = await measured(connection, document)
    statement = Holder("statement", decomposition.statement_id)

    async def refused(
        error: type[Exception], holder: Holder, concept: uuid.UUID, replaces: Any = None
    ) -> None:
        with pytest.raises(error):
            await set_link(connection, document.id, holder, concept, replaces=replaces)

    await refused(LinkUnfit, link.holder, area)
    await refused(LinkUnfit, statement, competency)
    await refused(LinkUnfit, link.holder, competency, (link.id, 1))  # a content's place
    await refused(NoConcept, link.holder, foreign)
    await refused(NoConcept, link.holder, uuid.uuid4())
    await refused(ConceptDecided, link.holder, down)
    await refused(NoLink, statement, content, (link.id, 1))
    await refused(HolderUnfit, Holder("node", uuid.uuid4()), content)
    await reworded(connection, document, decomposition.statement_id, "Sie wiegen.")
    await refused(HolderUnfit, link.holder, content)

    assert await one(connection, "SELECT count(*), max(revision) FROM concept_link") == (1, 1)


@pytest.mark.parametrize("meanwhile", ["the statement is reworded", "the concept is rejected"])
async def test_a_link_set_beside_a_change_reads_what_that_left(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, meanwhile: str
) -> None:
    concept = add_concept(sync, document.id)
    link = await linked(connection, document, concept)
    target = (await measured(connection, document)).statement_id
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            if meanwhile == "the concept is rejected":
                await reject(other, {concept: 1})
            else:
                await reworded(other, document, target, "Sie wiegen.")
            waiting = asyncio.create_task(
                set_link(connection, document.id, link.holder, concept, replaces=None)
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises((HolderUnfit, ConceptDecided)):
            await waiting


async def test_a_rejected_decomposition_takes_no_link(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    link = await linked(connection, document, add_concept(sync, None))
    item = InterpretationItem("decomposition", link.holder.id, 1)
    await review_interpretation(connection, document.id, [item], REJECTED)
    other = add_concept(sync, None, "Strom")

    with pytest.raises(HolderUnfit):
        await set_link(connection, document.id, link.holder, other, replaces=None)
    assert await add_links(connection, document.id, [mentions(link.holder, other, WORDING)]) == 0


async def test_a_link_another_person_decided_on_meanwhile_is_not_replaced(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    link = await linked(connection, document, add_concept(sync, None))
    other_concept = add_concept(sync, None, "Strom")
    item = InterpretationItem("concept_link", link.id, 1)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await review_interpretation(other, document.id, [item], CONFIRMED)
            waiting = asyncio.create_task(
                set_link(connection, document.id, link.holder, other_concept, replaces=(link.id, 1))
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(StaleInterpretation) as stale:
            await waiting

    assert stale.value.current == {link.id: 2}
    assert [each.review_status for each in (await measured(connection, document)).links] == [CONFIRMED]


@pytest.mark.parametrize("status", [CONFIRMED, REJECTED])
async def test_a_link_decided_on_unseen_does_not_take_another_s_place(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, status: str
) -> None:
    chosen = add_concept(sync, None, "Strom")
    decided = await linked(connection, document, chosen)
    item = InterpretationItem("concept_link", decided.id, 1)
    await review_interpretation(connection, document.id, [item], status)
    wrong = add_concept(sync, None)
    await add_links(connection, document.id, [mentions(decided.holder, wrong, WORDING)])
    before = (await measured(connection, document)).links
    (link,) = [each for each in before if each.concept_id == wrong]

    with pytest.raises(StaleInterpretation) as stale:
        await set_link(connection, document.id, link.holder, chosen, replaces=(link.id, 1))

    assert stale.value.current == {decided.id: 2}
    assert (await measured(connection, document)).links == before


async def test_a_link_set_again_as_it_stands_is_not_changed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    wrong, right = add_concept(sync, None), add_concept(sync, None, "Strom")
    link = await linked(connection, document, wrong)
    made, changed = await set_link(connection, document.id, link.holder, right, replaces=None)
    assert changed
    before = (await measured(connection, document)).links

    for seen in (None, (made, 1)):
        again = await set_link(connection, document.id, link.holder, right, replaces=seen)
        assert again == (made, False)

    assert (await measured(connection, document)).links == before
    # in the place of another, it is that person's to see first
    with pytest.raises(StaleInterpretation) as stale:
        await set_link(connection, document.id, link.holder, right, replaces=(link.id, 1))
    assert stale.value.current == {made: 1}


async def test_two_links_set_at_once_are_one(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    concept, holder = add_concept(sync, None), Holder("node", await ready(connection, document))
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            made, _ = await set_link(other, document.id, holder, concept, replaces=None)
            waiting = asyncio.create_task(set_link(connection, document.id, holder, concept, replaces=None))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == (made, False)
