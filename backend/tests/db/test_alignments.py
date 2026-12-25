"""Alignments written and read (app/db/alignments.py; plan M3c C1): what a person decided stays, a proposal of
an older label gives way, and a merged concept's are read at its target without being rewritten."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.alignments import (
    NewAlignment,
    add_alignments,
    alignments_of,
    end_alignment_run,
    start_alignment_run,
)
from app.db.migrate import migrate
from app.domain.alignment import target_iri
from app.jobs.queue import Job
from tests.db.alignment_rows import add_alignment, seed_alignment_vocabulary
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import CV
from tests.db.test_nodes import waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

OLD, NEW = "a" * 64, "b" * 64  # of the label before and now
FIRST, SECOND, THIRD = (target_iri("wikidata", f"Q90000000{number}") for number in (1, 2, 3))
PROPOSED, CONFIRMED, REJECTED = CV + "rev_proposed", CV + "rev_confirmed", CV + "rev_rejected"
EXACT = CV + "rel_exactMatch"


@pytest.fixture
def sync(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_alignment_vocabulary(opened)
        yield opened


@pytest.fixture
async def connection(sync: psycopg.Connection, database_url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as opened:
        yield opened


@pytest.fixture
def concept(sync: psycopg.Connection) -> uuid.UUID:
    return add_concept(sync, None)


def by_rule(source: uuid.UUID, target: str = FIRST, **changes: Any) -> NewAlignment:
    return replace(
        NewAlignment(
            source_id=source,
            system="wikidata",
            target_iri=target,
            target_label="Erfundene Folge",
            target_version="2026-12-01",
            relation=CV + "rel_closeMatch",
            origin=CV + "orig_rule",
            method=CV + "meth_pattern",
            rule_id="n2.title",
            confidence=Decimal("0.6"),
            candidate_rank=None,
            source_hash=OLD,
            run_id=None,
        ),
        **changes,
    )


async def targets(connection: psycopg.AsyncConnection, concept: uuid.UUID) -> dict[str, tuple[Any, ...]]:
    """What is read at the concept: each target's holder and review status."""
    rows = (await alignments_of(connection, [concept]))[concept]
    assert len({row.target_iri for row in rows}) == len(rows)
    return {row.target_iri: (row.source_id, row.review_status) for row in rows}


def job() -> Job:
    return Job(
        id=uuid.uuid4(), kind="align.run", lane="a", payload={}, attempts=2, max_attempts=3,
        lease_owner="w", lease_token=uuid.uuid4(), trace_id=None,
    )  # fmt: skip


async def started(sync: psycopg.Connection, connection: psycopg.AsyncConnection, *asked: str) -> uuid.UUID:
    """A run of a job that is there, with the model and the prompt ``asked`` or none."""
    running = job()
    sync.execute("INSERT INTO job_lane (lane) VALUES ('a')")
    sync.execute(
        "INSERT INTO job (id, kind, lane, payload) VALUES (%s, %s, 'a', '{}')", (running.id, running.kind)
    )
    model, prompt = asked or (None, None)
    return await start_alignment_run(connection, running, model, prompt)


