"""The report on the alignments (app/quality/alignment_report.py; plan M3c G1): how the proposals held before
the editors, and where the search has what they set by hand. Every entry is invented."""

import math
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
import pytest

from app.db.alignment_lookup import SOURCE_HASH, due_sources, note_lookups
from app.db.authority import active_release
from app.db.authority_search import any_skill_like
from app.db.migrate import migrate
from app.db.snapshot import snapshot
from app.domain import alignment
from app.domain.alignment import System, target_iri
from app.domain.occupation import OccupationName
from app.pipeline.n2_rules import decide_skill
from app.quality import alignment_report as module
from app.quality.alignment_report import RULES, alignment_report, main
from app.quality.alignment_sections import Coverage, Found, Precision, Report, printed
from tests.db.alignment_rows import add_alignment, seed_alignment_vocabulary
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import CV, add_entity
from tests.db.occupation_rows import KNICKER, an_occupation, of_esco
from tests.db.test_alignment_lookup import name
from tests.db.test_authority_search import entry, iri, load, skill
from tests.quality.test_retrieval_report import written
from tests.support import kept_logging, without_settings_variables

CONFIRMED, REJECTED, PROPOSED = CV + "rev_confirmed", CV + "rev_rejected", CV + "rev_proposed"
# As app/db/alignment_review.py leaves a row: set by hand, and a proposal confirmed with another relation,
# which keeps nothing of its proposer but the run
BY_HAND = {
    "origin_iri": CV + "orig_human", "method_iri": CV + "meth_manual", "confidence": None,
    "review_status_iri": CONFIRMED, "reviewed_by_role": "redaktion",
}  # fmt: skip
CHANGED = BY_HAND | {"relation_iri": CV + "rel_exactMatch", "revision": 2}
DASH = "\N{EN DASH}"
ITEMS = [f"Q90000000{number}" for number in range(10)]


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


def add_run(sync: psycopg.Connection, model: str | None = None) -> uuid.UUID:
    """A run of the rules, or of the ``model``."""
    made = add_entity(sync, "alignment_run")
    sync.execute("INSERT INTO alignment_run (id, model) VALUES (%s, %s)", (made, model))
    return made


def aligned(
    sync: psycopg.Connection, source: uuid.UUID, system: System, entry_id: str, **columns: Any
) -> None:
    add_alignment(sync, source, system=system, target_iri=target_iri(system, entry_id), **columns)


def by_rule(rule_id: str) -> dict[str, Any]:
    return {"origin_iri": CV + "orig_rule", "rule_id": rule_id}


def judged(report: Report) -> dict[tuple[str, str], Precision]:
    return {line: counts for line, counts in report.precision.items() if counts.judged}


