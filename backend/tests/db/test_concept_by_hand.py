"""A concept a person names for a passage (app/db/concept_by_hand.py; plan M3d A4): proposed where the label
names none and linked at once, once however often it is sent, and nothing told of other documents' texts."""

import asyncio
import uuid
from typing import Any

import psycopg
import pytest

from app.db.concept_by_hand import LabelTaken, link_by_label
from app.db.concept_links import Holder
from app.db.concept_review import confirm as confirmed_by_editors
from app.db.concept_review import reject
from app.db.concept_standing import ConceptDecided
from app.db.interpretation_review import HolderUnfit, LinkSet, NoLink, StaleInterpretation, set_link
from app.db.interpretations import LinkRow, interpretation_of
from app.db.nodes import lock_tree
from app.db.source_queries import SERVICE
from app.vocab.form_values import FieldError
from tests.db.concept_rows import add_concept, confirm, merge
from tests.db.test_concept_review import homes
from tests.db.test_concepts import label
from tests.db.test_decompositions import CONFIRMED, PROPOSED, REJECTED, statement_id, sync
from tests.db.test_editing import document, one
from tests.db.test_freeze import ready
from tests.db.test_nodes import CV, connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "homes", "sync", "url"]  # the fixtures, shared with test_decompositions


@pytest.fixture
async def title(connection: psycopg.AsyncConnection, document: Any) -> Holder:
    """The title of a node of the document."""
    return Holder("node", await ready(connection, document))


async def the_link(connection: psycopg.AsyncConnection, document: Any) -> LinkRow:
    (found,) = (await interpretation_of(connection, document.id, SERVICE)).links
    return found


async def stock(connection: psycopg.AsyncConnection) -> tuple[Any, ...]:
    """How many concepts and links there are, with their entities."""
    return await one(
        connection,
        "SELECT (SELECT count(*) FROM concept), (SELECT count(*) FROM concept_link),"
        " (SELECT count(*) FROM entity WHERE kind IN ('concept', 'concept_link'))",
    )


async def test_a_concept_proposed_by_hand_is_linked_and_a_person_s(
    connection: psycopg.AsyncConnection, document: Any, title: Holder
) -> None:
    made = await link_by_label(connection, document.id, title, " Die Stromstärke ", replaces=None)

    link = await the_link(connection, document)
    assert made == LinkSet(link.id, True)
    assert (link.holder, link.relation, link.origin, link.method, link.review_status) == (
        title, "mentions", CV + "orig_human", CV + "meth_manual", CONFIRMED,
    )  # fmt: skip
    assert await one(
        connection,
        "SELECT id, concept_class, pref_label, label_key, home_document_id, origin_iri, method_iri,"
        " review_status_iri, iri, run_id, rule_id, confidence FROM concept",
    ) == (
        link.concept_id, "content", "Die Stromstärke", "stromstärke", document.id, CV + "orig_human",
        CV + "meth_manual", PROPOSED, None, None, None, None,
    )  # fmt: skip


async def test_a_label_of_a_confirmed_concept_links_that_one(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder
) -> None:
    concept = add_concept(sync, None)
    label(sync, concept, "Amperezahl", "alt")

    await link_by_label(connection, document.id, title, "die STROMSTÄRKE", replaces=None)

    assert (await the_link(connection, document)).concept_id == concept
    assert (await link_by_label(connection, document.id, title, "Amperezahl", replaces=None)).changed is False
    assert await stock(connection) == (1, 1, 2)


@pytest.mark.parametrize("beside", ["qualified", "another name", "the document's own", "ambiguous there"])
async def test_a_label_of_two_concepts_is_told_with_both(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder, beside: str
) -> None:
    concept = add_concept(sync, None, "Strom")
    if beside == "qualified":
        other = add_concept(sync, None, "Strom", qualifier="Gewässer")
    elif beside == "another name":
        other = add_concept(sync, None, "Fluss")
        label(sync, other, "Strom", "alt")
    elif beside == "the document's own":
        other = add_concept(sync, document.id, "Strom")
    else:
        other = add_concept(sync, document.id, "Fluss")
        label(sync, other, "Strom", "ambiguous")

    with pytest.raises(LabelTaken) as taken:
        await link_by_label(connection, document.id, title, "Strom", replaces=None)

    assert (len(taken.value.concepts), set(taken.value.concepts)) == (2, {concept, other})
    assert await stock(connection) == (2, 0, 2)
    # each is one to choose instead
    for each in taken.value.concepts:
        assert (await set_link(connection, document.id, title, each, replaces=None)).changed


