"""The editors' decisions on alignments (app/db/alignment_review.py; plan M3c D1): confirmed with the relation
they choose, rejected, taken back and set by hand, each on the revision it was seen at."""

import asyncio
import hashlib
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from app.db.alignment_review import (
    ExactMatchExists,
    NoAlignment,
    StaleAlignment,
    UnknownTarget,
    review_alignment,
    set_alignment,
)
from app.db.alignments import alignments_of
from app.db.concept_standing import ConceptDecided, NoConcept
from app.domain.alignment import target_iri
from app.vocab.form_values import FieldError
from tests.db.alignment_rows import add_alignment
from tests.db.authority_rows import entry, release
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import add_conversion, add_document
from tests.db.test_editing import one
from tests.db.test_nodes import CV, connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "url"]  # the fixtures

PROPOSED, CONFIRMED, REJECTED = CV + "rev_proposed", CV + "rev_confirmed", CV + "rev_rejected"
EXACT, CLOSE, BROAD = CV + "rel_exactMatch", CV + "rel_closeMatch", CV + "rel_broadMatch"
HUMAN, RULE, MANUAL, PATTERN = CV + "orig_human", CV + "orig_rule", CV + "meth_manual", CV + "meth_pattern"
FIRST, SECOND = "Q900000001", "Q900000002"
RECORD = "900000001"
SKILL = "http://data.europa.eu/esco/skill/00000000-0000-0000-0000-000000000001"
BY_RULE = {"origin_iri": RULE, "rule_id": "n2.title", "method_iri": PATTERN, "confidence": 0.7}
OF_ITEM = BY_RULE | {
    "system": "gnd", "target_iri": target_iri("gnd", RECORD), "rule_id": "n2.item",
}  # fmt: skip


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


@pytest.fixture
def concept(sync: psycopg.Connection) -> uuid.UUID:
    return add_concept(sync, None)


def item(sync: psycopg.Connection, concept: uuid.UUID, id: str = FIRST, **columns: Any) -> uuid.UUID:
    """The rule's proposal of the Wikidata item."""
    return add_alignment(sync, concept, **BY_RULE | {"target_iri": target_iri("wikidata", id)} | columns)


def looked_up(sync: psycopg.Connection, concept: uuid.UUID, system: str, outcome: str = "linked") -> None:
    sync.execute(
        "INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"
        " VALUES (%s, %s, %s, %s, %s)",
        (concept, system, "a" * 64, uuid.uuid4(), outcome),
    )


def lookups(sync: psycopg.Connection) -> set[tuple[Any, ...]]:
    return set(sync.execute("SELECT source_id, system FROM alignment_lookup").fetchall())


async def row(connection: psycopg.AsyncConnection, alignment: uuid.UUID, columns: str) -> tuple[Any, ...]:
    return await one(connection, f"SELECT {columns} FROM alignment WHERE id = %s", alignment)  # noqa: S608


async def reviewed(
    connection: psycopg.AsyncConnection, alignment: uuid.UUID, verdict: Any, revision: int = 1, **given: Any
) -> int:
    return await review_alignment(
        connection, alignment, verdict, revision=revision, **{"relation": None, "role": "redaktion"} | given
    )


async def test_a_confirmation_keeps_who_by_role_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept)

    assert await reviewed(connection, proposed, "confirmed", relation=CLOSE, role="admin") == 2

    # confirmed as it was proposed, it stays the rule's
    assert await row(
        connection, proposed,
        "review_status_iri, reviewed_by_role, relation_iri, origin_iri, rule_id, method_iri,"
        " confidence::float, revision, updated_at > created_at",
    ) == (CONFIRMED, "admin", CLOSE, RULE, "n2.title", PATTERN, 0.7, 2, True)  # fmt: skip


async def test_a_changed_relation_is_a_person_s(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept, candidate_rank=2)

    await reviewed(connection, proposed, "confirmed", relation=EXACT)

    told = "relation_iri, origin_iri, rule_id, method_iri, confidence, candidate_rank"
    assert await row(connection, proposed, told) == (EXACT, HUMAN, None, MANUAL, None, 2)
    # one confirmed is changed the same way
    assert await reviewed(connection, proposed, "confirmed", 2, relation=BROAD) == 3
    assert await row(connection, proposed, "relation_iri, origin_iri") == (BROAD, HUMAN)


