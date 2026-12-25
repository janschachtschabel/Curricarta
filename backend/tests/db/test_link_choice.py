"""What a new label of the model's makes (app/db/link_choice.py; plan M3b E5): no concept the editors rejected
again, and a broader concept for this run's own proposals alone. The rest: tests/pipeline/test_n1_link.py."""

import uuid

import psycopg
import pytest

from app.db.concepts import NewConcept
from app.db.link_choice import named_by, propose_content
from tests.db.concept_rows import add_concept, confirm, merge
from tests.db.l1 import CV, add_conversion, add_document, add_run
from tests.db.test_concepts import connection, document, label, sync

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync"]  # the fixtures, shared with test_concepts


def named(run: uuid.UUID, text: str = "Strom") -> NewConcept:
    return NewConcept("content", text, origin=CV + "orig_model", method=CV + "meth_llmChoice", run_id=run)


def under(sync: psycopg.Connection) -> list[tuple[uuid.UUID, uuid.UUID]]:
    return sync.execute("SELECT concept_id, broader_id FROM concept_broader").fetchall()


async def test_a_new_label_lies_under_a_concept_that_stands(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    run, above = add_run(sync, document), add_concept(sync, None, "Elektrik")
    rejected = add_concept(sync, document, "Technik", review_status_iri=CV + "rev_rejected")

    made = await propose_content(connection, document, named(run), above)
    assert (await propose_content(connection, document, named(run, "Licht"), rejected)).concept is not None

    assert under(sync) == [(made.concept, above)]


async def test_a_rejected_proposal_beside_a_homonym_is_not_taken_up(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    add_concept(sync, None, "Strom", qualifier="Gewässer")
    refused = add_concept(sync, document, "Strom", review_status_iri=CV + "rev_rejected")

    found = await propose_content(connection, document, named(add_run(sync, document)), None)

    assert (found.concept, set(found.rejected)) == (None, {refused})


@pytest.mark.parametrize("standing", ["of a run before", "confirmed", "something under it"])
async def test_a_concept_there_already_gets_no_broader_one(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID, standing: str
) -> None:
    run, above = add_run(sync, document), add_concept(sync, None, "Elektrik")
    # another meaning goes by the label: it names no one concept beyond doubt, and the proposal is looked up
    label(sync, add_concept(sync, None, "Stromkreis"), "Strom", "ambiguous")
    if standing == "confirmed":
        there = add_concept(sync, document, "Elektrischer Strom", run_id=run)
        confirm(sync, there)
        merge(sync, add_concept(sync, document, "Strom"), there, uuid.uuid4())
    else:
        there = add_concept(sync, document, "Strom", run_id=None if standing == "of a run before" else run)
    if standing == "something under it":
        sync.execute("INSERT INTO concept_broader (concept_id, broader_id) VALUES (%s, %s)", (above, there))
    before = under(sync)

    assert (await propose_content(connection, document, named(run), above)).concept == there

    assert under(sync) == before


async def test_a_rejected_homonym_with_a_qualifier_answers_no_bare_label(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    rejected = {"review_status_iri": CV + "rev_rejected"}
    add_concept(sync, document, "Bank", qualifier="Möbel", **rejected)
    assert (await named_by(connection, document, ["bank"]))["bank"].open
    made = await propose_content(connection, document, named(add_run(sync, document), "Bank"), None)
    assert made.concept is not None

    add_concept(sync, document, "Strom", qualifier="Gewässer", **rejected)
    bare = add_concept(sync, document, "Strom", **rejected)
    assert bare in (await named_by(connection, document, ["strom"]))["strom"].rejected

    add_concept(sync, document, "Feld", qualifier="Acker", **rejected)
    field = add_concept(sync, None, "Feld")
    assert (await named_by(connection, document, ["feld"]))["feld"].concept == field


@pytest.mark.parametrize("into", ["the one named", "another", "a rejected one"])
async def test_an_ambiguous_label_counts_for_what_its_concept_was_merged_into(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID, into: str
) -> None:
    current, river = add_concept(sync, None, "Strom"), add_concept(sync, None, "Fluss")
    refused = add_concept(sync, document, "Bach", review_status_iri=CV + "rev_rejected")
    source = add_concept(sync, document, "Elektrizität")
    label(sync, source, "Strom", "ambiguous")
    merge(sync, source, {"the one named": current, "another": river}.get(into, refused), uuid.uuid4())

    found = (await named_by(connection, document, ["strom"]))["strom"]

    assert found.concept == (None if into == "another" else current)


async def test_a_run_follows_a_merge_beside_an_ambiguous_name(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    # what a run links is proposed alone; a person's choice does not (app/db/concept_by_hand.py)
    current = add_concept(sync, None)
    elsewhere = add_document(sync, add_conversion(sync, b"\x02" * 32))
    merge(sync, add_concept(sync, elsewhere, "Strom"), current, uuid.uuid4())
    label(sync, add_concept(sync, None, "Fluss"), "Strom", "ambiguous")

    found = await propose_content(connection, document, named(add_run(sync, document)), None)

    assert found.concept == current
