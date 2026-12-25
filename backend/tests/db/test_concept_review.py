"""The editors' decisions on proposed concepts (app/db/concept_review.py; plan M3b F1): a group of documents'
proposals confirmed as one concept with one IRI, once however many confirm it, and proposals turned down."""

import asyncio
import uuid
from typing import Any

import psycopg
import pytest

from app.db.concept_editing import edit_concept
from app.db.concept_merging import merge, undo_merge
from app.db.concept_proposals import Passage, proposal_groups
from app.db.concept_review import (
    ContentNotConfirmed,
    NoIriBase,
    NotOneGroup,
    confirm,
    reject,
    reopen,
)
from app.db.concept_standing import ConceptDecided, ConceptExists, NoConcept, StaleConcept
from app.db.concepts import NewConcept, by_label, canonical, propose
from app.db.decompositions import NewDecomposition
from app.db.embeddings import due_texts, store_vectors
from app.db.interpretations import interpretation_of
from app.db.source_queries import SERVICE
from app.vocab.form_values import FieldError
from tests.db.concept_rows import OP, add_competency, add_concept
from tests.db.interpretation_rows import add_link
from tests.db.l1 import add_conversion, add_document
from tests.db.test_decompositions import CONFIRMED, MEASURE, PROPOSED, REJECTED, WORDING, decomposed, sync
from tests.db.test_editing import document, one
from tests.db.test_freeze import ready
from tests.db.test_nodes import CV, connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with test_decompositions

BASE = "https://example.org/"


@pytest.fixture
def homes(sync: psycopg.Connection) -> list[uuid.UUID]:
    """Three documents of other people's."""
    return [add_document(sync, add_conversion(sync, bytes([place]) * 32)) for place in (11, 12, 13)]


async def confirmed(
    connection: psycopg.AsyncConnection, *proposals: uuid.UUID, label: str = "Stromstärke", **values: Any
) -> uuid.UUID:
    """The proposals, not changed before, confirmed as one."""
    given: dict[str, Any] = {"qualifier": "", "granularity_iri": None, "base": BASE} | values
    return await confirm(connection, dict.fromkeys(proposals, 1), label=label, **given)


async def row(connection: psycopg.AsyncConnection, concept: uuid.UUID, columns: str) -> tuple[Any, ...]:
    return await one(connection, f"SELECT {columns} FROM concept WHERE id = %s", concept)  # noqa: S608


