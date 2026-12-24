"""The job align.run after the editors' decisions (app/pipeline/alignment.py with app/db/alignment_review.py
and app/db/alignment_cases.py; plan M3c C3, D1). Every entry is invented."""

import uuid

import psycopg
import pytest

from app.db.alignment_cases import close_case
from app.db.alignment_review import review_alignment, set_alignment
from app.domain.alignment import target_iri
from app.jobs.context import JobContext
from tests.db.concept_rows import add_concept, merge
from tests.db.l1 import CV
from tests.db.test_authority_search import entry, load
from tests.pipeline.n1_link_support import sync
from tests.pipeline.test_n2_job import (
    FIRST,
    OTHER,
    RECORD,
    SECOND,
    aligned,
    context,
    counted,
    db,
    linked,
    looked_up,
    of,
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

    assert await linked(db, concept) == {TITLED: "n2.title", CHOSEN: None}
    assert await aligned(db, context) == counted(linked=1, not_loaded=1)
    assert await linked(db, concept) == {TITLED: "n2.title", CHOSEN: None, CHOSEN_RECORD: "n2.item"}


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