async def test_a_concept_that_needs_a_qualifier_is_told_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder
) -> None:
    river = add_concept(sync, None, "Strom", qualifier="Gewässer")

    with pytest.raises(LabelTaken) as taken:
        await link_by_label(connection, document.id, title, "Strom", replaces=None)

    assert taken.value.concepts == (river,)


async def test_a_rejected_concept_is_not_proposed_again(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder
) -> None:
    refused = add_concept(sync, document.id, review_status_iri=REJECTED)
    label(sync, refused, "Amperezahl", "alt")

    for text in ("Stromstärke", "Amperezahl"):  # nor by another name of it
        with pytest.raises(ConceptDecided) as decided:
            await link_by_label(connection, document.id, title, text, replaces=None)
        assert (decided.value.concept_id, decided.value.state) == (refused, "rejected")

    assert await stock(connection) == (1, 0, 1)
    # beside a confirmed one of the name, that one is told: the rejected is none to choose
    concept = add_concept(sync, None)
    with pytest.raises(LabelTaken) as taken:
        await link_by_label(connection, document.id, title, "Stromstärke", replaces=None)
    assert taken.value.concepts == (concept,)


async def test_two_proposals_at_once_are_one_concept(
    url: str, connection: psycopg.AsyncConnection, document: Any, title: Holder
) -> None:
    beside = Holder("statement", await statement_id(connection, document.id, "Sie prüfen."))
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await link_by_label(other, document.id, title, "Stromstärke", replaces=None)
            waiting = asyncio.create_task(
                link_by_label(connection, document.id, beside, "stromstärke", replaces=None)
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert (await waiting).changed

    links = (await interpretation_of(connection, document.id, SERVICE)).links
    assert {link.holder for link in links} == {title, beside}
    assert len({link.concept_id for link in links}) == 1
    assert await stock(connection) == (1, 2, 3)


async def test_the_tree_is_locked_before_the_concepts(
    url: str, connection: psycopg.AsyncConnection, document: Any, title: Holder
) -> None:
    # the other way round it and a run would wait for each other
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await lock_tree(other, document.id)
            waiting = asyncio.create_task(
                link_by_label(connection, document.id, title, "Strom", replaces=None)
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
            free = await one(watcher, "SELECT pg_try_advisory_xact_lock(hashtextextended('concepts', 0))")
        assert (await waiting).changed
    assert free == (True,)


@pytest.mark.parametrize("why", ["rejected", "of no document", "another's link", "seen otherwise"])
async def test_a_link_refused_leaves_no_concept(
    connection: psycopg.AsyncConnection, document: Any, title: Holder, why: str
) -> None:
    replaces: tuple[uuid.UUID, int] | None = None
    home, there = document.id, 0
    error: type[Exception] = HolderUnfit
    if why == "rejected":
        await connection.execute("UPDATE node SET review_status_iri = %s WHERE id = %s", (REJECTED, title.id))
    elif why == "of no document":  # taken away since the caller asked for it
        home = uuid.uuid4()
    elif why == "another's link":
        replaces, error = (uuid.uuid4(), 1), NoLink
    else:
        there = 1
        wrong, _ = await link_by_label(connection, document.id, title, "Licht", replaces=None)
        replaces, error = (wrong, 2), StaleInterpretation

    with pytest.raises(error):
        await link_by_label(connection, home, title, "Stromstärke", replaces=replaces)

    assert await stock(connection) == (there, there, 2 * there)


async def test_an_answer_lost_and_asked_for_again_makes_nothing_twice(
    connection: psycopg.AsyncConnection, document: Any, title: Holder
) -> None:
    first = await link_by_label(connection, document.id, title, "Licht", replaces=None)
    assert await link_by_label(connection, document.id, title, "Licht", replaces=None) == (first.id, False)
    assert await stock(connection) == (1, 1, 2)

    second = await link_by_label(connection, document.id, title, "Optik", replaces=(first.id, 1))
    # sent again it is told that the link to replace is replaced
    with pytest.raises(StaleInterpretation) as stale:
        await link_by_label(connection, document.id, title, "Optik", replaces=(first.id, 1))
    assert stale.value.current == {first.id: 2}
    assert await stock(connection) == (2, 2, 4)
    states = {
        link.id: link.review_status
        for link in (await interpretation_of(connection, document.id, SERVICE)).links
    }
    assert states == {first.id: REJECTED, second.id: CONFIRMED}


@pytest.mark.parametrize(
    "elsewhere", ["proposed", "rejected", "merged into two", "formerly of two", "ambiguous", "renamed there",
     "one merged, one ambiguous", "one former, one ambiguous"],
)  # fmt: skip
@pytest.mark.parametrize("known", [False, True], ids=["none of the name", "a confirmed one"])
async def test_what_other_documents_say_is_not_told(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder,
    homes: list[uuid.UUID], elsewhere: str, known: bool,
) -> None:  # fmt: skip
    # nor by a former name of a confirmed concept: it may be of a private text, and the search does not find
    # by it either (app/db/candidates.py)
    concept = add_concept(sync, None, "Strom") if known else None
    if elsewhere in ("proposed", "rejected"):
        status = PROPOSED if elsewhere == "proposed" else REJECTED
        add_concept(sync, homes[0], "Strom", review_status_iri=status)
    elif elsewhere == "renamed there":
        label(sync, add_concept(sync, homes[0], "Fluss"), "Strom", "hidden")
    else:
        ways = {
            "merged into two": ("merged", "merged"), "formerly of two": ("hidden", "hidden"),
            "ambiguous": ("ambiguous", "ambiguous"), "one merged, one ambiguous": ("merged", "ambiguous"),
            "one former, one ambiguous": ("hidden", "ambiguous"),
        }[elsewhere]  # fmt: skip
        for home, name, way in zip(homes, ("Stromstärke", "Fluss"), ways, strict=False):
            into = add_concept(sync, None, name)
            if way == "merged":
                merge(sync, add_concept(sync, home, "Strom"), into, uuid.uuid4())
            else:
                label(sync, into, "Strom", way)

    made = await link_by_label(connection, document.id, title, "Strom", replaces=None)

    link = await the_link(connection, document)
    if known:
        assert link.concept_id == concept
    else:
        told = "SELECT pref_label, home_document_id FROM concept WHERE id = %s"
        assert await one(connection, told, link.concept_id) == ("Strom", document.id)
    assert await link_by_label(connection, document.id, title, "Strom", replaces=None) == (made.id, False)


async def test_a_rejected_proposal_stays_so_whatever_was_merged_elsewhere(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder,
    homes: list[uuid.UUID],
) -> None:  # fmt: skip
    refused = add_concept(sync, document.id, "Strom", review_status_iri=REJECTED)
    merge(sync, add_concept(sync, homes[0], "Strom"), add_concept(sync, None), uuid.uuid4())

    with pytest.raises(ConceptDecided) as decided:
        await link_by_label(connection, document.id, title, "Strom", replaces=None)

    assert decided.value.concept_id == refused


async def test_a_label_the_editors_merged_into_one_concept_leads_there(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder,
    homes: list[uuid.UUID],
) -> None:  # fmt: skip
    # as a run links it (app/db/concepts.py): the editors said what the label is
    concept = add_concept(sync, homes[0])
    confirm(sync, concept)
    merge(sync, add_concept(sync, homes[1], "Strom"), concept, uuid.uuid4())

    await link_by_label(connection, document.id, title, "Strom", replaces=None)

    assert (await the_link(connection, document)).concept_id == concept


@pytest.mark.parametrize(
    ("text", "problem"),
    [(" … ", "required"), ("", "required"), ("x" * 501, "too_long"), ("Strom\0", "not_storable")],
    ids=["signs", "blank", "long", "nul"],
)
async def test_a_label_the_table_does_not_keep_is_refused_by_its_field(
    connection: psycopg.AsyncConnection, document: Any, title: Holder, text: str, problem: str
) -> None:
    with pytest.raises(FieldError) as refused:
        await link_by_label(connection, document.id, title, text, replaces=None)

    assert (refused.value.key, refused.value.problem) == ("label", problem)


async def named_parts(connection: psycopg.AsyncConnection, document: Any) -> tuple[Any, ...]:
    """What the document's one link names."""
    told = "SELECT pref_label, label_key, qualifier, home_document_id, origin_iri FROM concept WHERE id = %s"
    return await one(connection, told, (await the_link(connection, document)).concept_id)


async def test_a_label_with_a_qualifier_links_the_concept_that_has_both(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder,
    homes: list[uuid.UUID],
) -> None:  # fmt: skip
    add_concept(sync, None, "Strom")
    add_concept(sync, None, "Strom", qualifier="Physik")
    add_concept(sync, None, "Strom", qualifier="Gewässer", concept_class="area")
    river = add_concept(sync, None, "Strom", qualifier="Gewässer")

    await link_by_label(connection, document.id, title, "der STROM  (gewässer)", replaces=None)

    assert (await the_link(connection, document)).concept_id == river
    assert await stock(connection) == (4, 1, 5)


async def test_a_label_with_a_qualifier_no_concept_has_is_proposed_with_both(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder
) -> None:
    # the way out for who means another thing than the concepts told
    add_concept(sync, None, "Strom", qualifier="Gewässer")
    with pytest.raises(LabelTaken):
        await link_by_label(connection, document.id, title, "Strom", replaces=None)

    made = await link_by_label(connection, document.id, title, "Strom (Physik)", replaces=None)

    assert await named_parts(connection, document) == (
        "Strom", "strom", "Physik", document.id, CV + "orig_human",
    )  # fmt: skip
    again = await link_by_label(connection, document.id, title, "Strom (Physik)", replaces=None)
    assert again == (made.id, False)
    assert await stock(connection) == (2, 1, 3)


@pytest.mark.parametrize("text", ["Strom ()", "(Strom)", "Strom(Physik)", f"Strom ({'x' * 101})"])
async def test_a_parenthesis_that_is_no_qualifier_stays_the_label_s(
    connection: psycopg.AsyncConnection, document: Any, title: Holder, text: str
) -> None:
    await link_by_label(connection, document.id, title, text, replaces=None)

    assert (await named_parts(connection, document))[::2] == (text, "", CV + "orig_human")


async def test_a_concept_whose_label_has_the_parenthesis_counts_too(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder,
    homes: list[uuid.UUID],
) -> None:  # fmt: skip
    whole = add_concept(sync, document.id, "Strom (Gewässer)")
    await link_by_label(connection, document.id, title, "Strom (Gewässer)", replaces=None)
    assert (await the_link(connection, document)).concept_id == whole

    parted = add_concept(sync, None, "Strom", qualifier="Gewässer")
    # what others' texts were merged into is not told beside them
    merge(
        sync, add_concept(sync, homes[0], "Strom (Gewässer)"), add_concept(sync, None, "Bach"), uuid.uuid4()
    )
    with pytest.raises(LabelTaken) as taken:
        await link_by_label(connection, document.id, title, "Strom (Gewässer)", replaces=None)
    assert set(taken.value.concepts) == {whole, parted}
    second = add_concept(sync, None, "Strom (Gewässer)")
    with pytest.raises(LabelTaken) as taken:
        await link_by_label(connection, document.id, title, "Strom (Gewässer)", replaces=None)
    assert set(taken.value.concepts) == {whole, parted, second}
    merge(sync, second, parted, uuid.uuid4())

    # merged into it they are one
    merge(sync, whole, parted, uuid.uuid4())
    beside = Holder("statement", await statement_id(connection, document.id, "Sie prüfen."))
    await link_by_label(connection, document.id, beside, "Strom (Gewässer)", replaces=None)
    links = (await interpretation_of(connection, document.id, SERVICE)).links
    assert {link.concept_id for link in links if link.holder == beside} == {parted}


async def test_a_rejected_concept_with_a_qualifier_is_not_proposed_again(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder
) -> None:
    refused = add_concept(sync, document.id, "Strom", qualifier="Gewässer", review_status_iri=REJECTED)

    with pytest.raises(ConceptDecided) as decided:
        await link_by_label(connection, document.id, title, "Strom (Gewässer)", replaces=None)

    assert (decided.value.concept_id, decided.value.state) == (refused, "rejected")
    await link_by_label(connection, document.id, title, "Strom (Physik)", replaces=None)
    assert await stock(connection) == (2, 1, 3)


@pytest.mark.parametrize("elsewhere", ["proposed", "rejected", "merged", "merged and ambiguous"])
@pytest.mark.parametrize("known", [False, True], ids=["none with both", "a confirmed one"])
async def test_a_qualifier_tells_nothing_of_other_documents(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder,
    homes: list[uuid.UUID], elsewhere: str, known: bool,
) -> None:  # fmt: skip
    concept = add_concept(sync, None, "Strom", qualifier="Gewässer") if known else None
    status = REJECTED if elsewhere == "rejected" else PROPOSED
    private = add_concept(sync, homes[0], "Strom", qualifier="Gewässer", review_status_iri=status)
    if elsewhere.startswith("merged"):
        merge(sync, private, add_concept(sync, None, "Fluss"), uuid.uuid4())
    if elsewhere == "merged and ambiguous":  # labels of the whole text, of two concepts
        merge(sync, add_concept(sync, homes[1], "Strom (Gewässer)"), add_concept(sync, None), uuid.uuid4())
        label(sync, add_concept(sync, None, "Bach"), "Strom (Gewässer)", "ambiguous")

    await link_by_label(connection, document.id, title, "Strom (Gewässer)", replaces=None)

    if known:
        assert (await the_link(connection, document)).concept_id == concept
    else:
        assert (await named_parts(connection, document))[:4] == ("Strom", "strom", "Gewässer", document.id)


async def test_signs_nobody_sees_make_no_second_concept(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder
) -> None:
    concept = add_concept(sync, None, "Strom")

    for text in ("Strom\x01", "Str\x1fom", "\u202eStrom", "\u3164Strom"):
        await link_by_label(connection, document.id, title, text, replaces=None)
    with pytest.raises(FieldError) as refused:
        await link_by_label(connection, document.id, title, "\u3164", replaces=None)

    assert (refused.value.key, refused.value.problem) == ("label", "required")
    assert (await the_link(connection, document)).concept_id == concept
    assert await stock(connection) == (1, 1, 2)


@pytest.mark.parametrize("decision", ["rejected", "confirmed", "confirmed elsewhere"])
async def test_an_editor_s_decision_made_meanwhile_holds(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, title: Holder,
    homes: list[uuid.UUID], decision: str,
) -> None:  # fmt: skip
    concept = add_concept(sync, homes[0] if decision == "confirmed elsewhere" else document.id)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            if decision == "rejected":
                await reject(other, {concept: 1})
            else:
                await confirmed_by_editors(
                    other, {concept: 1}, label="Stromstärke", qualifier="", granularity_iri=None,
                    base="https://example.org/",
                )  # fmt: skip
            waiting = asyncio.create_task(
                link_by_label(connection, document.id, title, "Stromstärke", replaces=None)
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        if decision == "rejected":
            with pytest.raises(ConceptDecided):
                await waiting
            assert await stock(connection) == (1, 0, 1)
        else:
            assert (await waiting).changed
            assert (await the_link(connection, document)).concept_id == concept
