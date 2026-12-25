"""The job align.run after the editors' decisions (app/pipeline/alignment.py with app/db/alignment_review.py
and app/db/alignment_cases.py; plan M3c C3, D1). Every entry is invented."""

import uuid
from typing import Any

import psycopg
import pytest

from app.db.alignment_cases import close_case
from app.db.alignment_review import review_alignment, set_alignment
from app.domain.alignment import source_hash, target_iri
from app.jobs.context import JobContext
from tests.db.alignment_rows import add_alignment
from tests.db.concept_rows import add_concept, merge
from tests.db.l1 import CV
from tests.db.test_authority_search import entry, load
from tests.pipeline.n1_link_support import sync
from tests.pipeline.test_n2_job import (
    CONFIRMED,
    FIRST,
    OTHER,
    RECORD,
    REJECTED,
    SECOND,
    aligned,
    context,
    counted,
    db,
    everything,
    linked,
    looked_up,
    of,
    rename,
    setup,
)

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["context", "db", "setup", "sync"]  # the fixtures

CLOSE = CV + "rel_closeMatch"
TITLED, CHOSEN = target_iri("wikidata", FIRST), target_iri("wikidata", SECOND)
ITS_RECORD, CHOSEN_RECORD = target_iri("gnd", RECORD), target_iri("gnd", OTHER)


async def two_items(db: psycopg.AsyncConnection) -> None:
    """The title of the concept "Folge" and another item, each with its record."""
    await load(db, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Anordnung"))
    await load(
        db, "gnd", entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST),
        entry(OTHER, "Ordnung", kind="subject", same_as=SECOND),
    )  # fmt: skip


async def chosen(db: psycopg.AsyncConnection, concept: uuid.UUID) -> uuid.UUID:
    """An editor sets the item no rule finds; the alignment."""
    done = await set_alignment(db, concept, "wikidata", SECOND, CLOSE, concept_revision=1, role="redaktion")
    return done.id


@pytest.mark.parametrize("merged", [False, True])
async def test_the_record_follows_the_item_an_editor_sets(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, merged: bool
) -> None:
    concept = add_concept(sync, None, "Folge")
    await two_items(db)
    await aligned(db, context)
    assert await linked(db, concept) == {TITLED: "n2.title", ITS_RECORD: "n2.item"}
    if merged:  # what the rules proposed is then of a concept merged into the one shown
        source, concept = concept, add_concept(sync, None, "Kette")
        await aligned(db, context)
        merge(sync, source, concept, uuid.uuid4())

    await chosen(db, concept)

    # the view rejects the title's proposal in a decision of its own, so it is there till the next run
    assert await linked(db, concept) == {TITLED: "n2.title", CHOSEN: None}
    assert await aligned(db, context) == counted(kept=1, linked=1, not_loaded=1)
    assert await linked(db, concept) == {CHOSEN: None, CHOSEN_RECORD: "n2.item"}
    assert await aligned(db, context) == counted(not_loaded=1)

    if merged:  # the merge taken back: the other concept is offered its title again
        merge(sync, source, None)
        assert await aligned(db, context) == counted(linked=2, not_loaded=1)
        assert await linked(db, source) == {TITLED: "n2.title", ITS_RECORD: "n2.item"}


@pytest.mark.parametrize("judged", [{}, {"revision": 3}, REJECTED | {"revision": 1}])
async def test_what_the_model_proposed_leaves_the_list_once_an_editor_chose_another_entry(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection,
    judged: dict[str, Any],
) -> None:  # fmt: skip
    concept, other = add_concept(sync, None, "Kette"), add_concept(sync, None, "Reihe")
    await two_items(db)
    await aligned(db, context)
    of_now = {"target_iri": TITLED, "source_hash": source_hash("Kette", "")}
    # what a person decided on, or took back, stays by its mark alone, whatever else the row says
    add_alignment(sync, concept, **of_now | judged)
    beside = add_alignment(sync, other, target_iri=TITLED, source_hash=source_hash("Reihe", ""))

    await chosen(db, concept)
    await aligned(db, context)

    left = {CHOSEN, CHOSEN_RECORD} | ({TITLED} if judged else set())
    assert set(await linked(db, concept)) == left
    assert [row.id for row in await of(db, other)] == [beside]


