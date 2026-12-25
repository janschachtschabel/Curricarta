"""The editors' decisions on alignments (app/db/alignment_review.py; plan M3c D1): confirmed with the relation
they choose, rejected, taken back and set by hand, each on the revision it was seen at."""

import asyncio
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
from app.db.concept_standing import ConceptDecided, NoConcept, StaleConcept
from app.db.concepts import canonical, lock_concepts
from app.domain.alignment import System, source_hash, target_iri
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
    """Decided on by an editor who sees the concept as it is now."""
    if verdict == "confirmed" and "concept" not in given:
        given["concept"] = await seen(connection, alignment)
    return await review_alignment(
        connection, alignment, verdict, revision=revision,
        **{"relation": None, "concept": None, "role": "redaktion"} | given,
    )  # fmt: skip


async def seen(connection: psycopg.AsyncConnection, alignment: uuid.UUID) -> tuple[uuid.UUID, int] | None:
    """The concept the alignment is shown at, and its revision."""
    cursor = await connection.execute("SELECT source_id FROM alignment WHERE id = %s", (alignment,))
    if (found := await cursor.fetchone()) is None:
        return uuid.uuid4(), 1
    end = (await canonical(connection, found))[found[0]]
    (revision,) = await one(connection, "SELECT revision FROM concept WHERE id = %s", end)
    return end, revision


async def hand_set(
    connection: psycopg.AsyncConnection, concept: uuid.UUID, system: System, entry_id: str, relation: str, *,
    role: str,
) -> uuid.UUID:  # fmt: skip
    """Set by an editor who sees the concept as it is; the alignment's id."""
    cursor = await connection.execute("SELECT revision FROM concept WHERE id = %s", (concept,))
    (revision,) = await cursor.fetchone() or (1,)
    done = await set_alignment(
        connection, concept, system, entry_id, relation, concept_revision=revision, role=role
    )
    return done.id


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
        await hand_set(connection, concept, "wikidata", SECOND, relation, role="admin")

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

    made = await hand_set(connection, other, "wikidata", FIRST, EXACT, role="redaktion")

    (found,) = (await alignments_of(connection, [other]))[other]
    assert (found.id, found.source_id, found.system) == (made, other, "wikidata")
    assert (found.target_iri, found.target_label, found.target_version) == (
        target_iri("wikidata", FIRST), "Erfundene Folge", "2026-12-20",
    )  # fmt: skip
    assert (found.relation, found.origin, found.rule_id, found.method) == (EXACT, HUMAN, None, MANUAL)
    assert (found.review_status, found.reviewed_by_role, found.confidence, found.revision) == (
        CONFIRMED, "redaktion", None, 1,
    )  # fmt: skip
    assert found.source_hash == source_hash("Folge", "Mathematik")


