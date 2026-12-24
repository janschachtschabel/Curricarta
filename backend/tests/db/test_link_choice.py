"""What a new label of the model's makes (app/db/link_choice.py; plan M3b E5): no concept the editors rejected
again, and a broader concept for this run's own proposals alone. The rest: tests/pipeline/test_n1_link.py."""

import uuid

import psycopg
import pytest

from app.db.concepts import NewConcept
from app.db.link_choice import propose_content
from tests.db.concept_rows import add_concept, confirm, merge
from tests.db.l1 import CV, add_run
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
    assert await propose_content(connection, document, named(run, "Licht"), rejected) is not None

    assert under(sync) == [(made, above)]


async def test_a_rejected_proposal_beside_a_homonym_is_not_taken_up(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    add_concept(sync, None, "Strom", qualifier="Gewässer")
    add_concept(sync, document, "Strom", review_status_iri=CV + "rev_rejected")

    assert await propose_content(connection, document, named(add_run(sync, document)), None) is None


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

    assert await propose_content(connection, document, named(run), above) == there

    assert under(sync) == before
