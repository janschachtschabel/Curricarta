"""Concepts merged and taken apart again (app/db/concept_merging.py; plan M3b F1, V4): what a merge took comes
back as it was, competencies and links, also after something else changed - or it is refused by name."""

import asyncio
import uuid
from typing import Any

import psycopg
import pytest

from app.db.concept_editing import edit_concept
from app.db.concept_merging import (
    MergeBuiltUpon,
    MergeRing,
    MergeUnfit,
    NotMerged,
    merge,
    undo_merge,
)
from app.db.concept_review import reject
from app.db.concept_standing import ConceptDecided, ConceptExists, NoConcept, StaleConcept
from app.db.concepts import canonical
from app.db.interpretations import interpretation_of
from app.db.source_queries import SERVICE
from tests.db.concept_rows import OP, add_competency, add_concept
from tests.db.interpretation_rows import add_link
from tests.db.test_concept_review import confirmed, homes, row
from tests.db.test_decompositions import MEASURE, REJECTED, WORDING, decomposed, sync
from tests.db.test_editing import document, one
from tests.db.test_freeze import ready
from tests.db.test_nodes import connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "homes", "sync", "url"]  # the fixtures, shared with test_concept_review

DESCRIBE = {"operator_iri": OP + "beschreiben"}


async def state(connection: psycopg.AsyncConnection) -> list[tuple[Any, ...]]:
    """Every concept and link, but how often and when it was changed."""
    cursor = await connection.execute(
        "SELECT to_jsonb(c) - 'revision' - 'updated_at' FROM concept c ORDER BY id"
    )
    concepts = await cursor.fetchall()
    cursor = await connection.execute("SELECT to_jsonb(l) FROM concept_link l ORDER BY id")
    return concepts + await cursor.fetchall()


async def undo(connection: psycopg.AsyncConnection, concept: uuid.UUID) -> None:
    (revision,) = await row(connection, concept, "revision")
    await undo_merge(connection, concept, revision)


async def test_a_merge_undone_gives_back_the_links_as_they_were(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, homes: list[uuid.UUID]
) -> None:
    await ready(connection, document)
    await decomposed(connection, document, WORDING, MEASURE)
    (measure,) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    ours, theirs = add_competency(sync, None, source), add_competency(sync, None, target)
    proposed = add_competency(sync, document.id, source)  # its document's: into the confirmed one
    alone = add_competency(sync, None, source, **DESCRIBE)
    beside = add_competency(sync, homes[0], target)  # beside the target's confirmed one before
    add_link(sync, document.id, "decomposition_id", measure.id, source)
    add_link(sync, document.id, "decomposition_id", measure.id, proposed, relation="expresses")
    before = await state(connection)

    await merge(connection, source, target, 1)

    assert await canonical(connection, [source, ours, proposed, alone, beside]) == {
        source: target, ours: theirs, proposed: theirs, alone: alone, beside: beside,
    }  # fmt: skip
    assert await one(connection, "SELECT count(merge_id), count(DISTINCT merge_id) FROM concept") == (3, 1)
    links = [each for (each,) in before if each["kind"] == "concept_link"]
    assert [each for (each,) in await state(connection) if each["kind"] == "concept_link"] == links

    # by any of what it made one
    await undo(connection, ours)

    assert await state(connection) == before
    assert (await row(connection, source, "revision"), await row(connection, alone, "revision")) == (
        (3,),
        (1,),
    )


