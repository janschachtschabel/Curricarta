"""The job align.run (app/pipeline/alignment.py; plan M3c C3): every confirmed concept looked up by rule in
the authority data loaded, each once a label and release. Every entry is invented."""

import asyncio
import socket
import uuid
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from app.db.alignment_lookup import gnd_due_again
from app.db.alignments import AlignmentRow, alignments_of
from app.db.concepts import lock_concepts
from app.domain.alignment import source_hash, target_iri
from app.jobs.context import JobContext
from app.jobs.handlers import make_handlers
from app.jobs.outcome import PermanentError
from app.jobs.queue import LeaseLost, account_lane, complete, enqueue, requeue_expired
from app.jobs.worker import Worker
from app.pipeline import alignment
from app.pipeline.alignment import ALIGN_KIND, ALIGNMENT_KEY, align_concepts
from app.usage.admission import MODEL_JOB_KINDS
from tests.db.alignment_rows import add_alignment
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import CV
from tests.db.test_authority_search import entry, iri, load, skill
from tests.pipeline.n1_link_support import sync
from tests.pipeline.n1_support import claimed, n1_context
from tests.pipeline.test_run import rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures

FIRST, SECOND = "Q900000001", "Q900000002"
RECORD, OTHER = "900000001", "900000002"
CONFIRMED = {"review_status_iri": CV + "rev_confirmed", "reviewed_by_role": "redaktion", "revision": 2}
REJECTED = CONFIRMED | {"review_status_iri": CV + "rev_rejected"}
NOTHING = dict.fromkeys(("linked", "open", "none", "kept", "changed", "not_loaded"), 0)


@pytest.fixture
def context(setup: Any, tmp_path: Path, database_url: str) -> JobContext:
    return n1_context(setup[0], tmp_path, None, database_url)


@pytest.fixture
def db(setup: Any) -> psycopg.AsyncConnection:
    connection: psycopg.AsyncConnection = setup[1]
    return connection


async def aligned(db: psycopg.AsyncConnection, context: JobContext) -> dict[str, int]:
    """What a run started now counts; its job done with, for the next."""
    await enqueue(db, ALIGN_KIND, account_lane(uuid.uuid4()), unique_key=ALIGNMENT_KEY)
    return await attempted(db, context)


async def attempted(db: psycopg.AsyncConnection, context: JobContext) -> dict[str, int]:
    """What the waiting job's next attempt counts."""
    job = await claimed(db, ALIGN_KIND)
    try:
        await align_concepts(context, job)
    finally:
        await complete(db, job, None)
    [(outcome, result)] = await rows(
        db,
        "SELECT outcome, result FROM alignment_run WHERE job_id = %s AND attempt = %s",
        job.id,
        job.attempts,
    )
    assert (outcome, set(result)) == ("done", set(NOTHING))
    counts: dict[str, int] = result
    return counts


async def of(db: psycopg.AsyncConnection, concept: uuid.UUID) -> list[AlignmentRow]:
    return (await alignments_of(db, [concept]))[concept]


async def linked(db: psycopg.AsyncConnection, concept: uuid.UUID) -> dict[str, str | None]:
    """The concept's targets, each with the rule that proposed it."""
    return {row.target_iri: row.rule_id for row in await of(db, concept)}


async def looked_up(db: psycopg.AsyncConnection, concept: uuid.UUID) -> dict[str, str]:
    found = await rows(db, "SELECT system, outcome FROM alignment_lookup WHERE source_id = %s", concept)
    return dict(found)


async def everything(db: psycopg.AsyncConnection) -> list[tuple[Any, ...]]:
    return [
        *await rows(db, "SELECT * FROM alignment ORDER BY id"),
        *await rows(db, "SELECT * FROM alignment_lookup ORDER BY source_id, system"),
    ]


def rename(sync: psycopg.Connection, concept: uuid.UUID, label: str) -> None:
    sync.execute(
        "UPDATE concept SET pref_label = %s, label_key = %s WHERE id = %s", (label, label.casefold(), concept)
    )


def counted(**counts: int) -> dict[str, int]:
    return NOTHING | counts


