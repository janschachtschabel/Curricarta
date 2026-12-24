"""A case no entry fits, closed by the editors (app/db/alignment_cases.py; plan M3c D1)."""

import uuid

import psycopg
import pytest

from app.db.alignment_cases import NoCase, ProposalWaiting, close_case
from app.db.alignment_lookup import due_sources
from app.db.alignment_proposals import alignments_to_review
from app.db.concept_standing import StaleConcept
from app.domain.alignment import System, source_hash
from tests.db.concept_rows import add_concept, merge
from tests.db.test_alignment_review import CONFIRMED, REJECTED, concept, item, looked_up, sync
from tests.db.test_nodes import connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["concept", "connection", "sync", "url"]  # the fixtures


async def closed(
    connection: psycopg.AsyncConnection, concept: uuid.UUID, revision: int = 1, system: System = "wikidata"
) -> None:
    await close_case(connection, concept, system, concept_revision=revision, role="redaktion")


async def cases(connection: psycopg.AsyncConnection) -> list[tuple[uuid.UUID, str]]:
    found = await alignments_to_review(connection, system=None, after=None, limit=9)
    return [(each.concept.id, each.system) for each in found]


@pytest.mark.parametrize("outcome", ["open", "linked"])
async def test_a_case_no_entry_fits_leaves_the_list(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID, outcome: str
) -> None:
    looked_up(sync, concept, "wikidata", outcome)
    looked_up(sync, concept, "gnd", "open")
    item(sync, concept, review_status_iri=REJECTED)
    assert await cases(connection) == [(concept, "gnd"), (concept, "wikidata")]

    await closed(connection, concept)
    await closed(connection, concept)  # once more is nothing new

    assert await cases(connection) == [(concept, "gnd")]


async def test_a_closed_case_is_due_with_another_label_or_release(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    looked_up(sync, concept, "wikidata", "open")
    release, now = uuid.uuid4(), source_hash("Stromst\u00e4rke", "")
    sync.execute("UPDATE alignment_lookup SET release_id = %s, source_hash = %s", (release, now))

    async def due(release_id: uuid.UUID) -> list[uuid.UUID]:
        found = await due_sources(connection, "wikidata", release_id, after=None, limit=9)
        return [each.id for each in found]

    await closed(connection, concept)

    assert await due(release) == []
    assert await due(uuid.uuid4()) == [concept]
    sync.execute("UPDATE concept SET pref_label = 'Masse' WHERE id = %s", (concept,))
    assert await due(release) == [concept]


async def test_a_case_with_a_proposal_to_judge_is_not_closed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    merged = add_concept(sync, None, "Strom")
    merge(sync, merged, concept, uuid.uuid4())
    looked_up(sync, concept, "wikidata", "open")
    proposed = item(sync, merged)

    with pytest.raises(ProposalWaiting) as waiting:
        await closed(connection, concept)

    assert waiting.value.alignment_id == proposed
    assert sync.execute("SELECT outcome FROM alignment_lookup").fetchall() == [("open",)]


async def test_what_is_no_case_is_not_closed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    with pytest.raises(NoCase):  # never looked up
        await closed(connection, concept)
    looked_up(sync, concept, "wikidata", "linked")
    with pytest.raises(StaleConcept):
        await closed(connection, concept, 2)
    item(sync, concept, review_status_iri=CONFIRMED)
    with pytest.raises(NoCase):
        await closed(connection, concept)
    assert sync.execute("SELECT outcome FROM alignment_lookup").fetchall() == [("linked",)]