async def test_a_competency_may_be_the_same_as_a_skill(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    skill = add_alignment(sync, add_competency(sync, None, concept), system="esco", target_iri=SKILL)

    await reviewed(connection, skill, "confirmed", relation=EXACT)

    assert await row(connection, skill, "review_status_iri, relation_iri") == (CONFIRMED, EXACT)


async def test_a_rejection_can_be_taken_back(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept)
    told = "review_status_iri, reviewed_by_role, origin_iri, relation_iri"

    assert await reviewed(connection, proposed, "rejected") == 2
    assert await row(connection, proposed, told) == (REJECTED, "redaktion", RULE, CLOSE)
    assert await reviewed(connection, proposed, "proposed", 2) == 3
    assert await row(connection, proposed, told) == (PROPOSED, None, RULE, CLOSE)


@pytest.mark.parametrize("verdict", ["confirmed", "rejected", "proposed"])
async def test_what_stands_so_already_stays_as_it_is(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID, verdict: str
) -> None:
    standing = item(sync, concept, review_status_iri=f"{CV}rev_{verdict}", reviewed_by_role="admin")
    looked_up(sync, concept, "gnd")

    assert await reviewed(connection, standing, verdict) == 1

    assert await row(connection, standing, "revision, reviewed_by_role") == (1, "admin")
    assert lookups(sync) == {(concept, "gnd")}


async def test_an_older_revision_changes_nothing(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept)
    await reviewed(connection, proposed, "rejected")

    with pytest.raises(StaleAlignment) as stale:
        await reviewed(connection, proposed, "confirmed", 1)

    assert (stale.value.alignment_id, stale.value.current) == (proposed, 2)
    assert await row(connection, proposed, "review_status_iri, revision") == (REJECTED, 2)
    with pytest.raises(NoAlignment):
        await reviewed(connection, uuid.uuid4(), "confirmed")


async def test_of_two_decisions_at_once_the_second_is_told(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await reviewed(other, proposed, "rejected")
            waiting = asyncio.create_task(reviewed(connection, proposed, "confirmed"))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(StaleAlignment):
            await waiting

    assert await row(connection, proposed, "review_status_iri") == (REJECTED,)


@pytest.mark.parametrize(
    "relation",
    [CV + "rel_requires", CV + "rel_qualifiesFor", CV + "rel_noCorrespondence", CONFIRMED, "", "a\0"],
    ids=["between requirements", "official", "none at all", "of another list", "empty", "not storable"],
)
async def test_a_relation_that_matches_nothing_is_refused(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID, relation: str
) -> None:
    proposed = item(sync, concept)
    await release(connection, "wikidata", entry(SECOND, "Erfundene Reihe"))

    with pytest.raises(FieldError) as refused:
        await reviewed(connection, proposed, "confirmed", relation=relation)
    assert refused.value.key == "relation"
    with pytest.raises(FieldError):
        await set_alignment(connection, concept, "wikidata", SECOND, relation, role="admin")

    assert await one(connection, "SELECT count(*), max(revision) FROM alignment") == (1, 1)


async def test_a_relation_goes_with_a_confirmation_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    with pytest.raises(FieldError):
        await reviewed(connection, item(sync, concept), "rejected", relation=EXACT)


async def test_an_entry_is_set_by_hand(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    other = add_concept(sync, None, "Folge", qualifier="Mathematik")
    await release(connection, "wikidata", entry(FIRST, "Erfundene Folge"), version="2026-12-20")

    made = await set_alignment(connection, other, "wikidata", FIRST, EXACT, role="redaktion")

    (found,) = (await alignments_of(connection, [other]))[other]
    assert (found.id, found.source_id, found.system) == (made, other, "wikidata")
    assert (found.target_iri, found.target_label, found.target_version) == (
        target_iri("wikidata", FIRST), "Erfundene Folge", "2026-12-20",
    )  # fmt: skip
    assert (found.relation, found.origin, found.rule_id, found.method) == (EXACT, HUMAN, None, MANUAL)
    assert (found.review_status, found.reviewed_by_role, found.confidence, found.revision) == (
        CONFIRMED, "redaktion", None, 1,
    )  # fmt: skip
    assert found.source_hash == hashlib.sha256(b"Folge\0Mathematik").hexdigest()


async def test_a_target_outside_the_release_is_refused(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    with pytest.raises(UnknownTarget):  # none is loaded
        await set_alignment(connection, concept, "wikidata", FIRST, CLOSE, role="admin")
    await release(connection, "wikidata", entry(FIRST, "Alt"))
    await release(connection, "wikidata", entry(SECOND, "Neu"))
    await release(connection, "gnd", entry(RECORD, "Satz", kind="subject"))
    for entry_id in (FIRST, RECORD, "", "Q9\0", "\ud800"):
        with pytest.raises(UnknownTarget):
            await set_alignment(connection, concept, "wikidata", entry_id, CLOSE, role="admin")

    assert await one(
        connection, "SELECT (SELECT count(*) FROM alignment), count(*) FROM entity WHERE kind = 'alignment'"
    ) == (0, 0)


async def test_a_competency_is_aligned_to_skills_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    competency = add_competency(sync, None, concept)
    occupation = "http://data.europa.eu/esco/occupation/00000000-0000-0000-0000-000000000001"
    await release(
        connection, "esco", entry(SKILL, "Folgen erfinden", kind="skill"),
        entry("9999", "Gruppe", kind="isco"), entry(occupation, "Erfinder", kind="occupation"),
    )  # fmt: skip

    for other in (occupation, "9999"):
        with pytest.raises(UnknownTarget):
            await set_alignment(connection, competency, "esco", other, CLOSE, role="admin")
    made = await set_alignment(connection, competency, "esco", SKILL, EXACT, role="admin")

    assert await row(connection, made, "target_iri, relation_iri") == (SKILL, EXACT)


async def test_a_concept_not_confirmed_or_of_another_class_is_aligned_to_nothing(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    await release(connection, "wikidata", entry(FIRST, "Folge"))
    proposal = add_concept(sync, add_document(sync, add_conversion(sync)), "Strom")
    merged = add_concept(sync, None, "Elektrischer Strom")
    merge(sync, merged, concept, uuid.uuid4())

    async def refused(source: uuid.UUID, error: type[Exception]) -> Any:
        with pytest.raises(error) as told:
            await set_alignment(connection, source, "wikidata", FIRST, CLOSE, role="admin")
        return told.value

    assert (await refused(proposal, ConceptDecided)).state == "proposed"
    assert (await refused(merged, ConceptDecided)).state == "merged"
    await refused(uuid.uuid4(), NoConcept)
    assert (await refused(add_competency(sync, None, concept), FieldError)).key == "system"


@pytest.mark.parametrize("status", [PROPOSED, REJECTED], ids=["proposed", "rejected"])
async def test_a_target_there_already_is_confirmed_and_not_doubled(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID, status: str
) -> None:
    there = item(sync, concept, review_status_iri=status)
    await release(connection, "wikidata", entry(FIRST, "Neu benannte Folge"), version="2026-12-20")

    assert await set_alignment(connection, concept, "wikidata", FIRST, CLOSE, role="admin") == there

    told = "review_status_iri, reviewed_by_role, target_label, target_version, origin_iri, revision"
    now = (CONFIRMED, "admin", "Neu benannte Folge", "2026-12-20", RULE, 2)
    assert await row(connection, there, told) == now
    # once more it is nothing new, and another relation is a person's
    assert await set_alignment(connection, concept, "wikidata", FIRST, CLOSE, role="redaktion") == there
    assert await row(connection, there, told) == now
    await set_alignment(connection, concept, "wikidata", FIRST, BROAD, role="redaktion")
    assert await row(connection, there, "relation_iri, origin_iri, revision") == (BROAD, HUMAN, 3)
    assert await one(connection, "SELECT count(*) FROM alignment") == (1,)


async def test_two_editors_set_one_target_once(
    url: str, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    await release(connection, "wikidata", entry(FIRST, "Folge"))
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            made = await set_alignment(other, concept, "wikidata", FIRST, CLOSE, role="admin")
            waiting = asyncio.create_task(
                set_alignment(connection, concept, "wikidata", FIRST, CLOSE, role="redaktion")
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == made


async def test_two_exact_matches_of_one_system_are_refused(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    first, second = item(sync, concept), item(sync, concept, SECOND, relation_iri=EXACT)
    record = add_alignment(sync, concept, system="gnd", target_iri=target_iri("gnd", RECORD))
    await release(connection, "wikidata", entry("Q900000003", "Dritte"))
    await reviewed(connection, first, "confirmed", relation=EXACT)

    for given in ({"relation": EXACT}, {"relation": None}):  # chosen now, or as it was proposed
        with pytest.raises(ExactMatchExists) as exists:
            await reviewed(connection, second, "confirmed", **given)
        assert exists.value.alignment_id == first
    with pytest.raises(ExactMatchExists):
        await set_alignment(connection, concept, "wikidata", "Q900000003", EXACT, role="admin")

    await reviewed(connection, record, "confirmed", relation=EXACT)  # another system has its own
    await set_alignment(connection, concept, "wikidata", "Q900000003", CLOSE, role="admin")
    await reviewed(connection, first, "proposed", 2)
    assert await reviewed(connection, second, "confirmed") == 2


async def test_the_exact_match_of_a_merged_concept_is_the_concept_s(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    sibling, target = add_concept(sync, None, "Strom"), add_concept(sync, None, "Elektrischer Strom")
    exact = item(sync, sibling, relation_iri=EXACT, review_status_iri=CONFIRMED)
    same, other = item(sync, concept), item(sync, concept, SECOND)
    for each in (concept, sibling):
        merge(sync, each, target, uuid.uuid4())

    with pytest.raises(ExactMatchExists) as exists:
        await reviewed(connection, other, "confirmed", relation=EXACT)
    assert exists.value.alignment_id == exact
    # the same entry said of two that are one is no second match
    await reviewed(connection, same, "confirmed", relation=EXACT)

    merge(sync, concept, None)
    await reviewed(connection, same, "rejected", 2)
    await reviewed(connection, other, "confirmed", relation=EXACT)


async def test_two_exact_matches_a_merge_brought_together_are_decided_one_by_one(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    exact = {"relation_iri": EXACT, "review_status_iri": CONFIRMED}
    first, second = item(sync, concept, **exact), item(sync, target, SECOND, **exact)
    merge(sync, concept, target, uuid.uuid4())

    assert await reviewed(connection, first, "confirmed") == 1  # as it stands
    assert await reviewed(connection, second, "confirmed", relation=CLOSE) == 2


async def test_a_verdict_on_a_merged_concept_stays_with_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    proposed = item(sync, concept)
    merge(sync, concept, target, uuid.uuid4())

    await reviewed(connection, proposed, "rejected")
    (read,) = (await alignments_of(connection, [target]))[target]
    assert (read.id, read.source_id, read.review_status) == (proposed, concept, REJECTED)

    merge(sync, concept, None)
    found = await alignments_of(connection, [concept, target])
    assert [each.review_status for each in found[concept]] == [REJECTED]
    assert found[target] == []


async def test_another_item_makes_the_gnd_due(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    bystander = add_concept(sync, None, "Spannung")
    for source in (concept, bystander):
        looked_up(sync, source, "wikidata")
        looked_up(sync, source, "gnd")
    old = add_alignment(sync, concept, **OF_ITEM)
    elsewhere = add_alignment(sync, bystander, **OF_ITEM)
    await release(connection, "wikidata", entry(SECOND, "Andere Folge"))

    await set_alignment(connection, concept, "wikidata", SECOND, CLOSE, role="admin")

    assert lookups(sync) == {(concept, "wikidata"), (bystander, "wikidata"), (bystander, "gnd")}
    left = {row for (row,) in sync.execute("SELECT id FROM alignment WHERE system = 'gnd'")}
    assert old not in left
    assert left == {elsewhere}


async def test_a_rejected_item_takes_its_gnd_proposal_along(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept)
    looked_up(sync, concept, "gnd")

    def record(number: int, **columns: Any) -> uuid.UUID:
        return add_alignment(
            sync, concept, **OF_ITEM | {"target_iri": target_iri("gnd", f"90000000{number}")} | columns
        )

    record(1)
    kept = {
        record(2, review_status_iri=CONFIRMED), record(3, review_status_iri=REJECTED),
        record(4, revision=3),  # taken back: a person has seen it
        record(5, rule_id="n2.name"),
    }  # fmt: skip

    await reviewed(connection, proposed, "rejected")

    assert {row for (row,) in sync.execute("SELECT id FROM alignment WHERE system = 'gnd'")} == kept
    assert lookups(sync) == set()


async def test_the_gnd_of_all_that_is_one_concept_becomes_due(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    proposed = item(sync, concept)
    merge(sync, concept, target, uuid.uuid4())
    for source in (concept, target):
        looked_up(sync, source, "gnd")
    add_alignment(sync, target, **OF_ITEM)  # found by the item read at the target

    await reviewed(connection, proposed, "rejected")

    assert lookups(sync) == set()
    assert await one(connection, "SELECT count(*) FROM alignment WHERE system = 'gnd'") == (0,)


async def test_a_decision_on_a_record_makes_nothing_due(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    looked_up(sync, concept, "gnd")
    first = add_alignment(sync, concept, **OF_ITEM)
    second = add_alignment(sync, concept, **OF_ITEM | {"target_iri": target_iri("gnd", "900000002")})

    await reviewed(connection, first, "rejected")

    assert lookups(sync) == {(concept, "gnd")}
    assert await row(connection, second, "revision") == (1,)


async def test_a_swap_beside_leaves_the_texts_of_one_release(
    url: str, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    await release(connection, "wikidata", entry(FIRST, "Alt"), version="1")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as loader,
        loader.transaction(),
    ):
        await release(loader, "wikidata", entry(FIRST, "Neu"), version="2")
        made = await set_alignment(connection, concept, "wikidata", FIRST, CLOSE, role="admin")

    assert await row(connection, made, "target_label, target_version") == ("Alt", "1")
