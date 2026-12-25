"""What the editors have to decide on among the alignments (app/db/alignment_proposals.py; plan M3c D1): the
proposals by their confidence, confirmed targets that are gone, the cases left open; in pages that hold while
others decide."""

import uuid
from decimal import Decimal

import psycopg
import pytest

from app.db.alignment_proposals import ReviewCounts, ReviewItem, alignments_to_review, review_counts
from app.db.alignments import alignments_of
from app.domain.alignment import System, target_iri
from app.domain.interpretation import confidence_level
from tests.db.alignment_rows import add_alignment
from tests.db.authority_rows import entry, release
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.test_alignment_review import (
    CLOSE,
    CONFIRMED,
    FIRST,
    HUMAN,
    PROPOSED,
    REJECTED,
    RULE,
    SECOND,
    SKILL,
    concept,
    item,
    looked_up,
    reviewed,
    sync,
)
from tests.db.test_nodes import connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["concept", "connection", "sync", "url"]  # the fixtures

ANY_ID = uuid.UUID(int=1)


async def waiting(
    connection: psycopg.AsyncConnection, system: System | None = None, after: str | None = None,
    limit: int = 100,
) -> list[ReviewItem]:  # fmt: skip
    return await alignments_to_review(connection, system=system, after=after, limit=limit)


async def test_an_item_tells_what_it_takes_to_judge_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    described = {"qualifier": "Mathematik", "definition": "Erfundene Reihung.", "revision": 4}
    concept = add_concept(sync, None, "Folge", **described)
    proposed = item(sync, concept, revision=3)
    await release(connection, "wikidata", entry(FIRST, "Neu benannt", description="Erfundenes Ding."))

    (found,) = await waiting(connection)

    told = found.concept
    assert (told.id, told.revision, told.label, told.qualifier, told.definition, told.concept_class) == (
        concept, 4, "Folge", "Mathematik", "Erfundene Reihung.", "content",
    )  # fmt: skip
    assert found.target is not None
    # as the alignment names it, described as it is now
    assert (found.target.iri, found.target.label, found.target.version, found.target.description) == (
        target_iri("wikidata", FIRST), "Erfundene Folge", "2026-12-01", "Erfundenes Ding.",
    )  # fmt: skip
    assert (found.system, found.alignment_id, found.source_id) == ("wikidata", proposed, concept)
    assert (found.relation, found.confidence, found.origin, found.rule_id) == (
        CLOSE, Decimal("0.7"), RULE, "n2.title",
    )  # fmt: skip
    assert (found.review_status, found.revision, found.target_gone) == (PROPOSED, 3, False)
    assert "Folge" not in found.key