async def test_a_target_outside_the_release_is_refused(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    with pytest.raises(UnknownTarget):  # none is loaded
        await hand_set(connection, concept, "wikidata", FIRST, CLOSE, role="admin")
    await release(connection, "wikidata", entry(FIRST, "Alt"))
    await release(connection, "wikidata", entry(SECOND, "Neu"))
    await release(connection, "gnd", entry(RECORD, "Satz", kind="subject"))
    for entry_id in (FIRST, RECORD, "", "Q9\0", "\ud800"):
        with pytest.raises(UnknownTarget):
            await hand_set(connection, concept, "wikidata", entry_id, CLOSE, role="admin")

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
            await hand_set(connection, competency, "esco", other, CLOSE, role="admin")
    made = await hand_set(connection, competency, "esco", SKILL, EXACT, role="admin")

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
            await hand_set(connection, source, "wikidata", FIRST, CLOSE, role="admin")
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

    assert await hand_set(connection, concept, "wikidata", FIRST, CLOSE, role="admin") == there

    told = "review_status_iri, reviewed_by_role, target_label, target_version, origin_iri, revision"
    now = (CONFIRMED, "admin", "Neu benannte Folge", "2026-12-20", RULE, 2)
    assert await row(connection, there, told) == now
    # once more it is nothing new, and another relation is a person's
    assert await hand_set(connection, concept, "wikidata", FIRST, CLOSE, role="redaktion") == there
    assert await row(connection, there, told) == now
    await hand_set(connection, concept, "wikidata", FIRST, BROAD, role="redaktion")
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
            made = await hand_set(other, concept, "wikidata", FIRST, CLOSE, role="admin")
            waiting = asyncio.create_task(
                hand_set(connection, concept, "wikidata", FIRST, CLOSE, role="redaktion")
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
        await hand_set(connection, concept, "wikidata", "Q900000003", EXACT, role="admin")

    await reviewed(connection, record, "confirmed", relation=EXACT)  # another system has its own
    await hand_set(connection, concept, "wikidata", "Q900000003", CLOSE, role="admin")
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

    await hand_set(connection, concept, "wikidata", SECOND, CLOSE, role="admin")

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
    record(6, rule_id="n2.name")  # found by the name as there was no item
    kept = {
        record(2, review_status_iri=CONFIRMED), record(3, review_status_iri=REJECTED),
        record(4, revision=3),  # taken back: a person has seen it
        record(5, origin_iri=CV + "orig_model", rule_id=None),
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


async def test_a_swap_that_commits_beside_leaves_the_texts_of_one_release(
    url: str, connection: psycopg.AsyncConnection, concept: uuid.UUID
) -> None:
    await release(connection, "wikidata", entry(FIRST, "Alt"), version="1")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as loader,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with loader.transaction():
            await loader.execute("LOCK TABLE authority_entry IN ACCESS EXCLUSIVE MODE")
            await release(loader, "wikidata", entry(FIRST, "Neu"), version="2")
            reading = asyncio.create_task(
                hand_set(connection, concept, "wikidata", FIRST, CLOSE, role="admin")
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid, "relation")
        made = await reading

    assert await row(connection, made, "target_label, target_version") == ("Neu", "2")


async def test_a_match_that_is_shown_as_rejected_blocks_no_other(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    exact = {"relation_iri": EXACT, "review_status_iri": CONFIRMED}
    hidden = item(sync, concept, **exact)
    item(sync, target, review_status_iri=REJECTED)
    other, beside = item(sync, target, SECOND), item(sync, concept, "Q900000003")
    merge(sync, concept, target, uuid.uuid4())

    assert await reviewed(connection, other, "confirmed", relation=EXACT) == 2
    await reviewed(connection, other, "rejected", 2)

    # but the hidden one's own concept has one row of the kind at most: there it can be set at the target
    with pytest.raises(ExactMatchExists) as exists:
        await reviewed(connection, beside, "confirmed", relation=EXACT)
    assert exists.value.alignment_id == hidden
    await release(connection, "wikidata", entry("Q900000003", "Dritte"))
    assert await hand_set(connection, target, "wikidata", "Q900000003", EXACT, role="admin") != beside


async def test_a_concept_renamed_since_it_was_shown_is_aligned_to_nothing(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    proposed = item(sync, concept)
    await release(connection, "wikidata", entry(SECOND, "Reihe"))
    shown = await seen(connection, proposed)
    sync.execute("UPDATE concept SET pref_label = 'Masse', revision = 2 WHERE id = %s", (concept,))

    with pytest.raises(StaleConcept) as stale:
        await reviewed(connection, proposed, "confirmed", concept=shown)
    assert (stale.value.concept_id, stale.value.current) == (concept, 2)
    with pytest.raises(StaleConcept):
        await set_alignment(connection, concept, "wikidata", SECOND, CLOSE, concept_revision=1, role="admin")
    with pytest.raises(FieldError):  # whoever confirms says what they saw
        await reviewed(connection, proposed, "confirmed", concept=None)

    assert await row(connection, proposed, "revision") == (1,)
    assert await reviewed(connection, proposed, "rejected") == 2  # wrong whatever it is called


async def test_a_confirmation_waits_for_a_merge_and_is_told(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    exact = item(sync, target, SECOND, relation_iri=EXACT, review_status_iri=CONFIRMED)
    proposed = item(sync, concept)
    before = await seen(connection, proposed)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await lock_concepts(other)
            await other.execute(
                "UPDATE concept SET merged_into_id = %s, merge_id = %s WHERE id = %s",
                (target, uuid.uuid4(), concept),
            )
            waiting = asyncio.create_task(
                reviewed(connection, proposed, "confirmed", relation=EXACT, concept=before)
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        # it is shown at another concept now, though that has the same revision
        with pytest.raises(StaleConcept) as stale:
            await waiting
    assert stale.value.concept_id == target
    with pytest.raises(ExactMatchExists) as exists:
        await reviewed(connection, proposed, "confirmed", relation=EXACT)
    assert exists.value.alignment_id == exact


async def test_a_new_row_is_told_from_one_that_was_there(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    there = item(sync, concept, review_status_iri=REJECTED)
    await release(connection, "wikidata", entry(FIRST, "Folge"), entry(SECOND, "Reihe"))

    async def told(entry_id: str) -> tuple[uuid.UUID, bool, int]:
        return await set_alignment(
            connection, concept, "wikidata", entry_id, CLOSE, concept_revision=1, role="admin"
        )

    assert await told(FIRST) == (there, False, 2)
    made, new, revision = await told(SECOND)
    assert (new, revision) == (True, 1)
    assert await told(SECOND) == (made, False, 1)


async def test_a_target_set_again_is_of_the_newer_release(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    there = item(sync, concept, review_status_iri=CONFIRMED)
    await release(connection, "wikidata", entry(FIRST, "Neu benannt"), version="2027-06-01")

    await hand_set(connection, concept, "wikidata", FIRST, CLOSE, role="admin")

    told = "target_label, target_version, origin_iri, revision"
    assert await row(connection, there, told) == ("Neu benannt", "2027-06-01", RULE, 2)


NOW, BEFORE = source_hash("Stromstärke", ""), "a" * 64
DECISIONS: dict[str, tuple[dict[str, Any], str, str | None, bool]] = {
    # how the item stands, what is decided, with which relation, whether the GND's record may be another
    "confirmed as it was": ({}, "confirmed", None, False),
    "confirmed as the same": ({}, "confirmed", EXACT, False),
    "a confirmation taken back": ({"review_status_iri": CONFIRMED}, "proposed", None, False),
    "rejected": ({}, "rejected", None, True),
    "a rejection taken back": ({"review_status_iri": REJECTED}, "proposed", None, True),
    "confirmed as broader": ({}, "confirmed", BROAD, True),
    "no more broader": ({"review_status_iri": CONFIRMED, "relation_iri": BROAD}, "confirmed", CLOSE, True),
    "of an older label confirmed": ({"source_hash": BEFORE}, "confirmed", None, True),
}


async def test_a_proposed_item_counts_no_more_beside_a_confirmed_one(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    chosen, beside = (item(sync, concept, each, source_hash=NOW) for each in (FIRST, SECOND))
    looked_up(sync, concept, "gnd")
    await reviewed(connection, chosen, "confirmed")
    assert lookups(sync) == set()  # of two items it is one now

    looked_up(sync, concept, "gnd")
    await reviewed(connection, beside, "confirmed", relation=BROAD)
    assert lookups(sync) == {(concept, "gnd")}  # it did not count before either


LETS_GO: dict[str, tuple[dict[str, Any], str, str | None, bool]] = {
    # how a confirmed entry stands, what is decided, with which relation, whether the rule may propose again
    "rejected": ({}, "rejected", None, True),
    "the exact one rejected": ({"relation_iri": EXACT}, "rejected", None, True),
    "taken back": ({}, "proposed", None, True),
    "made broader": ({}, "confirmed", BROAD, True),
    "made exact": ({}, "confirmed", EXACT, False),
    "a broader one rejected": ({"relation_iri": BROAD}, "rejected", None, False),
    "a proposal rejected": ({"review_status_iri": PROPOSED}, "rejected", None, False),
    "a proposal confirmed": ({"review_status_iri": PROPOSED}, "confirmed", None, False),
    "a proposal confirmed as broader": ({"review_status_iri": PROPOSED}, "confirmed", BROAD, False),
}


@pytest.mark.parametrize("case", LETS_GO)
@pytest.mark.parametrize("system", ["wikidata", "gnd", "esco"])
async def test_a_system_is_looked_up_again_once_its_entry_is_let_go(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID, system: System,
    case: str,
) -> None:  # fmt: skip
    standing, verdict, relation, due = LETS_GO[case]
    source = add_competency(sync, None, concept) if system == "esco" else concept
    confirmed = item(sync, source, system=system, **{"review_status_iri": CONFIRMED} | standing)
    looked_up(sync, source, system)

    await reviewed(connection, confirmed, verdict, relation=relation)

    assert lookups(sync) == (set() if due else {(source, system)})


BESIDE: dict[str, tuple[dict[str, Any], bool]] = {
    # what stands beside the entry confirmed, whether the next look-up has it to take away
    "the rule's": ({}, True),
    "the model's": ({"origin_iri": CV + "orig_model", "rule_id": None}, True),
    "taken back": ({"revision": 3}, False),
    "rejected": ({"review_status_iri": REJECTED}, False),
    "confirmed as broader": ({"review_status_iri": CONFIRMED, "relation_iri": BROAD}, False),
}


@pytest.mark.parametrize("merged", [False, True])
@pytest.mark.parametrize("case", BESIDE)
@pytest.mark.parametrize("system", ["wikidata", "gnd"])
async def test_a_confirmation_has_looked_up_again_only_what_it_made_pointless(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID, system: System,
    case: str, merged: bool,
) -> None:  # fmt: skip
    standing, due = BESIDE[case]
    chosen, source = item(sync, concept, system=system), concept
    if merged:  # what stands beside is of a concept merged into the one shown
        source = add_concept(sync, None, "Strom")
        merge(sync, source, concept, uuid.uuid4())
    item(sync, source, SECOND, system=system, **standing)
    looked_up(sync, concept, system)

    await reviewed(connection, chosen, "confirmed")

    assert lookups(sync) == (set() if due else {(concept, system)})


async def test_an_entry_let_go_at_a_merged_concept_is_looked_up_at_its_target(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID
) -> None:
    target = add_concept(sync, None, "Strom")
    confirmed = item(sync, concept, review_status_iri=CONFIRMED)
    merge(sync, concept, target, uuid.uuid4())
    for source in (concept, target):  # its own too, for when the merge is taken back
        looked_up(sync, source, "wikidata")

    await reviewed(connection, confirmed, "rejected")

    assert lookups(sync) == set()


@pytest.mark.parametrize("case", DECISIONS)
async def test_the_gnd_is_due_where_its_record_may_be_another(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, concept: uuid.UUID, case: str
) -> None:
    standing, verdict, relation, due = DECISIONS[case]
    decided = item(sync, concept, **{"source_hash": NOW} | standing)
    add_alignment(sync, concept, **OF_ITEM)
    looked_up(sync, concept, "gnd")

    await reviewed(connection, decided, verdict, relation=relation)

    left = await one(connection, "SELECT count(*) FROM alignment WHERE system = 'gnd'")
    assert (lookups(sync), left) == ((set(), (0,)) if due else ({(concept, "gnd")}, (1,)))