async def test_a_group_of_three_documents_becomes_one_concept_with_one_iri(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    first, second, third = (add_concept(sync, home) for home in homes)

    made = await confirmed(connection, second, first, third, granularity_iri=CV + "gran_concept")

    assert made == second
    assert await row(connection, made, "iri, home_document_id, review_status_iri, granularity_iri") == (
        f"{BASE}concept/{made}", None, CONFIRMED, CV + "gran_concept",
    )  # fmt: skip
    assert await canonical(connection, [first, third]) == {first: made, third: made}
    assert await one(connection, "SELECT count(iri), count(DISTINCT merge_id) FROM concept") == (1, 2)
    # confirmed as it was proposed, it keeps its origin
    assert await row(connection, made, "origin_iri, method_iri") == (CV + "orig_model", CV + "meth_llmChoice")

    # one taken out again is its document's proposal, and the others stay
    await undo_merge(connection, third, 2)
    assert await row(connection, third, "merged_into_id, home_document_id, revision") == (None, homes[2], 3)
    assert await canonical(connection, [first]) == {first: made}


async def test_a_label_written_otherwise_is_the_editors(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = add_concept(sync, homes[0], origin_iri=CV + "orig_rule", rule_id="n1.new", confidence=0.5)

    await confirmed(connection, concept, label=" Elektrische Stromstärke ", qualifier=" Physik ")

    assert await row(
        connection, concept, "pref_label, label_key, qualifier, origin_iri, rule_id, method_iri, confidence"
    ) == (
        "Elektrische Stromstärke", "elektrische stromstärke", "Physik", CV + "orig_human", None,
        CV + "meth_manual", None,
    )  # fmt: skip


async def test_two_confirmations_of_one_label_make_one_concept(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    first, second = (
        add_concept(sync, homes[0]),
        add_concept(sync, homes[1], "Die Stromstärke", label_key="stromstärke"),
    )
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            made = await confirmed(other, first)
            waiting = asyncio.create_task(confirmed(connection, second, label="Die Stromstärke"))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(ConceptExists) as exists:
            await waiting

    assert exists.value.concept_id == made
    assert await row(connection, second, "review_status_iri, iri, revision") == (PROPOSED, None, 1)


async def test_a_homonym_is_confirmed_beside_its_twin_with_a_qualifier(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    first, second = (add_concept(sync, home, "Strom") for home in homes[:2])
    await confirmed(connection, first, label="Strom")
    with pytest.raises(ConceptExists) as exists:
        await confirmed(connection, second, label="der Strom")
    assert exists.value.concept_id == first

    assert await confirmed(connection, second, label="Strom", qualifier="Fluss") == second

    assert await one(connection, "SELECT count(*) FROM concept WHERE iri IS NOT NULL") == (2,)


async def test_without_an_iri_base_nothing_is_confirmed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = add_concept(sync, homes[0])

    with pytest.raises(NoIriBase):
        await confirmed(connection, concept, base=None)

    assert await row(connection, concept, "review_status_iri, revision") == (PROPOSED, 1)


async def test_a_competency_is_confirmed_after_its_content(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    contents = [add_concept(sync, home) for home in homes]
    first, second, third = (
        add_competency(sync, home, content) for home, content in zip(homes, contents, strict=True)
    )
    with pytest.raises(ContentNotConfirmed) as refused:
        await confirmed(connection, first, label="Stromstärke anwenden")
    assert refused.value.concept_id == contents[0]
    with pytest.raises(NotOneGroup):  # their contents are two yet
        await confirmed(connection, first, second)

    content = await confirmed(connection, *contents)
    # the one of a content merged into the confirmed one names that from then on
    made = await confirmed(connection, second, first, label="Stromstärke anwenden")

    assert (made, await row(connection, made, "content_concept_id")) == (second, (content,))
    assert await row(connection, first, "content_concept_id, merged_into_id") == (contents[0], made)
    with pytest.raises(ConceptExists) as exists:
        await confirmed(connection, third, label="Stromstärke verwenden")
    assert exists.value.concept_id == made


async def test_a_competency_keeps_its_confirmed_content_though_that_was_merged(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None)
    first, second = add_competency(sync, homes[0], source), add_competency(sync, homes[1], target)
    await merge(connection, source, target, 1)
    (group,) = await proposal_groups(connection, concept_class="competency", after=None, limit=9)
    # shown with the content it is of by now
    assert {each.content_concept_id for each in group.proposals} == {target}

    await confirmed(connection, first, label="Stromstärke anwenden")

    assert await row(connection, first, "content_concept_id, replaced_content_id") == (source, None)
    # and by that content it is the same as the other
    with pytest.raises(ConceptExists) as exists:
        await confirmed(connection, second, label="Stromstärke anwenden")
    assert exists.value.concept_id == first
    (left,) = await proposal_groups(connection, concept_class="competency", after=None, limit=9)
    assert left.confirmed == first
    ((found,),) = (await by_label(connection, homes[2], ["stromstärke anwenden"])).values()
    assert (found.id, found.content_concept_id) == (first, target)


async def test_what_is_no_open_proposal_of_the_group_is_not_confirmed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept, twin = add_concept(sync, homes[0]), add_concept(sync, homes[1])
    general = add_concept(sync, None, "Spannung")
    down = add_concept(sync, homes[0], "Ladung", review_status_iri=REJECTED)
    area = add_concept(sync, homes[0], concept_class="area")

    with pytest.raises(StaleConcept) as stale:
        await confirm(
            connection,
            {concept: 1, twin: 2},
            label="Stromstärke",
            qualifier="",
            granularity_iri=None,
            base=BASE,
        )
    assert (stale.value.concept_id, stale.value.current) == (twin, 1)
    with pytest.raises(NoConcept):
        await confirmed(connection, concept, uuid.uuid4())
    for decided, state in ((general, "confirmed"), (down, "rejected")):
        with pytest.raises(ConceptDecided) as refused:
            await confirmed(connection, decided)
        assert (refused.value.concept_id, refused.value.state) == (decided, state)
    with pytest.raises(NotOneGroup):
        await confirmed(connection, concept, area)
    with pytest.raises(ValueError, match="a proposal at least"):
        await confirmed(connection)

    assert await one(connection, "SELECT max(revision) FROM concept") == (1,)


@pytest.mark.parametrize(
    ("given", "field"),
    [
        ({"label": " . "}, "label"),
        ({"label": "a" * 501}, "label"),
        ({"label": "Strom\x00"}, "label"),
        ({"label": "\u1f80" * 450}, "label"),  # two letters when folded: a key the index has no room for
        ({"qualifier": "a" * 101}, "qualifier"),
        ({"qualifier": "\u200b"}, "qualifier"),  # nobody sees it: two homonyms would look alike
        ({"granularity_iri": CV + "rev_proposed"}, "granularity"),
    ],
    ids=["no letter", "long", "NUL", "long key", "qualifier", "unseen qualifier", "granularity"],
)
async def test_what_the_table_does_not_keep_is_told_by_its_field(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    homes: list[uuid.UUID],
    given: dict[str, Any],
    field: str,
) -> None:
    concept = add_concept(sync, homes[0])

    with pytest.raises(FieldError) as refused:
        await confirmed(connection, concept, **given)

    assert refused.value.key == field


async def test_an_area_has_no_granularity(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    area = add_concept(sync, homes[0], concept_class="area")
    with pytest.raises(FieldError):
        await confirmed(connection, area, granularity_iri=CV + "gran_topic")


async def test_a_vector_being_stored_follows_its_concept_when_it_is_confirmed(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    # confirmed beside the storing, the vector would stay with the document, and go with it
    concept = add_concept(sync, document.id)
    found = await due_texts(connection, "moz", "v/1", document_id=document.id, limit=9)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as storing,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with storing.transaction():
            assert await store_vectors(storing, "moz", "v/1", 2, [(each, (0.6, 0.8)) for each in found]) == 1
            waiting = asyncio.create_task(confirmed(connection, concept))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        await waiting

    assert await one(connection, "SELECT document_id FROM embedding WHERE subject_id = %s", concept) == (
        None,
    )


async def test_a_rejected_proposal_stays_and_is_not_made_again(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept, other = add_concept(sync, homes[0]), add_concept(sync, homes[1])

    await reject(connection, {concept: 1, other: 1})
    await reject(connection, {concept: 2})  # again: as it is

    assert await row(connection, concept, "review_status_iri, revision") == (REJECTED, 2)
    again = NewConcept("content", "Stromstärke", CV + "orig_model", CV + "meth_llmChoice")
    assert await propose(connection, homes[0], again) == concept
    general = add_concept(sync, None, "Spannung")
    with pytest.raises(ConceptDecided):
        await reject(connection, {concept: 2, general: 1})
    with pytest.raises(StaleConcept):
        await reject(connection, {concept: 1})


async def test_a_rejection_is_taken_back(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept, other = add_concept(sync, homes[0]), add_concept(sync, homes[1])
    await reject(connection, {concept: 1, other: 1})

    await reopen(connection, {concept: 2, other: 2})

    assert await row(connection, concept, "review_status_iri, revision") == (PROPOSED, 3)
    (group,) = await proposal_groups(connection, concept_class=None, after=None, limit=9)
    assert {each.id for each in group.proposals} == {concept, other}
    with pytest.raises(ConceptDecided) as open_already:
        await reopen(connection, {concept: 3})
    assert open_already.value.state == "proposed"
    with pytest.raises(StaleConcept):
        await reopen(connection, {concept: 2})


async def test_a_rejection_is_taken_back_beside_the_confirmed_concept_and_merged_into_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    down = add_concept(sync, homes[0])
    await reject(connection, {down: 1})
    known = await confirmed(connection, add_concept(sync, homes[1]))

    await reopen(connection, {down: 2})

    (group,) = await proposal_groups(connection, concept_class=None, after=None, limit=9)
    assert ([each.id for each in group.proposals], group.confirmed) == ([down], known)
    await merge(connection, down, known, 3)
    again = NewConcept("content", "Stromstärke", CV + "orig_model", CV + "meth_llmChoice")
    assert await propose(connection, homes[0], again) == known


async def test_two_competencies_that_became_one_are_both_open_again(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    source, target = add_concept(sync, None, "Strom"), add_concept(sync, None, "Spannung")
    down = add_competency(sync, homes[0], source, review_status_iri=REJECTED)
    proposed = add_competency(sync, homes[0], target)
    await merge(connection, source, target, 1)

    await reopen(connection, {down: 1})

    # one group, confirmed as one
    (group,) = await proposal_groups(connection, concept_class="competency", after=None, limit=9)
    assert {each.id for each in group.proposals} == {down, proposed}
    revisions = {each.id: each.revision for each in group.proposals}
    made = await confirm(
        connection, revisions, label="Spannung anwenden", qualifier="", granularity_iri=None, base=BASE
    )
    assert set((await canonical(connection, [down, proposed])).values()) == {made}


async def test_a_document_has_no_second_proposal_of_a_name_that_was_rejected(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    down, other = add_concept(sync, homes[0], "Strom"), add_concept(sync, homes[0])
    await reject(connection, {down: 1})

    # so that the rejected one can be opened again
    with pytest.raises(ConceptExists) as exists:
        await edit_concept(connection, other, 1, {"label": "Strom"})
    assert exists.value.concept_id == down
    await reopen(connection, {down: 2})
    with pytest.raises(ConceptExists):
        await edit_concept(connection, other, 1, {"label": "Strom"})


async def test_a_rejection_taken_back_twice_at_once_is_taken_back_once(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    down = add_concept(sync, homes[0], review_status_iri=REJECTED)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await reopen(other, {down: 1})
            waiting = asyncio.create_task(reopen(connection, {down: 1}))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(StaleConcept):
            await waiting
    assert await row(connection, down, "review_status_iri, revision") == (PROPOSED, 2)


async def test_a_label_replaced_as_it_is_confirmed_still_finds_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = await confirmed(connection, add_concept(sync, homes[0]), label="Elektrische Stromstärke")
    again = NewConcept("content", "Die Stromstärke", CV + "orig_model", CV + "meth_llmChoice")
    assert await propose(connection, homes[1], again) == concept


async def test_a_proposal_confirmed_meanwhile_is_not_rejected(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = add_concept(sync, homes[0])
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await confirmed(other, concept)
            waiting = asyncio.create_task(reject(connection, {concept: 1}))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        with pytest.raises(StaleConcept):
            await waiting


async def test_the_open_proposals_are_grouped_by_what_they_propose(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    add_concept(sync, homes[2], review_status_iri=REJECTED)
    first = add_concept(sync, homes[0])
    voltage = add_concept(sync, homes[0], "Spannung")
    area = add_concept(sync, homes[0], concept_class="area")
    second = add_concept(sync, homes[1])
    river = add_concept(sync, homes[1], qualifier="Fluss")
    known = add_concept(sync, None, "Spannung")
    competencies = [add_competency(sync, home, of) for home, of in ((homes[0], first), (homes[1], second))]

    groups = await proposal_groups(connection, concept_class=None, after=None, limit=50)

    def ids(found: Any) -> set[tuple[uuid.UUID, ...]]:
        return {tuple(sorted(each.id for each in group.proposals)) for group in found}

    assert ids(groups) == {
        tuple(sorted((first, second))), (voltage,), (area,), (river,), (competencies[0],), (competencies[1],),
    }  # fmt: skip
    assert {group.proposals[0].id: group.confirmed for group in groups}[voltage] == known
    assert [group.key for group in groups] == sorted(str(group.proposals[0].id) for group in groups)
    (strom,) = [group for group in groups if len(group.proposals) == 2]
    assert (strom.label, strom.concept_class) == ("Stromstärke", "content")
    assert {each.document_id for each in strom.proposals} == set(homes[:2])

    # page by page, and of one class
    paged = [
        *await proposal_groups(connection, concept_class=None, after=None, limit=4),
        *await proposal_groups(connection, concept_class=None, after=groups[3].key, limit=4),
    ]
    assert paged == groups
    assert ids(await proposal_groups(connection, concept_class="area", after=None, limit=9)) == {(area,)}
    with pytest.raises(ValueError, match="UUID"):
        await proposal_groups(connection, concept_class=None, after="Strom", limit=9)

    # the contents confirmed as one, their competencies are one group; confirmed too, the next is known
    await confirmed(connection, first, second)
    found = await proposal_groups(connection, concept_class="competency", after=None, limit=9)
    assert (ids(found), found[0].confirmed) == ({tuple(sorted(competencies))}, None)
    await confirmed(connection, competencies[0], label="Stromstärke anwenden")
    (left,) = await proposal_groups(connection, concept_class="competency", after=None, limit=9)
    assert (left.proposals[0].id, left.confirmed) == (competencies[1], competencies[0])


async def test_a_proposal_says_where_it_is_named(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    apply = NewDecomposition(action_text="anwenden", object_text=None, operator_iri=OP + "anwenden")
    target = await decomposed(connection, document, WORDING, MEASURE, apply)
    measure, other = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    concept = add_concept(sync, document.id)
    add_link(sync, document.id, "decomposition_id", measure.id, concept)
    add_link(sync, document.id, "decomposition_id", other.id, concept, review_status_iri=REJECTED)
    add_link(sync, document.id, "node_id", top, concept)

    (group,) = await proposal_groups(connection, concept_class=None, after=None, limit=9)

    (proposal,) = group.proposals
    assert proposal.links == 2
    assert set(proposal.passages) == {
        Passage(target, None, "messen", "Stromstärken"), Passage(None, top, None, None),
    }  # fmt: skip


async def test_a_confirmed_concept_is_found_by_its_label_in_every_document(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, homes: list[uuid.UUID]
) -> None:
    concept = add_concept(sync, homes[0])
    await confirmed(connection, concept)
    ((found,),) = (await by_label(connection, homes[2], ["stromstärke"])).values()
    assert (found.id, found.home_document_id) == (concept, None)