async def test_a_locked_interpretation_aligns_nothing(
    setup: Any, tmp_path: Path, database_url: str, sync: psycopg.Connection
) -> None:
    pool, db = setup
    add_concept(sync, None, "Folge")
    await load(db, "wikidata", entry(FIRST, "Folge"))
    job_id = await enqueue(db, ALIGN_KIND, account_lane(uuid.uuid4()), unique_key=ALIGNMENT_KEY)
    handlers = make_handlers(n1_context(pool, tmp_path, None, database_url, interpretation_enabled=False))

    assert await Worker(pool, {ALIGN_KIND: handlers[ALIGN_KIND]}, owner="w1").run_once() is True

    assert await rows(db, "SELECT status, error->>'code' FROM job WHERE id = %s", job_id) == [
        ("failed", "interpretation_locked")
    ]
    for table in ("alignment", "alignment_lookup", "alignment_run"):
        assert await rows(db, f"SELECT FROM {table}") == []


async def test_every_confirmed_concept_is_looked_up_by_rule(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    alone, homonym, unknown = (add_concept(sync, None, label) for label in ("Folge", "Reihe", "Kette"))
    competency = add_competency(sync, None, alone)
    alike = add_competency(sync, None, homonym, pref_label="Reihen erfinden", label_key="reihen erfinden")
    await load(
        db, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"), entry("Q900000003", "Reihe (Kunst)")
    )
    await load(db, "gnd", entry(OTHER, "Liste", kind="subject"))
    await load(db, "esco", skill(1, "Stromstärke anwenden"), skill(2, "erfundene Reihen ordnen"), version="9")

    assert await aligned(db, context) == counted(linked=2, open=2, none=4)

    [row] = await of(db, alone)
    [(run,)] = await rows(db, "SELECT id FROM alignment_run")
    assert (row.system, row.target_iri, row.target_label, row.target_version) == (
        "wikidata", target_iri("wikidata", FIRST), "Folge", "1",
    )  # fmt: skip
    assert (row.origin, row.rule_id, row.method, row.relation) == (
        CV + "orig_rule", "n2.title", CV + "meth_reconciliation", CV + "rel_closeMatch",
    )  # fmt: skip
    assert (row.review_status, float(row.confidence or 0), row.candidate_rank, row.source_hash) == (
        CV + "rev_proposed", 0.7, None, source_hash("Folge", ""),
    )  # fmt: skip
    assert await rows(db, "SELECT DISTINCT run_id FROM alignment") == [(run,)]
    assert await linked(db, competency) == {iri(1): "n2.skill"}
    assert [await linked(db, each) for each in (homonym, unknown, alike)] == [{}, {}, {}]
    # each has its row, also where nothing was found: else it were due for ever
    assert await looked_up(db, alone) == {"wikidata": "linked", "gnd": "none"}
    assert await looked_up(db, homonym) == {"wikidata": "open", "gnd": "none"}
    assert await looked_up(db, unknown) == {"wikidata": "none", "gnd": "none"}
    assert (await looked_up(db, competency), await looked_up(db, alike)) == (
        {"esco": "linked"}, {"esco": "open"},
    )  # fmt: skip
    [(progress,)] = await rows(db, "SELECT progress FROM job")
    assert progress == {"code": "align_concepts", "params": {"done": 8}}


async def test_the_gnd_follows_an_item_linked_in_the_same_run(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    await load(db, "wikidata", entry(FIRST, "Folge"))
    await load(db, "gnd", entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST))

    assert await aligned(db, context) == counted(linked=2, not_loaded=1)

    assert await linked(db, concept) == {
        target_iri("wikidata", FIRST): "n2.title", target_iri("gnd", RECORD): "n2.item",
    }  # fmt: skip


async def test_a_second_run_changes_nothing(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    for label in ("Folge", "Reihe"):
        add_concept(sync, None, label)
    await load(db, "wikidata", entry(FIRST, "Folge"))
    await load(db, "gnd", entry(RECORD, "Folge", kind="subject", same_as=FIRST))
    await aligned(db, context)
    before = await everything(db)

    assert await aligned(db, context) == counted(not_loaded=1)

    after = await everything(db)
    assert after == before


async def test_a_run_begun_again_goes_on_where_it_stopped(
    db: psycopg.AsyncConnection,
    context: JobContext,
    sync: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(alignment, "BATCH", 2)
    concepts = sorted(add_concept(sync, None, f"Folge {number}") for number in range(5))
    await load(db, "wikidata", *(entry(f"Q90000000{number}", f"Folge {number}") for number in range(5)))

    async def lost(connection: psycopg.AsyncConnection, *_: Any, **__: int) -> None:
        await connection.execute("UPDATE job SET lease_expires_at = now() - interval '1 second'")

    with monkeypatch.context() as patched:
        patched.setattr(alignment, "report", lost)
        with pytest.raises(LeaseLost):
            await enqueue(db, ALIGN_KIND, "lane", unique_key=ALIGNMENT_KEY)
            await align_concepts(context, await claimed(db, ALIGN_KIND))
    assert [bool(await looked_up(db, each)) for each in concepts] == [True, True, False, False, False]
    assert await rows(db, "SELECT outcome, result FROM alignment_run") == [
        ("failed", {"failure": "LeaseLost"})
    ]
    await requeue_expired(db)
    sync.execute("UPDATE job SET run_after = now()")

    assert await attempted(db, context) == counted(linked=3, not_loaded=2)

    assert [len(await of(db, each)) for each in concepts] == [1] * 5


async def test_a_source_not_loaded_is_passed_by(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    await load(db, "gnd", entry(RECORD, "Folge", kind="subject"))

    assert await aligned(db, context) == counted(linked=1, not_loaded=2)

    assert await linked(db, concept) == {target_iri("gnd", RECORD): "n2.name"}
    assert await looked_up(db, concept) == {"gnd": "linked"}


async def test_nothing_loaded_fails_with_its_code(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    add_concept(sync, None, "Folge")
    await load(db, "kldb", entry("99999", "Erfundener Beruf", kind="kldb"))  # nothing a concept is linked to

    with pytest.raises(PermanentError) as refused:
        await aligned(db, context)

    assert refused.value.code == "authority_not_loaded"
    assert await rows(db, "SELECT FROM alignment_run") == []


async def test_the_run_asks_no_model_and_no_net(
    setup: Any, tmp_path: Path, database_url: str, sync: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, db = setup
    concept = add_concept(sync, None, "Folge")
    await load(db, "wikidata", entry(FIRST, "Folge"))
    asked: list[object] = []
    known, look_up = {conninfo_to_dict(database_url).get("host")}, socket.getaddrinfo

    def noted(host: Any, *args: Any, **values: Any) -> Any:
        if host not in known:
            asked.append("a host")
        return look_up(host, *args, **values)

    def model(*args: Any) -> Any:
        asked.append("the model")
        raise AssertionError

    monkeypatch.setattr(socket, "getaddrinfo", noted)

    await aligned(db, n1_context(pool, tmp_path, model, database_url))

    assert (asked, len(await of(db, concept))) == ([], 1)
    assert await rows(db, "SELECT model, prompt_version, raw_response_key FROM alignment_run") == [
        (None, None, None)
    ]
    assert ALIGN_KIND not in MODEL_JOB_KINDS


async def meanwhile(
    db: psycopg.AsyncConnection, context: JobContext, url: str, change: Any
) -> dict[str, int]:
    """What a run counts where ``change`` is made, under the concepts' lock, after it read its first batch and
    before it wrote it."""
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as person,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        waiting: asyncio.Task[dict[str, int]] | None = None
        try:
            async with person.transaction():
                await lock_concepts(person)
                waiting = asyncio.create_task(aligned(db, context))
                for _ in range(200):
                    found = await rows(
                        watcher,
                        "SELECT pid FROM pg_stat_activity WHERE datname = current_database()"
                        " AND wait_event_type = 'Lock' AND wait_event = 'advisory'",
                    )
                    if found or waiting.done():
                        break
                    await asyncio.sleep(0.05)
                assert found and not waiting.done()
                await person.execute(*change)
        finally:
            counts = None if waiting is None else await waiting
    assert counts is not None
    return counts


async def test_a_decision_made_meanwhile_stays(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, database_url: str
) -> None:
    concept, other = add_concept(sync, None, "Folge"), add_concept(sync, None, "Reihe")
    await load(db, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"))
    # seen by nobody when the run reads: one of them is rejected, of the other another entry is confirmed
    proposed = add_alignment(sync, concept, target_iri=target_iri("wikidata", FIRST))
    set_by_hand = add_alignment(sync, other, target_iri=target_iri("wikidata", "Q900000009"))
    decide = (
        "UPDATE alignment SET revision = 2, reviewed_by_role = 'redaktion', review_status_iri ="
        " CASE id WHEN %s THEN %s ELSE %s END WHERE id = ANY(%s)",
        (proposed, CV + "rev_rejected", CV + "rev_confirmed", [proposed, set_by_hand]),
    )

    assert await meanwhile(db, context, database_url, decide) == counted(kept=2, not_loaded=2)

    [(first, status)] = [(row.id, row.review_status) for row in await of(db, concept)]
    assert (first, status) == (proposed, CV + "rev_rejected")
    [(second, status)] = [(row.id, row.review_status) for row in await of(db, other)]
    assert (second, status) == (set_by_hand, CV + "rev_confirmed")
    # looked up all the same: nothing is due for ever
    assert await looked_up(db, concept) == await looked_up(db, other) == {"wikidata": "linked"}


@pytest.mark.parametrize("change", ["renamed", "merged"])
async def test_a_concept_another_by_now_gets_nothing(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, database_url: str, change: str
) -> None:
    concept = add_concept(sync, None, "Folge")
    target = add_concept(sync, None, "Reihe")
    await load(db, "wikidata", entry(FIRST, "Folge"))
    done: tuple[str, tuple[Any, ...]] = (
        ("UPDATE concept SET pref_label = 'Kette', label_key = 'kette' WHERE id = %s", (concept,))
        if change == "renamed"
        else (
            "UPDATE concept SET merged_into_id = %s, merge_id = %s WHERE id = %s",
            (target, target, concept),
        )
    )

    assert await meanwhile(db, context, database_url, done) == counted(none=1, changed=1, not_loaded=2)

    assert (await linked(db, concept), await looked_up(db, concept)) == ({}, {})


async def test_an_item_rejected_meanwhile_leads_to_no_record(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, database_url: str
) -> None:
    concept = add_concept(sync, None, "Folge")
    await load(db, "wikidata", entry(FIRST, "Folge"))
    await aligned(db, context)
    await load(db, "gnd", entry(RECORD, "Folge", kind="subject", same_as=FIRST))
    reject = (
        "UPDATE alignment SET revision = 2, review_status_iri = %s WHERE source_id = %s",
        (CV + "rev_rejected", concept),
    )

    assert await meanwhile(db, context, database_url, reject) == counted(changed=1, not_loaded=1)
    assert await looked_up(db, concept) == {"wikidata": "linked"}  # the GND stays due

    assert await aligned(db, context) == counted(open=1, not_loaded=1)
    assert await linked(db, concept) == {target_iri("wikidata", FIRST): "n2.title"}


async def test_a_renamed_concept_loses_what_no_one_decided_on(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept, decided, chosen = (add_concept(sync, None, label) for label in ("Folge", "Reihe", "Kette"))
    await load(db, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"))
    by_model = add_alignment(sync, chosen, target_iri=target_iri("wikidata", "Q900000009"))
    await aligned(db, context)
    sync.execute(
        "UPDATE alignment SET review_status_iri = %s, revision = 2 WHERE source_id = %s",
        (CV + "rev_confirmed", decided),
    )
    for each in (concept, decided, chosen):
        rename(sync, each, f"Erfundenes {each}")

    assert await aligned(db, context) == counted(none=2, kept=1, not_loaded=2)

    assert await linked(db, concept) == {}
    assert await linked(db, decided) == {target_iri("wikidata", SECOND): "n2.title"}
    assert [row.id for row in await of(db, chosen)] == [by_model]


async def test_a_word_of_two_titles_takes_its_record_back(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    await load(db, "gnd", entry(RECORD, "Folge", kind="subject"))
    await aligned(db, context)
    assert await linked(db, concept) == {target_iri("gnd", RECORD): "n2.name"}

    await load(db, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Folge (Mathematik)"))
    assert await aligned(db, context) == counted(open=2, not_loaded=1)

    assert await linked(db, concept) == {}
    assert await looked_up(db, concept) == {"wikidata": "open", "gnd": "open"}


async def test_a_new_item_brings_a_new_record(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept, same = add_concept(sync, None, "Folge"), add_concept(sync, None, "Reihe")
    records = (
        entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST),
        entry(OTHER, "Abfolge", kind="subject", same_as=SECOND),
        entry("900000003", "Reihe", kind="subject", same_as="Q900000003"),
    )
    await load(db, "wikidata", entry(FIRST, "Folge"), entry("Q900000003", "Reihe"))
    await load(db, "gnd", *records)
    await aligned(db, context)
    [kept] = [row.id for row in await of(db, same) if row.system == "gnd"]

    # the title is another item's now: the outcome is the same, the item is not
    await load(db, "wikidata", entry(SECOND, "Folge"), entry("Q900000003", "Reihe"), version="2")
    assert await aligned(db, context) == counted(linked=3, not_loaded=1)  # not the other's record again

    assert await linked(db, concept) == {
        target_iri("wikidata", SECOND): "n2.title", target_iri("gnd", OTHER): "n2.item",
    }  # fmt: skip
    assert kept in [row.id for row in await of(db, same)]


@pytest.mark.parametrize("same_as", [FIRST, None])
async def test_a_rejected_item_s_record_is_left_open(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, same_as: str | None
) -> None:
    concept = add_concept(sync, None, "Folge")
    add_alignment(sync, concept, target_iri=target_iri("wikidata", FIRST), **REJECTED)
    await load(db, "wikidata", entry(FIRST, "Folge"))
    await load(db, "gnd", entry(RECORD, "Folge", kind="subject", same_as=same_as))

    assert await aligned(db, context) == counted(kept=1, open=1, not_loaded=1)

    # Wikidata has a title for it, also where that is not the concept
    assert await looked_up(db, concept) == {"wikidata": "linked", "gnd": "open"}


async def test_a_rejected_item_s_record_is_left_open_without_wikidata(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    add_alignment(sync, concept, target_iri=target_iri("wikidata", FIRST), **REJECTED)
    await load(db, "gnd", entry(RECORD, "Folge", kind="subject", same_as=FIRST))

    assert await aligned(db, context) == counted(open=1, not_loaded=2)

    assert await looked_up(db, concept) == {"gnd": "open"}


@pytest.mark.parametrize(
    ("relation", "found"), [("exactMatch", {RECORD: 0.9}), ("closeMatch", {RECORD: 0.9}), ("broadMatch", {})]
)
async def test_a_confirmed_item_s_record_is_sure_where_it_is_the_same_thing(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection, relation: str,
    found: dict[str, float],
) -> None:  # fmt: skip
    concept = add_concept(sync, None, "Folge")
    # read from a label of before: a person's word counts whatever the concept is called since
    add_alignment(
        sync,
        concept,
        target_iri=target_iri("wikidata", FIRST),
        relation_iri=CV + f"rel_{relation}",
        **CONFIRMED,
    )
    await load(db, "wikidata", entry(SECOND, "Folge"))
    await load(db, "gnd", entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST))

    await aligned(db, context)

    assert {
        row.target_iri.removeprefix(target_iri("gnd", "")): float(row.confidence or 0)
        for row in await of(db, concept)
        if row.system == "gnd"
    } == found
    # beside a broader entry the concept's own is proposed, beside its own no other
    assert (target_iri("wikidata", SECOND) in await linked(db, concept)) == (relation == "broadMatch")


async def test_a_confirmed_item_counts_more_than_a_guess(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    records = [
        entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST),
        entry(OTHER, "Abfolge", kind="subject", same_as=SECOND),
    ]
    await load(db, "wikidata", entry(FIRST, "Folge"))
    await load(db, "gnd", *records)
    await aligned(db, context)
    # an editor sets another item, and leaves the guess alone
    add_alignment(sync, concept, target_iri=target_iri("wikidata", SECOND), **CONFIRMED)
    async with db.transaction():
        await lock_concepts(db)
        await gnd_due_again(db, [concept])

    assert await aligned(db, context) == counted(linked=1, not_loaded=1)
    [record] = [row for row in await of(db, concept) if row.system == "gnd"]
    assert (record.target_iri, float(record.confidence or 0)) == (target_iri("gnd", OTHER), 0.9)

    await load(db, "wikidata", entry(FIRST, "Folge"), version="2")
    assert await aligned(db, context) == counted(kept=1, not_loaded=1)
    assert set(await linked(db, concept)) == {target_iri("wikidata", SECOND), target_iri("gnd", OTHER)}


@pytest.mark.parametrize("change", ["renamed", "taken apart"])
async def test_the_gnd_waits_for_wikidata_s_word_on_the_present_label(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:  # fmt: skip
    """Changed between Wikidata's turn and the GND's: that a word is a homonym is not known yet."""
    before, concept = sorted(add_concept(sync, None, f"Kette {number}") for number in range(2))
    if change == "taken apart":  # merged so far, and behind the page Wikidata's turn has reached
        rename(sync, before, "Reihe")
    merge(sync, before, concept, uuid.uuid4())
    await load(db, "wikidata", entry(FIRST, "Reihe"), entry(SECOND, "Reihe (Kunst)"))
    await load(db, "gnd", entry(RECORD, "Reihe", kind="subject"))

    async def between(*_: Any, **values: int) -> None:
        if values["done"] == 1:  # Wikidata's only batch is written
            if change == "renamed":
                rename(sync, concept, "Reihe")
            else:
                merge(sync, before, None)

    with monkeypatch.context() as patched:
        patched.setattr(alignment, "report", between)
        first = await aligned(db, context)

    assert first == counted(none=1 if change == "renamed" else 2, changed=1, not_loaded=1)
    assert await rows(db, "SELECT FROM alignment") == []
    assert await aligned(db, context) == counted(open=2, not_loaded=1)
    assert await aligned(db, context) == counted(not_loaded=1)  # nothing stays due


async def test_an_item_read_from_an_older_label_leads_to_no_record(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Folge")
    add_alignment(sync, concept, target_iri=target_iri("wikidata", FIRST))  # the model's, of another hash
    await load(db, "gnd", entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST))

    assert await aligned(db, context) == counted(none=1, not_loaded=2)

    assert await looked_up(db, concept) == {"gnd": "none"}


async def test_a_decision_on_what_was_merged_into_the_concept_stays(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    concept, before = add_concept(sync, None, "Folge"), add_concept(sync, None, "Abfolge")
    rejected = add_alignment(sync, before, target_iri=target_iri("wikidata", FIRST), **REJECTED)
    merge(sync, before, concept, uuid.uuid4())
    await load(db, "wikidata", entry(FIRST, "Folge"))

    assert await aligned(db, context) == counted(kept=1, not_loaded=2)

    assert await rows(db, "SELECT id FROM alignment") == [(rejected,)]


async def test_a_release_swapped_during_a_run_is_read_from_there_on(
    db: psycopg.AsyncConnection,
    context: JobContext,
    sync: psycopg.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(alignment, "BATCH", 1)
    first, second = sorted(add_concept(sync, None, label) for label in ("Folge", "Reihe"))
    titles = (entry(FIRST, "Folge"), entry(SECOND, "Reihe"))
    await load(db, "wikidata", *titles)
    swapped: list[bool] = []

    async def swap(*_: Any, **__: int) -> None:
        if not swapped:
            swapped.append(True)
            await load(db, "wikidata", *titles, version="2")
            # for the first time
            records = ((RECORD, "Folge", FIRST), (OTHER, "Reihe", SECOND))
            await load(db, "gnd", *(entry(r, name, kind="subject", same_as=q) for r, name, q in records))

    monkeypatch.setattr(alignment, "report", swap)

    assert await aligned(db, context) == counted(linked=3, changed=1, not_loaded=1)
    assert [(await of(db, each))[-1].target_version for each in (first, second)] == ["1", "2"]

    # the one looked up in the release before is due again, and keeps its proposal
    of_wikidata = "SELECT * FROM alignment WHERE system = 'wikidata' ORDER BY id"
    proposed = await rows(db, of_wikidata)
    assert await aligned(db, context) == counted(linked=2, not_loaded=1)  # and its record, which waited
    assert await rows(db, of_wikidata) == proposed
    assert await aligned(db, context) == counted(not_loaded=1)


async def test_the_rule_and_the_model_share_one_key(db: psycopg.AsyncConnection) -> None:
    assert (alignment.CHOOSE_KIND, ALIGNMENT_KEY) == ("align.choose", "alignment")
    assert ALIGN_KIND in make_handlers(context=None)  # type: ignore[arg-type]


async def test_a_label_changed_and_its_title_the_same_keeps_the_record(
    db: psycopg.AsyncConnection, context: JobContext, sync: psycopg.Connection
) -> None:
    """Renamed between Wikidata's turn and the GND's: the record waits for the item read from the new name."""
    concept = add_concept(sync, None, "Folge")
    await load(db, "wikidata", entry(FIRST, "Folge"))
    await aligned(db, context)
    rename(sync, concept, "folge")
    await load(db, "gnd", entry(RECORD, "Aufeinanderfolge", kind="subject", same_as=FIRST))
    # as such a run left it
    sync.execute(
        "INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"
        " SELECT %s, 'gnd', %s, active_release_id, 'open' FROM authority_source WHERE source = 'gnd'",
        (concept, source_hash("folge", "")),
    )

    assert await aligned(db, context) == counted(linked=2, not_loaded=1)

    assert await linked(db, concept) == {
        target_iri("wikidata", FIRST): "n2.title", target_iri("gnd", RECORD): "n2.item",
    }  # fmt: skip