async def test_the_middle_ones_come_first(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    given = (None, "0.4", "0.5", "0.69", "0.9", "1", "0.7", "0.89")
    for number, confidence in enumerate(given):
        columns = {"origin_iri": HUMAN, "rule_id": None} if confidence is None else {}
        item(sync, concept, f"Q90000001{number}", confidence=confidence, **columns)
    looked_up(sync, add_concept(sync, None, "Strom"), "wikidata", "open")

    found = await waiting(connection)

    assert [confidence_level(each.confidence) for each in found] == [
        "middle", "middle", "high", "high", "low", "low", "low", None, None,
    ]  # fmt: skip
    assert found[-1].target is None


async def test_what_was_decided_is_not_there(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    rejected = item(sync, concept)
    item(sync, concept, SECOND, review_status_iri=CONFIRMED)
    await reviewed(connection, rejected, "rejected")
    assert await waiting(connection) == []

    await reviewed(connection, rejected, "proposed", 2)
    assert [each.alignment_id for each in await waiting(connection)] == [rejected]


async def test_an_open_case_has_no_target_and_goes_with_an_alignment(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    looked_up(sync, concept, "wikidata", "open")
    looked_up(sync, concept, "gnd", "open")
    merged = add_concept(sync, None, "Strom")
    looked_up(sync, merged, "wikidata", "open")
    merge(sync, merged, concept, uuid.uuid4())
    looked_up(sync, add_concept(sync, None, "Spannung"), "wikidata", "none")

    found = await waiting(connection)

    assert [(each.system, each.source_id, each.concept.id) for each in found] == [
        ("gnd", concept, concept), ("wikidata", concept, concept),
    ]  # fmt: skip
    for each in found:
        assert (each.alignment_id, each.target, each.relation, each.confidence, each.origin) == (None,) * 5
        assert (each.rule_id, each.review_status, each.revision) == (None, None, None)
        assert not each.target_gone

    # what is there of the system stands for the case, a rejected one does not
    proposed = item(sync, merged)
    assert [each.alignment_id for each in await waiting(connection, "wikidata")] == [proposed]
    await reviewed(connection, proposed, "rejected")
    assert [each.target for each in await waiting(connection, "wikidata")] == [None]
    await reviewed(connection, proposed, "confirmed", 2)
    assert await waiting(connection, "wikidata") == []


async def test_a_concept_whose_only_proposal_was_rejected_is_an_open_case(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept)
    looked_up(sync, concept, "wikidata", "linked")
    assert [each.alignment_id for each in await waiting(connection)] == [proposed]

    await reviewed(connection, proposed, "rejected")

    assert [(each.concept.id, each.target) for each in await waiting(connection)] == [(concept, None)]


async def test_a_target_gone_from_the_release_is_told(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    confirmed = item(sync, concept, review_status_iri=CONFIRMED)
    item(sync, concept, "Q900000003", review_status_iri=REJECTED)
    proposed = item(sync, concept, SECOND)

    async def told() -> list[tuple[uuid.UUID | None, str | None, bool]]:
        found = await waiting(connection)
        return [(each.alignment_id, each.review_status, each.target_gone) for each in found]

    # nothing is loaded: nobody knows
    assert await told() == [(proposed, PROPOSED, False)]
    await release(connection, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"))
    assert await told() == [(proposed, PROPOSED, False)]

    await release(connection, "wikidata", entry("Q900000009", "Andere"), version="2027-06-01")

    assert await told() == [(proposed, PROPOSED, True), (confirmed, CONFIRMED, True)]
    # it stays confirmed, of the release it was confirmed in
    target = (await waiting(connection))[1].target
    assert target is not None
    assert (target.version, target.description) == ("2026-12-01", None)
    read = (await alignments_of(connection, [concept]))[concept]
    assert (confirmed, CONFIRMED) in {(each.id, each.review_status) for each in read}


async def test_a_system_is_asked_for_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    content = item(sync, concept)
    skill = add_alignment(sync, add_competency(sync, None, concept), system="esco", target_iri=SKILL)
    looked_up(sync, concept, "gnd", "open")
    await release(connection, "esco", entry(SKILL, "Folgen erfinden", kind="skill", description="Erfunden."))

    assert [each.alignment_id for each in await waiting(connection, "wikidata")] == [content]
    (found,) = await waiting(connection, "esco")
    assert found.alignment_id == skill
    assert found.target is not None
    assert (found.target.description, found.target_gone) == ("Erfunden.", False)
    assert [each.system for each in await waiting(connection, "gnd")] == ["gnd"]


async def test_a_target_of_merged_concepts_is_there_once_as_it_is_read(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    middle, target = add_concept(sync, None, "Strom"), add_concept(sync, None, "Elektrischer Strom")
    item(sync, concept)
    own = item(sync, target)
    decided = item(sync, middle, SECOND, review_status_iri=REJECTED)
    item(sync, target, SECOND)
    alone = item(sync, concept, "Q900000003")
    merge(sync, concept, middle, uuid.uuid4())
    merge(sync, middle, target, uuid.uuid4())

    found = await waiting(connection)

    assert {(each.alignment_id, each.source_id, each.concept.id) for each in found} == {
        (own, target, target), (alone, concept, target),
    }  # fmt: skip
    read = (await alignments_of(connection, [target]))[target]
    assert {each.id for each in read} == {own, decided, alone}


async def test_pages_hold_while_others_decide(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    for number in range(9):
        record = {"system": "gnd", "target_iri": target_iri("gnd", f"90000000{number}"), "rule_id": "n2.name"}
        item(
            sync, add_concept(sync, None, f"Folge {number}"), **record,
            confidence=("0.7", "0.5", "0.95")[number % 3],
        )  # fmt: skip
        looked_up(sync, add_concept(sync, None, f"Strom {number}"), "gnd", "open")
    everything = await waiting(connection)
    assert len(everything) == 18

    seen: list[ReviewItem] = []
    gone: list[ReviewItem] = []
    while page := await waiting(connection, after=seen[-1].key if seen else None, limit=3):
        seen += page
        # others decide on the last one seen, and on the second of those still to come
        ahead = [each for each in everything if each not in seen and each not in gone and each.target]
        gone += ahead[1:2]
        for each in [page[-1], *ahead[1:2]]:
            if each.alignment_id is not None and each.revision is not None:
                await reviewed(connection, each.alignment_id, "rejected", each.revision)

    assert len(gone) == 2
    assert seen == [each for each in everything if each not in gone]


async def test_a_page_may_end_between_two_cases_of_one_concept(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    looked_up(sync, concept, "gnd", "open")
    looked_up(sync, concept, "wikidata", "open")

    (first,) = await waiting(connection, limit=1)

    assert [each.system for each in await waiting(connection, after=first.key)] == ["wikidata"]


@pytest.mark.parametrize(
    "key",
    ["", "x", "0.nein.gnd", f"9.{ANY_ID}.gnd", f"12.{ANY_ID}.gnd", f"0.{ANY_ID}.kldb", f"0.{ANY_ID}"],
    ids=["empty", "no parts", "no id", "no place", "two places", "no system", "without a system"],
)
async def test_what_is_no_key_is_refused(connection: psycopg.AsyncConnection, key: str) -> None:
    with pytest.raises(ValueError):
        await waiting(connection, after=key)


async def test_the_counts_are_the_list_s(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    nothing = ReviewCounts(0, 0, 0)
    assert await review_counts(connection) == dict.fromkeys(("wikidata", "gnd", "esco"), nothing)
    merged = add_concept(sync, None, "Strom")
    merge(sync, merged, concept, uuid.uuid4())
    for number, confidence in enumerate(("0.4", "0.7", "0.9")):
        item(sync, concept, f"Q90000001{number}", confidence=confidence)
    item(sync, merged, "Q900000010")  # the same target once more, listed once
    item(sync, concept, FIRST, review_status_iri=CONFIRMED)
    item(sync, concept, SECOND, review_status_iri=REJECTED)
    await release(connection, "wikidata", entry(SECOND, "Folge"))
    looked_up(sync, concept, "wikidata", "open")  # aligned: no case
    looked_up(sync, concept, "gnd", "open")
    looked_up(sync, merged, "gnd", "open")
    looked_up(sync, add_concept(sync, None, "Kette"), "gnd", "none")

    counts = await review_counts(connection)

    assert counts == {"wikidata": ReviewCounts(3, 1, 0), "gnd": ReviewCounts(0, 0, 1), "esco": nothing}
    listed = await waiting(connection)
    assert len(listed) == sum(each.unreviewed + each.target_gone + each.open for each in counts.values())