@pytest.mark.pg
@pytest.mark.anyio
async def test_precision_of_a_hand_reckoned_set(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    rules, model = add_run(sync), add_run(sync, "a-model")
    concepts = [add_concept(sync, None, f"Begriff {number}") for number in range(4)]
    title = by_rule("n2.title") | {"run_id": rules}
    chosen = {"run_id": model, "candidate_rank": 1, "confidence": 0.7}  # as app/pipeline/n2_write.py has it
    aligned(sync, concepts[0], "wikidata", ITEMS[0], **title, review_status_iri=CONFIRMED)
    aligned(sync, concepts[1], "wikidata", ITEMS[1], **title, review_status_iri=REJECTED)
    aligned(sync, concepts[2], "wikidata", ITEMS[2], **title)  # nobody judged it
    aligned(sync, concepts[3], "wikidata", ITEMS[3], **CHANGED, run_id=rules)
    aligned(sync, concepts[1], "wikidata", ITEMS[4], **chosen, review_status_iri=CONFIRMED)
    aligned(sync, concepts[2], "wikidata", ITEMS[5], **CHANGED, run_id=model, candidate_rank=2)
    # confirmed with another relation, and rejected after that
    aligned(
        sync, concepts[2], "wikidata", ITEMS[6],
        **CHANGED | {"review_status_iri": REJECTED}, run_id=model, candidate_rank=1,
    )  # fmt: skip
    aligned(
        sync, concepts[0], "gnd", "900000001",
        **by_rule("n2.item"), run_id=rules, review_status_iri=CONFIRMED,
    )  # fmt: skip
    aligned(sync, concepts[1], "gnd", "900000002", **CHANGED, run_id=rules)
    # what a person set is no proposal, confirmed or rejected since
    aligned(sync, concepts[3], "gnd", "900000003", **BY_HAND)
    aligned(sync, concepts[3], "gnd", "900000004", **BY_HAND | {"review_status_iri": REJECTED})

    found = judged(await alignment_report(connection))

    assert found == {
        ("wikidata", "n2.title"): Precision(confirmed=2, changed=1, rejected=1),
        ("wikidata", "meth_llmChoice"): Precision(confirmed=2, changed=1, rejected=1),
        # the table does not say which of the GND's rules the changed one was of: both are judged together,
        # and neither has a rate of its own
        ("gnd", "n2.item"): Precision(confirmed=1, changed=0, rejected=0, complete=False),
        ("gnd", "n2.item/n2.name"): Precision(confirmed=2, changed=1, rejected=0),
    }
    assert math.isnan(found["gnd", "n2.item"].rate)
    assert found["wikidata", "n2.title"].rate == pytest.approx(2 / 3)


@pytest.mark.pg
@pytest.mark.anyio
async def test_each_rule_of_the_gnd_has_its_rate_while_none_was_changed(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    run, concept = add_run(sync), add_concept(sync, None)
    for number, rule, verdict in ((1, "n2.item", CONFIRMED), (2, "n2.name", REJECTED)):
        judgement = by_rule(rule) | {"run_id": run, "review_status_iri": verdict}
        aligned(sync, concept, "gnd", f"90000000{number}", **judgement)

    assert judged(await alignment_report(connection)) == {
        ("gnd", "n2.item"): Precision(confirmed=1),
        ("gnd", "n2.name"): Precision(rejected=1),
        ("gnd", "n2.item/n2.name"): Precision(confirmed=1, rejected=1),
    }


def test_every_rule_has_its_line() -> None:
    assert {rule for rules in RULES.values() for rule in rules} == alignment._RULES


def test_no_judgement_is_no_rate() -> None:
    made = Report(
        precision={("esco", "n2.skill"): Precision()},
        found={"esco": Found((), by_model=0, gone=0, not_searched=0)},
        coverage={"esco": Coverage(linked=0, open=0, without=0, not_looked_up=0)},
    )

    rows = [line.split() for line in printed(made).splitlines() if line.startswith("esco ")]

    assert rows == [
        ["esco", "n2.skill", "0", "0", "0", "0", DASH],
        ["esco", "0", DASH, DASH, DASH, "0", DASH, "0", "0"],
        ["esco", "0", "0", "0", "0", "0"],
    ]


def test_the_rates_stand_beside_their_cases() -> None:
    made = Report(
        precision={
            ("esco", "n2.skill"): Precision(confirmed=3, changed=1, rejected=1),
            ("gnd", "n2.item"): Precision(confirmed=8, rejected=4, complete=False),
        },
        found={"esco": Found((1, 10, 40, None), by_model=6, gone=2, not_searched=3)},
        coverage={"esco": Coverage(linked=1, open=2, without=3, not_looked_up=4)},
    )

    told = printed(made)

    rows = [line.split() for line in told.splitlines() if line.startswith(("esco ", "gnd "))]
    assert rows == [
        ["esco", "n2.skill", "4", "3", "1", "1", "0.750"],
        ["gnd", "n2.item", "12", "8", "0", "4", DASH],
        # at most 0.9: what the model found and the editors confirmed, the search had offered
        ["esco", "4", "0.250", "0.500", "0.750", "6", "0.900", "2", "3"],
        ["esco", "10", "1", "2", "3", "4"],
    ]


def test_the_hints_say_what_the_numbers_are_good_for() -> None:
    told = " ".join(printed(Report({}, {}, {})).split())

    # a change to make, not what the rule does; the GND by both its rules together
    assert "precision below 0.80 with 30 judged or more: change the rule to leave its cases open" in told
    assert "the GND goes by the line n2.item/n2.name" in told
    # neither bound decides on vectors
    assert "recall@40 is a lower bound" in told
    # the sample holds the search's sure misses, too, and nothing chosen before
    assert "by chance from the concepts open and without together" in told
    assert "after align.run, before align.choose and before anyone sets or closes anything in ESCO" in told
    assert 'until "set by hand" is 50 or more' in told
    assert "searched as the model is offered candidates now" in told
    assert "a concept merged into another by that one's label and alternatives alone" in told
    assert "ESCO is searched by" not in told


@pytest.mark.pg
@pytest.mark.anyio
async def test_a_confirmed_proposal_does_not_count_for_the_search(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    await load(
        connection, "esco", skill(1, "Netze planen"), skill(2, "Netze prüfen"), skill(3, "Brot backen")
    )
    rules, model = add_run(sync), add_run(sync, "a-model")
    content = add_concept(sync, None, "Netz")
    planning = add_competency(sync, None, content, pref_label="Netze planen")
    aligned(sync, planning, "esco", iri(1), **by_rule("n2.skill"), run_id=rules, review_status_iri=CONFIRMED)
    # by its method set by hand, but the run says it was proposed
    aligned(sync, planning, "esco", iri(2), **CHANGED, run_id=model, candidate_rank=2)

    assert (await alignment_report(connection)).found["esco"].ranks == ()

    aligned(sync, planning, "esco", iri(3), **BY_HAND)
    assert (await alignment_report(connection)).found["esco"] == Found(
        (None,), by_model=1, gone=0, not_searched=0
    )


@pytest.mark.pg
@pytest.mark.anyio
async def test_what_was_set_by_hand_is_searched_as_the_runs_search(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    await load(connection, "esco", skill(1, "Netze planen"), skill(2, "Netze prüfen"))
    await load(
        connection, "wikidata",
        entry(ITEMS[1], "Folge"), entry(ITEMS[2], "Folge (Mathematik)"), entry(ITEMS[3], "Reihe"),
        entry(ITEMS[4], "Kette"),
    )  # fmt: skip
    content = add_concept(sync, None, "Folge")
    name(sync, content, "Reihe", "alt")
    skilled = add_competency(sync, None, content, pref_label="Netze planen")
    # the label's titles before those of another name of the concept
    for item in ITEMS[1:5]:
        aligned(sync, content, "wikidata", item, **BY_HAND)
    aligned(sync, content, "wikidata", ITEMS[9], **BY_HAND)  # the release does not know it
    aligned(sync, content, "gnd", "900000001", **BY_HAND)  # nothing is loaded
    aligned(sync, skilled, "esco", iri(2), **BY_HAND)
    # rejected since, or its decision taken back: no target any more
    aligned(sync, skilled, "esco", iri(1), **BY_HAND | {"review_status_iri": REJECTED})
    foreign = add_concept(sync, None, "sequence", language="en")
    aligned(sync, foreign, "wikidata", ITEMS[1], **BY_HAND)  # the runs pass it by

    found = (await alignment_report(connection)).found

    assert sorted(found["wikidata"].ranks, key=lambda rank: rank or 99) == [1, 2, 3, None]
    assert (found["wikidata"].gone, found["wikidata"].not_searched) == (1, 1)
    assert found["gnd"] == Found((), by_model=0, gone=1, not_searched=0)
    assert found["esco"] == Found((2,), by_model=0, gone=0, not_searched=0)


@pytest.mark.pg
@pytest.mark.anyio
async def test_the_search_ends_where_the_model_s_list_does(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    # alike all of them, so in the order of their ids
    await load(connection, "esco", *(skill(number, "Netze planen") for number in range(1, 42)))
    planning = add_competency(sync, None, add_concept(sync, None, "Netz"), pref_label="Netze planen")
    for number in (40, 41):
        aligned(sync, planning, "esco", iri(number), **BY_HAND)

    ranks = (await alignment_report(connection)).found["esco"].ranks

    assert sorted(ranks, key=lambda rank: rank or 99) == [40, None]


@pytest.mark.pg
@pytest.mark.anyio
async def test_the_places_are_those_of_the_model_s_candidates(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    # found by nothing but the alternative, which is no preferred name there
    await load(connection, "esco", skill(1, "Backwaren fertigen", "Teigwaren herstellen"))
    pages = entry(ITEMS[1], "Folge", ambiguous=True), entry(ITEMS[2], "Folge (Mathematik)")
    await load(connection, "wikidata", *pages)
    content = add_concept(sync, None, "Folge")
    baking = add_competency(sync, None, content, pref_label="Gebäck formen")
    name(sync, baking, "Teigwaren herstellen", "alt")
    aligned(sync, baking, "esco", iri(1), **BY_HAND)
    aligned(sync, content, "wikidata", ITEMS[2], **BY_HAND)

    found = (await alignment_report(connection)).found

    assert found["esco"].ranks == (1,)
    assert found["wikidata"].ranks == (1,)  # a page of homonyms is no candidate


@pytest.mark.pg
@pytest.mark.anyio
async def test_a_name_in_another_language_is_not_searched(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    await load(connection, "wikidata", entry(ITEMS[1], "Chain"))
    concept = add_concept(sync, None, "Folge")
    name(sync, concept, "Chain", "alt", "en")
    aligned(sync, concept, "wikidata", ITEMS[1], **BY_HAND)

    assert (await alignment_report(connection)).found["wikidata"].ranks == (None,)


@pytest.mark.pg
@pytest.mark.anyio
async def test_a_merged_concept_counts_once(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    await load(connection, "wikidata", entry(ITEMS[1], "Folge"), entry(ITEMS[2], "Kette"))
    run = add_run(sync)
    into, merged = add_concept(sync, None, "Folge"), add_concept(sync, None, "Kette")
    for concept in (into, merged):
        confirmed = by_rule("n2.title") | {"run_id": run, "review_status_iri": CONFIRMED}
        aligned(sync, concept, "wikidata", ITEMS[1], **confirmed)
    aligned(sync, merged, "wikidata", ITEMS[2], **BY_HAND)
    merge(sync, merged, into)

    made = await alignment_report(connection)

    assert judged(made) == {("wikidata", "n2.title"): Precision(confirmed=1, changed=0, rejected=0)}
    # searched by what the concept is called now
    assert made.found["wikidata"].ranks == (None,)
    assert made.coverage["wikidata"] == Coverage(linked=1, open=0, without=0, not_looked_up=0)


@pytest.mark.pg
@pytest.mark.anyio
async def test_the_coverage_tells_what_became_of_each_concept(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    linked, waiting, left_open, turned_down, closed, _never = (
        add_concept(sync, None, f"Begriff {number}") for number in range(6)
    )
    add_competency(sync, None, linked)
    add_concept(sync, None, "Bereich", concept_class="area")  # has no entry anywhere
    aligned(sync, linked, "wikidata", ITEMS[1], review_status_iri=CONFIRMED)
    aligned(sync, linked, "wikidata", ITEMS[2])  # linked all the same
    aligned(sync, waiting, "wikidata", ITEMS[1])
    aligned(sync, turned_down, "wikidata", ITEMS[1], review_status_iri=REJECTED)
    # what a rule linked and a person rejected is a case again, unless the editors closed it
    for concept, outcome in ((left_open, "open"), (turned_down, "linked"), (closed, "none")):
        sync.execute(
            f"INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"  # noqa: S608
            f" SELECT c.id, 'wikidata', {SOURCE_HASH}, %s, %s FROM concept c WHERE c.id = %s",
            (uuid.uuid4(), outcome, concept),
        )

    assert (await alignment_report(connection)).coverage == {
        "wikidata": Coverage(linked=1, open=3, without=1, not_looked_up=1),
        "gnd": Coverage(linked=0, open=0, without=0, not_looked_up=6),
        "esco": Coverage(linked=0, open=0, without=0, not_looked_up=1),
    }


@pytest.mark.pg
@pytest.mark.anyio
async def test_a_competency_esco_has_no_candidate_for_is_without(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    await load(connection, "esco", skill(1, "Brot backen"))
    for content, label in (("Netz", "Netze planen"), ("Brot", "Brot kaufen")):
        add_competency(sync, None, add_concept(sync, None, content), pref_label=label)
    release = await active_release(connection, "esco")
    assert release is not None
    due = await due_sources(connection, "esco", release.id, after=None, limit=10)
    alike = await any_skill_like(connection, [source.label for source in due])
    looked = [
        (source, decide_skill(source, (), like=like).outcome) for source, like in zip(due, alike, strict=True)
    ]
    await note_lookups(connection, "esco", release.id, looked)

    coverage = (await alignment_report(connection)).coverage["esco"]

    assert coverage == Coverage(linked=0, open=1, without=1, not_looked_up=0)


@pytest.mark.pg
def test_the_report_writes_nothing_and_names_nothing(
    database_url: str, sync: psycopg.Connection, monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:  # fmt: skip
    concept = add_concept(sync, None, "Geheimbegriff")
    run = add_run(sync)
    title = by_rule("n2.title") | {"run_id": run, "review_status_iri": CONFIRMED}
    aligned(sync, concept, "wikidata", ITEMS[1], **title, target_label="Geheimziel")
    aligned(sync, concept, "gnd", "900000001", **BY_HAND, target_label="Geheimziel")
    opened: list[str] = []

    @asynccontextmanager
    async def watched(url: str) -> AsyncIterator[psycopg.AsyncConnection]:
        async with snapshot(url) as reading:
            opened.append(url)
            yield reading

    monkeypatch.setattr(module, "snapshot", watched)
    before = written(sync)
    with without_settings_variables(), kept_logging():
        monkeypatch.setenv("DATABASE_URL", database_url)
        done = main([])
        after = written(sync)
        told = capsysbinary.readouterr()
        # a rule's name is free text to the database: one that is no code is not printed
        sync.execute("UPDATE alignment SET rule_id = 'Geheimregel mit Wort' WHERE rule_id IS NOT NULL")
        refused = main([])
        told_then = capsysbinary.readouterr()

    assert (done, len(opened)) == (0, 2)
    assert after == before
    text = told.out.decode()
    assert text.count("wikidata ") == 4
    everything = (told.out + told.err + told_then.out + told_then.err).decode()
    for secret in ("Geheim", "http", ITEMS[1], "900000001", "redaktion", str(concept), str(run)):
        assert secret not in everything
    assert (refused, told_then.out) == (1, b"")
    assert b"report_not_closed" in told_then.err


@pytest.mark.pg
@pytest.mark.anyio
async def test_the_occupations_have_a_line_of_their_own_and_are_covered(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    await load(
        connection, "esco", of_esco(1, "Glimmerfalter"), of_esco(2, "Glimmerknicker"), skill(3, "Falten")
    )
    run, falter, knicker = (
        add_run(sync),
        await an_occupation(connection),
        await an_occupation(connection, KNICKER),
    )
    await an_occupation(connection, OccupationName("99997", "Funkler/in"), base=None)  # none confirmed yet
    skilled = add_competency(sync, None, add_concept(sync, None, "Folge"), pref_label="Falten")
    aligned(
        sync, falter, "esco", iri(1, "occupation"),
        **by_rule("n2.occupation"), run_id=run, review_status_iri=CONFIRMED,
    )  # fmt: skip
    # confirmed with another relation: what it is of says which rule it was
    aligned(sync, knicker, "esco", iri(2, "occupation"), **CHANGED, run_id=run)
    aligned(sync, skilled, "esco", iri(3), **CHANGED, run_id=run)

    report = await alignment_report(connection)

    assert judged(report) == {
        ("esco", "n2.occupation"): Precision(confirmed=2, changed=1),
        ("esco", "n2.skill"): Precision(confirmed=1, changed=1),
    }
    assert report.coverage["esco"] == Coverage(linked=3, open=0, without=0, not_looked_up=0)