async def test_a_merge_taken_back_offers_again_what_was_pointless_beside_a_choice(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    """Chosen before the merge, so no decision has the other concept looked up again."""
    concept, target = add_concept(sync, None, "Folge"), add_concept(sync, None, "Kette")
    await two_items(db)
    await chosen(db, target)
    await aligned(db, context)
    merge(sync, concept, target, uuid.uuid4())
    rename(sync, target, "Verkettung")

    await aligned(db, context)
    assert set(await linked(db, target)) == {CHOSEN, ITS_RECORD, CHOSEN_RECORD}

    merge(sync, concept, None)
    await aligned(db, context)
    assert await linked(db, concept) == {TITLED: "n2.title", ITS_RECORD: "n2.item"}
    assert await linked(db, target) == {CHOSEN: None, CHOSEN_RECORD: "n2.item"}


async def test_proposals_confirmed_as_they_are_leave_nothing_due(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    labels = [f"Folge {number}" for number in range(5)]
    concepts = [add_concept(sync, None, label) for label in labels]
    items = [f"Q90000001{number}" for number in range(5)]
    await load(db, "wikidata", *map(entry, items, labels))
    await load(
        db,
        "gnd",
        *(entry(f"90000001{n}", f"Satz {n}", kind="subject", same_as=q) for n, q in enumerate(items)),
    )
    assert await aligned(db, context) == counted(linked=10, not_loaded=1)
    for concept in concepts:
        for row in await of(db, concept):
            await review_alignment(
                db, row.id, "confirmed", revision=1, concept=(concept, 1), relation=None, role="redaktion"
            )
    before = await everything(db)

    assert await aligned(db, context) == counted(not_loaded=1)

    assert await everything(db) == before


@pytest.mark.parametrize("beside", [False, True])
async def test_a_proposal_confirmed_as_it_is_keeps_its_record(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, beside: bool
) -> None:
    concept = add_concept(sync, None, "Folge")
    await two_items(db)
    await aligned(db, context)
    proposed = {row.system: row.id for row in await of(db, concept)}
    if beside:  # pointless with the confirmation, and never what the record went by
        add_alignment(sync, concept, target_iri=CHOSEN, relation_iri=CV + "rel_broadMatch")
    await review_alignment(
        db, proposed["wikidata"], "confirmed", revision=1, concept=(concept, 1), relation=None,
        role="redaktion",
    )  # fmt: skip

    assert await aligned(db, context) == counted(kept=int(beside), not_loaded=1)

    # the record an editor may have open is the same proposal still
    assert {row.system: row.id for row in await of(db, concept)} == proposed
    assert await aligned(db, context) == counted(not_loaded=1)


async def test_a_confirmed_entry_rejected_is_looked_up_again(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    await two_items(db)
    alignment = await chosen(db, concept)
    # beside the item confirmed the rules propose none
    assert await aligned(db, context) == counted(kept=1, linked=1, not_loaded=1)
    assert await linked(db, concept) == {CHOSEN: None, CHOSEN_RECORD: "n2.item"}

    await review_alignment(
        db, alignment, "rejected", revision=1, concept=None, relation=None, role="redaktion"
    )

    assert await aligned(db, context) == counted(linked=2, not_loaded=1)
    assert await linked(db, concept) == {CHOSEN: None, TITLED: "n2.title", ITS_RECORD: "n2.item"}


async def test_a_closed_case_stays_closed_in_its_release(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Reihe")
    titles = entry(FIRST, "Reihe"), entry(SECOND, "Reihe (Kunst)")
    await load(db, "wikidata", *titles)
    await load(db, "gnd", entry(RECORD, "Reihe", kind="subject"))
    await aligned(db, context)
    assert await looked_up(db, concept) == {"wikidata": "open", "gnd": "open"}

    for system in ("wikidata", "gnd"):
        await close_case(db, concept, system, concept_revision=1, role="redaktion")

    assert await aligned(db, context) == counted(not_loaded=1)
    assert await looked_up(db, concept) == {"wikidata": "none", "gnd": "none"}
    assert await of(db, concept) == []

    await load(db, "wikidata", *titles, version="2")  # another release asks anew

    await aligned(db, context)
    assert (await looked_up(db, concept))["wikidata"] == "open"


async def test_a_record_linked_already_is_no_item(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    await two_items(db)
    await aligned(db, context)
    before = await linked(db, concept)
    await load(db, "gnd", entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST), version="2")

    assert await aligned(db, context) == counted(linked=1, not_loaded=1)

    assert await linked(db, concept) == before == {TITLED: "n2.title", ITS_RECORD: "n2.item"}


@pytest.mark.parametrize("found", [False, True])
async def test_what_was_read_from_an_older_label_goes_with_the_next_look_up(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, found: bool
) -> None:
    """The model's too, whether or not the rules find anything for the new label; not what was judged."""
    concept, same = add_concept(sync, None, "Folge"), add_concept(sync, None, "Reihe")
    await load(db, "wikidata", entry(FIRST, "Kette" if found else "Liste"))
    film, others = target_iri("wikidata", "Q900000009"), ("Q900000011", "Q900000012", "Q900000013")
    old, now = source_hash("Folge", ""), source_hash("Reihe", "")
    add_alignment(sync, concept, target_iri=film, source_hash=old)
    judged: list[dict[str, Any]] = [
        REJECTED, {"revision": 3}, CONFIRMED | {"relation_iri": CV + "rel_broadMatch"},
    ]  # fmt: skip
    kept = {
        add_alignment(sync, concept, target_iri=target_iri("wikidata", each), source_hash=old, **columns)
        for each, columns in zip(others, judged, strict=True)
    }
    of_system = add_alignment(
        sync, concept, system="gnd", target_iri=target_iri("gnd", RECORD), source_hash=old
    )
    of_now = add_alignment(sync, same, target_iri=film, source_hash=now)
    rename(sync, concept, "Kette")

    await aligned(db, context)

    left = {row.id for row in await of(db, concept) if row.rule_id is None}
    assert left == kept | {of_system}  # the GND is not loaded: nothing was looked up there
    assert (target_iri("wikidata", FIRST) in await linked(db, concept)) == found
    assert [row.id for row in await of(db, same)] == [of_now]
    before = await everything(db)
    await aligned(db, context)
    assert await everything(db) == before