async def test_proposals_become_one_where_they_may(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    home, other = homes[:2]
    source, target = add_concept(sync, home, "Strom"), add_concept(sync, None)
    # neither has a confirmed one: the document's own two become one, another document's stays
    ours, theirs = add_competency(sync, home, source), add_competency(sync, home, target)
    foreign = add_competency(sync, other, target)
    down = add_competency(sync, home, source, **DESCRIBE, review_status_iri=REJECTED)
    add_competency(sync, home, target, **DESCRIBE)

    await merge(connection, source, target, 1)

    assert await canonical(connection, [ours, foreign, down]) == {ours: theirs, foreign: foreign, down: down}

    # the source alone has a confirmed one: the target's proposals go into it
    general, last = add_concept(sync, None, "Spannung"), add_concept(sync, None, "Volt")
    kept, beside = add_competency(sync, None, general), add_competency(sync, home, general)
    taken = add_competency(sync, other, last)
    await merge(connection, general, last, 1)
    assert await canonical(connection, [kept, beside, taken]) == {kept: kept, beside: beside, taken: kept}


async def test_competencies_merged_by_hand_before_close_no_ring_and_stay_so(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    ours, theirs = add_competency(sync, None, source), add_competency(sync, None, target)
    await merge(connection, theirs, ours, 1)

    await merge(connection, source, target, 1)
    assert await canonical(connection, [ours, theirs]) == {ours: ours, theirs: ours}

    # merged by hand while the contents were two, it rests on nothing; nor does one of a third content's since
    third = add_competency(sync, None, add_concept(sync, None, "Volt"))
    await merge(connection, third, ours, 1)
    await undo(connection, source)
    assert await canonical(connection, [source, theirs]) == {source: source, theirs: ours}


async def test_two_merges_towards_each_other_make_no_ring(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    first, second = add_concept(sync, None, "Strom"), add_concept(sync, None)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await merge(other, first, second, 1)
            waiting = asyncio.create_task(merge(connection, second, first, 1))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(MergeRing):
            await waiting

    assert await canonical(connection, [first, second]) == {first: second, second: second}
    with pytest.raises(MergeRing):
        await merge(connection, second, second, 1)


async def test_what_does_not_merge_is_refused_by_name(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    general, proposal = add_concept(sync, None), add_concept(sync, homes[0], "Strom")
    foreign = add_concept(sync, homes[1], "Strom")
    area = add_concept(sync, None, concept_class="area")
    down = add_concept(sync, homes[0], "Ladung", review_status_iri=REJECTED)
    gone = add_concept(sync, homes[0], "Ampere")
    await merge(connection, gone, general, 1)

    for source, target, reason in (
        (general, area, "class"),
        (general, proposal, "home"),
        (proposal, foreign, "home"),
    ):
        with pytest.raises(MergeUnfit) as unfit:
            await merge(connection, source, target, 1)
        assert unfit.value.reason == reason
    for source, target, revision, decided, state in (
        (down, general, 1, down, "rejected"),
        (proposal, down, 1, down, "rejected"),
        (proposal, gone, 1, gone, "merged"),
        (gone, area, 2, gone, "merged"),
    ):
        with pytest.raises(ConceptDecided) as refused:
            await merge(connection, source, target, revision)
        assert (refused.value.concept_id, refused.value.state) == (decided, state)
    with pytest.raises(StaleConcept):
        await merge(connection, gone, general, 1)
    with pytest.raises(NoConcept):
        await merge(connection, proposal, uuid.uuid4(), 1)
    with pytest.raises(ConceptDecided):
        await reject(connection, {gone: 2})
    with pytest.raises(NotMerged):
        await undo_merge(connection, general, 1)
    with pytest.raises(StaleConcept):
        await undo_merge(connection, gone, 1)


async def test_a_label_given_to_another_meanwhile_keeps_the_merge(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    await merge(connection, source, target, 1)
    revision = await edit_concept(connection, target, 1, {"label": "Strom"})
    with pytest.raises(ConceptExists) as exists:
        await undo(connection, source)
    assert exists.value.concept_id == target

    # renamed again, the label is confirmed anew
    await edit_concept(connection, target, revision, {"label": "Stromstärke"})
    anew = await confirmed(connection, add_concept(sync, homes[0], "Strom"), label="Strom")
    with pytest.raises(ConceptExists) as exists:
        await undo(connection, source)
    assert exists.value.concept_id == anew
    assert await row(connection, source, "merged_into_id") == (target,)

    await edit_concept(connection, anew, 2, {"qualifier": "Fluss"})
    await undo(connection, source)
    assert await row(connection, source, "merged_into_id, merge_id") == (None, None)


async def test_a_merge_taken_back_beside_a_renaming_reads_what_that_left(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    await merge(connection, source, target, 1)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await edit_concept(other, target, 1, {"label": "Strom"})
            waiting = asyncio.create_task(undo_merge(connection, source, 2))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(ConceptExists):
            await waiting


async def test_a_competency_confirmed_into_another_s_content_goes_first(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    of_source, of_target = add_competency(sync, homes[0], source), add_competency(sync, homes[1], target)
    await merge(connection, source, target, 1)
    made = await confirmed(connection, of_target, of_source, label="Stromstärke anwenden")

    with pytest.raises(MergeBuiltUpon) as refused:
        await undo(connection, source)
    assert refused.value.concepts == (of_source,)
    assert await row(connection, source, "merged_into_id, revision") == (target, 2)

    await undo(connection, of_source)
    await undo(connection, source)
    assert await canonical(connection, [source, of_source, made]) == {
        source: source, of_source: of_source, made: made,
    }  # fmt: skip


async def test_a_merge_in_a_transaction_begun_before_is_still_the_later_one(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    of_source = add_competency(sync, None, source)
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as other, other.transaction():
        await other.execute("SELECT now()")
        await merge(connection, source, target, 1)
        of_target = add_competency(sync, None, target)
        await merge(other, of_source, of_target, 1)

    with pytest.raises(MergeBuiltUpon):
        await undo(connection, source)


async def test_a_target_merged_further_gives_back_what_was_merged_into_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    source, middle, last = (add_concept(sync, None, label) for label in ("Strom", "Stromstärke", "Ampere"))
    of_source, of_middle = add_competency(sync, None, source), add_competency(sync, None, middle)
    describing, of_last = (
        add_competency(sync, None, source, **DESCRIBE),
        add_competency(sync, None, last, **DESCRIBE),
    )
    await merge(connection, source, middle, 1)
    await merge(connection, middle, last, 1)
    assert await canonical(connection, [source, of_source, describing]) == {
        source: last, of_source: of_middle, describing: of_last,
    }  # fmt: skip

    # the second merge made the source's other competency the last one's: it goes first
    with pytest.raises(MergeBuiltUpon) as refused:
        await undo(connection, source)
    assert refused.value.concepts == (describing,)
    await undo(connection, middle)
    await undo(connection, source)

    assert await one(connection, "SELECT count(merged_into_id) FROM concept") == (0,)


async def test_a_competency_confirmed_meanwhile_is_given_its_content_back(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    proposal = add_competency(sync, homes[0], source)
    await merge(connection, source, target, 1)
    await confirmed(connection, proposal, label="Stromstärke anwenden")

    assert await undo_merge(connection, source, 2) == ()

    assert await row(connection, proposal, "content_concept_id, merged_into_id") == (source, None)
    # what is confirmed of the other content by then is another competency
    other = await confirmed(connection, add_competency(sync, homes[1], target), label="Stromstärke anwenden")
    with_both = await canonical(connection, [proposal, other])
    assert with_both == {proposal: proposal, other: other}


async def test_competencies_that_keep_the_other_content_are_told(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    # a proposal is no content of a confirmed competency, so its own cannot be given back
    source, first = add_concept(sync, homes[0], "Strom"), add_concept(sync, homes[0], "Fluss")
    target = add_concept(sync, None)
    taken = add_competency(sync, homes[0], first)
    untouched = add_competency(sync, homes[1], target, **DESCRIBE)
    await merge(connection, first, source, 1)
    await merge(connection, source, target, 1)
    await confirmed(connection, taken, label="Stromstärke anwenden")
    await confirmed(connection, untouched, label="Stromstärke beschreiben")
    assert await row(connection, taken, "content_concept_id, replaced_content_id") == (target, first)

    assert await undo_merge(connection, source, 2) == (taken,)

    assert await row(connection, taken, "content_concept_id") == (target,)
    assert await undo_merge(connection, first, 2) == ()  # it was lost before, not by this

    # its document gone, there is nothing left to tell of
    await connection.execute("DELETE FROM document WHERE id = %s", (homes[0],))
    assert await row(connection, taken, "content_concept_id, replaced_content_id") == (target, None)


async def test_no_proposal_is_merged_into_what_was_rejected(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    proposal = add_competency(sync, homes[0], source)
    gone, down = add_competency(sync, homes[0], target), add_competency(sync, homes[0], target, **DESCRIBE)
    await merge(connection, gone, down, 1)
    await reject(connection, {down: 1})

    await merge(connection, source, target, 1)

    assert await canonical(connection, [proposal]) == {proposal: proposal}


async def test_a_competency_taken_apart_beside_one_that_is_the_same_by_now_stays(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    # merged by hand into another, its content then became one that has its own of the operator
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    by_hand = add_competency(sync, None, source)
    await merge(connection, by_hand, add_competency(sync, None, source, **DESCRIBE), 1)
    same = add_competency(sync, None, target)
    await merge(connection, source, target, 1)

    with pytest.raises(ConceptExists) as exists:
        await undo(connection, by_hand)

    assert exists.value.concept_id == same
    await undo(connection, source)
    await undo(connection, by_hand)
    assert await row(connection, by_hand, "merged_into_id") == (None,)