async def test_an_alignment_says_what_was_proposed(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    run = await started(sync, connection)
    chosen = by_rule(
        concept, SECOND, origin=CV + "orig_model", method=CV + "meth_llmChoice", rule_id=None,
        candidate_rank=2, run_id=run,
    )  # fmt: skip
    empty = add_concept(sync, None, "Strom")

    made = await add_alignments(connection, [by_rule(concept), chosen])

    found = await alignments_of(connection, [concept, empty])
    assert found[empty] == []
    first, second = found[concept]
    assert [first.id, second.id] == made
    assert (first.read_at, first.source_id, first.system) == (concept, concept, "wikidata")
    assert (first.target_iri, first.target_label, first.target_version) == (
        FIRST, "Erfundene Folge", "2026-12-01",
    )  # fmt: skip
    assert (first.relation, first.origin, first.rule_id, first.method) == (
        CV + "rel_closeMatch", CV + "orig_rule", "n2.title", CV + "meth_pattern",
    )  # fmt: skip
    assert (first.review_status, first.confidence, first.source_hash, first.revision) == (
        PROPOSED, Decimal("0.6"), OLD, 1,
    )  # fmt: skip
    assert (first.candidate_rank, first.rationale, first.reviewed_by_role) == (None, None, None)
    assert (second.origin, second.rule_id, second.candidate_rank) == (CV + "orig_model", None, 2)
    assert sync.execute("SELECT run_id FROM alignment ORDER BY target_iri").fetchall() == [(None,), (run,)]


async def test_nothing_is_added_and_nothing_asked_for_is_nothing(connection: psycopg.AsyncConnection) -> None:
    assert await add_alignments(connection, []) == []
    assert await alignments_of(connection, []) == {}


async def test_a_target_there_or_named_twice_is_written_once(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    (made,) = await add_alignments(connection, [by_rule(concept), by_rule(concept)])

    assert await add_alignments(connection, [by_rule(concept, target_version="2027-01-01")]) == []

    assert sync.execute("SELECT id, target_version FROM alignment").fetchall() == [(made, "2026-12-01")]
    # nor is an entity left that no alignment has
    assert sync.execute("SELECT count(*) FROM entity WHERE kind = 'alignment'").fetchone() == (1,)


@pytest.mark.parametrize("hashed", [OLD, NEW], ids=["the same label", "another label"])
async def test_a_rejected_target_is_not_proposed_again(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID, hashed: str
) -> None:
    rejected = add_alignment(sync, concept, review_status_iri=REJECTED, revision=2)

    assert await add_alignments(connection, [by_rule(concept, source_hash=hashed)]) == []

    (row,) = (await alignments_of(connection, [concept]))[concept]
    assert (row.id, row.review_status) == (rejected, REJECTED)


async def test_an_untouched_proposal_of_an_older_label_is_replaced(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    other = add_concept(sync, None, "Strom")
    record = target_iri("gnd", "900000001")
    old = await add_alignments(
        connection,
        [
            by_rule(concept), by_rule(concept, SECOND), by_rule(concept, THIRD, source_hash=NEW),
            by_rule(concept, record, system="gnd"), by_rule(other),
        ],
    )  # fmt: skip
    kept = old[2:]  # of the label as it is, of another system, of another concept

    made = await add_alignments(connection, [by_rule(concept, SECOND, source_hash=NEW)])

    assert len(made) == 1
    left = sync.execute("SELECT id FROM alignment ORDER BY id").fetchall()
    assert [row for (row,) in left] == sorted([*kept, *made])


@pytest.mark.parametrize(
    "decided",
    [
        {"review_status_iri": CONFIRMED},
        {"review_status_iri": REJECTED},
        {"origin_iri": CV + "orig_human"},
        {"revision": 3},  # a decision taken back: a person has seen it
    ],
    ids=["confirmed", "rejected", "set by hand", "taken back"],
)
async def test_a_decision_outlives_a_new_label(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID, decided: dict[str, Any]
) -> None:
    # by its mark alone, whatever else the row says
    kept = add_alignment(sync, concept, **decided)

    (made,) = await add_alignments(connection, [by_rule(concept, SECOND, source_hash=NEW)])

    rows = (await alignments_of(connection, [concept]))[concept]
    assert {row.id for row in rows} == {kept, made}


async def test_a_merged_concept_s_alignments_are_read_at_its_target(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    middle, target = add_concept(sync, None, "Strom"), add_concept(sync, None, "Elektrischer Strom")
    add_alignment(sync, concept, target_iri=FIRST, review_status_iri=CONFIRMED)
    add_alignment(sync, concept, target_iri=SECOND)
    add_alignment(sync, middle, target_iri=SECOND, review_status_iri=REJECTED)
    add_alignment(sync, target, target_iri=FIRST)
    add_alignment(sync, target, target_iri=SECOND)
    add_alignment(sync, target, target_iri=THIRD)
    merge(sync, concept, middle, uuid.uuid4())
    merge(sync, middle, target, uuid.uuid4())

    # each target once, a person's word before the machine's, whoever of the three it was said of
    assert await targets(connection, target) == {
        FIRST: (concept, CONFIRMED), SECOND: (middle, REJECTED), THIRD: (target, PROPOSED),
    }  # fmt: skip


async def test_of_two_decisions_on_a_target_the_concept_s_own_is_read(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    add_alignment(sync, target, review_status_iri=REJECTED, updated_at="2026-01-01")
    add_alignment(sync, concept, review_status_iri=CONFIRMED, updated_at="2026-02-01")
    merge(sync, concept, target, uuid.uuid4())

    assert await targets(connection, target) == {FIRST: (target, REJECTED)}


async def test_of_two_decisions_on_what_was_merged_the_latest_is_read(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    other, target = add_concept(sync, None, "Strom"), add_concept(sync, None, "Elektrischer Strom")
    # the later one at the higher id: neither the ids' order nor the earlier decision gives it
    first, second = sorted(add_alignment(sync, each) for each in (concept, other))
    decide = "UPDATE alignment SET review_status_iri = %s, updated_at = %s WHERE id = %s"
    sync.execute(decide, (CONFIRMED, "2026-01-01", first))
    sync.execute(decide, (REJECTED, "2026-02-01", second))
    for each in (concept, other):
        merge(sync, each, target, uuid.uuid4())

    (row,) = (await alignments_of(connection, [target]))[target]

    assert (row.id, row.review_status) == (second, REJECTED)


async def test_two_exact_matches_that_a_merge_brought_together_are_both_read(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    other, target = add_concept(sync, None, "Strom"), add_concept(sync, None, "Elektrischer Strom")
    exact = {"relation_iri": EXACT, "review_status_iri": CONFIRMED}
    add_alignment(sync, concept, target_iri=FIRST, **exact)
    add_alignment(sync, other, target_iri=SECOND, **exact)
    for each in (concept, other):
        merge(sync, each, target, uuid.uuid4())

    rows = (await alignments_of(connection, [target]))[target]

    assert [(row.source_id, row.target_iri, row.relation) for row in rows] == [
        (concept, FIRST, EXACT), (other, SECOND, EXACT),
    ]  # fmt: skip


async def test_an_undone_merge_gives_them_back(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    add_alignment(sync, concept, review_status_iri=REJECTED)
    merge(sync, concept, target, uuid.uuid4())
    assert await targets(connection, target) == {FIRST: (concept, REJECTED)}

    merge(sync, concept, None)

    assert await targets(connection, target) == {}
    assert await targets(connection, concept) == {FIRST: (concept, REJECTED)}


async def test_what_was_decided_of_a_concept_now_the_same_is_not_proposed_again(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    sibling, target = add_concept(sync, None, "Strom"), add_concept(sync, None, "Elektrischer Strom")
    add_alignment(sync, concept, target_iri=FIRST, review_status_iri=REJECTED)
    add_alignment(sync, concept, target_iri=SECOND)  # nobody's word yet
    for each in (concept, sibling):
        merge(sync, each, target, uuid.uuid4())

    for source in (sibling, target):  # merged itself meanwhile, or not
        made = await add_alignments(connection, [by_rule(source, FIRST), by_rule(source, SECOND)])
        assert len(made) == 1

    assert (await targets(connection, target))[FIRST] == (concept, REJECTED)


async def test_a_row_that_does_not_fit_leaves_all_as_it_was(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    competency = add_competency(sync, None, concept)
    await add_alignments(connection, [by_rule(concept)])

    with pytest.raises(errors.CheckViolation):
        await add_alignments(connection, [by_rule(concept, SECOND, source_hash=NEW), by_rule(competency)])

    assert await targets(connection, concept) == {FIRST: (concept, PROPOSED)}


async def test_two_replicas_add_one_target_once(
    database_url: str, sync: psycopg.Connection, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    async with (
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as second,
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as watcher,
    ):
        async with connection.transaction():
            (made,) = await add_alignments(connection, [by_rule(concept)])
            waiting = asyncio.create_task(add_alignments(second, [by_rule(concept)]))
            await waiting_for_a_lock(watcher, second.info.backend_pid)
        assert await waiting == []

    assert sync.execute("SELECT id FROM alignment").fetchall() == [(made,)]


async def test_a_run_says_what_it_asked_and_ends_once(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    run = await started(sync, connection, "modell", "n2/1")
    asked = "SELECT attempt, model, prompt_version, raw_response_key, job_id IS NOT NULL FROM alignment_run"
    assert sync.execute(asked).fetchall() == [(2, "modell", "n2/1", f"runs/{run}/n2", True)]

    await end_alignment_run(connection, run, "budget_exhausted", {"linked": 1})
    await end_alignment_run(connection, run, "done", {"linked": 2})

    ended = "SELECT outcome, result, finished_at IS NOT NULL FROM alignment_run"
    assert sync.execute(ended).fetchall() == [("budget_exhausted", {"linked": 1}, True)]


async def test_a_run_of_rules_keeps_no_answers(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    await started(sync, connection)

    found = sync.execute("SELECT model, prompt_version, raw_response_key, outcome FROM alignment_run")
    assert found.fetchall() == [(None, None, None, None)]
