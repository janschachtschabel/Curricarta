"""The occupations and the links to them (app/db/occupations.py, occupation_search.py; migration occupation;
plan M3c F1): reviewed, copied, and aligned to ESCO as a concept is. Every entry is invented."""

import asyncio
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.alignment_cases import close_case
from app.db.alignment_lookup import due_sources, note_lookups
from app.db.alignment_open import any_open, count_open, open_cases
from app.db.alignment_proposals import alignments_to_review, review_counts
from app.db.alignment_review import UnknownTarget, review_alignment, set_alignment
from app.db.alignments import alignments_of
from app.db.authority import Relation, active_release
from app.db.concept_review import NoIriBase
from app.db.concept_standing import NoConcept, StaleConcept, standing
from app.db.concepts import lock_concepts
from app.db.decompose_notes import Asker
from app.db.draft_copy import copy_document
from app.db.freezing import freeze
from app.db.interpretation_copy import adopt_interpretation
from app.db.interpretation_review import StaleInterpretation
from app.db.nodes import lock_tree
from app.db.occupation_search import directory_names, esco_occupations
from app.db.occupations import occupation_of, occupations_of, review_occupation
from app.db.source_queries import SERVICE
from app.domain.occupation import OccupationName
from app.vocab.form_values import FieldError
from tests.db.alignment_rows import add_alignment
from tests.db.occupation_rows import (
    BASE,
    FALTER,
    KNICKER,
    a_link,
    an_occupation,
    directory,
    of_esco,
    specification,
)
from tests.db.test_authority_search import iri, load, skill
from tests.db.test_editing import document, one
from tests.db.test_freeze import ready
from tests.db.test_nodes import CV, connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures

PROPOSED, CONFIRMED, REJECTED = CV + "rev_proposed", CV + "rev_confirmed", CV + "rev_rejected"
CLOSE = CV + "rel_closeMatch"
ASKER = Asker("m", "n2/1", 1_000)


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


async def occupation(connection: psycopg.AsyncConnection, id: uuid.UUID) -> tuple[Any, ...]:
    return await one(connection, "SELECT iri, revision FROM occupation WHERE id = %s", id)


async def test_an_occupation_is_one_for_the_forms_of_its_name(connection: psycopg.AsyncConnection) -> None:
    made = await occupation_of(connection, FALTER, "2020")

    assert await occupation_of(connection, OccupationName("99998", "Glimmerfalterin"), "2021") == made
    assert await occupation_of(connection, KNICKER, "2020") != made
    # another code: another occupation
    assert await occupation_of(connection, OccupationName("99999", "Glimmerfalter/in"), "2020") != made
    row = await one(connection, "SELECT name, label_key, kldb_version FROM occupation WHERE id = %s", made)
    assert row == ("Glimmerfalter/in", "glimmerfalter", "2020")


async def test_an_occupation_gets_its_iri_once(connection: psycopg.AsyncConnection, document: Any) -> None:
    link = await a_link(connection, document.id, await specification(connection, document.id, None))
    [row] = await occupations_of(connection, document.id, SERVICE)
    assert (row.id, row.iri, row.review_status, row.revision) == (link, None, PROPOSED, 1)
    with pytest.raises(NoIriBase):
        await review_occupation(connection, document.id, link, CONFIRMED, revision=1, base=None)

    assert await review_occupation(connection, document.id, link, CONFIRMED, revision=1, base=BASE) == 2

    given = f"{BASE}occupation/{row.occupation_id}"
    assert await occupation(connection, row.occupation_id) == (given, 2)
    # taken back and confirmed anew under another base, or none: the IRI is what it was
    assert await review_occupation(connection, document.id, link, REJECTED, revision=2, base=None) == 3
    assert await review_occupation(connection, document.id, link, CONFIRMED, revision=3, base=None) == 4
    second = await a_link(
        connection, document.id, await specification(connection, document.id, None, key="b")
    )
    await review_occupation(
        connection, document.id, second, CONFIRMED, revision=1, base="https://other.example/"
    )
    assert await occupation(connection, row.occupation_id) == (given, 2)
    with pytest.raises(errors.CheckViolation) as refused:
        await connection.execute("UPDATE occupation SET iri = NULL")
    assert refused.value.diag.constraint_name == "occupation_iri_stays"


async def test_a_review_is_of_the_link_as_it_was_seen(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    link = await a_link(connection, document.id, await specification(connection, document.id, None))

    with pytest.raises(StaleInterpretation) as stale:
        await review_occupation(connection, document.id, link, CONFIRMED, revision=2, base=BASE)
    assert stale.value.current == {link: 1}
    for of, named in ((document.id, uuid.uuid4()), (uuid.uuid4(), link)):  # no link, another document's
        with pytest.raises(StaleInterpretation) as stale:
            await review_occupation(connection, of, named, CONFIRMED, revision=1, base=BASE)
        assert stale.value.current == {named: None}
    with pytest.raises(FieldError):
        await review_occupation(connection, document.id, link, CLOSE, revision=1, base=BASE)
    assert await review_occupation(connection, document.id, link, PROPOSED, revision=1, base=BASE) == 1
    [row] = await occupations_of(connection, document.id, SERVICE)
    assert (row.iri, row.revision) == (None, 1)


async def test_a_link_goes_with_its_specification_and_its_run(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    named = await specification(connection, document.id, None)
    await a_link(connection, document.id, named)
    with pytest.raises(errors.UniqueViolation):
        await a_link(connection, document.id, named)

    await connection.execute("DELETE FROM specification WHERE id = %s", (named,))

    assert await occupations_of(connection, document.id, SERVICE) == []
    assert await one(connection, "SELECT count(*) FROM occupation") == (1,)  # it is everyone's


async def test_a_draft_copy_keeps_the_occupation(connection: psycopg.AsyncConnection, document: Any) -> None:
    await ready(connection, document)
    texts = {"a": "Glimmerfalter/in", "b": "Glimmerknicker/in", "c": "Glimmerfalter"}
    made = {key: await specification(connection, document.id, text, key=key) for key, text in texts.items()}
    links = {
        key: await a_link(connection, document.id, of, KNICKER if key == "b" else FALTER)
        for key, of in made.items()
    }
    await freeze(connection, document.id, BASE, accept_violations=False)
    await review_occupation(connection, document.id, links["a"], CONFIRMED, revision=1, base=BASE)
    await review_occupation(connection, document.id, links["b"], REJECTED, revision=1, base=BASE)
    copy = await copy_document(connection, document.id)
    assert await occupations_of(connection, copy, SERVICE) == []
    await connection.execute(  # what its editors changed takes nothing
        "UPDATE specification SET field_text = 'Glimmerknicker' WHERE document_id = %s AND key = 'c'", (copy,)
    )

    assert await adopt_interpretation(connection, copy) == 2

    before = {row.id: row for row in await occupations_of(connection, document.id, SERVICE)}
    first, second = await occupations_of(connection, copy, SERVICE)
    for taken, link, status in ((first, links["a"], CONFIRMED), (second, links["b"], REJECTED)):
        assert (taken.review_status, taken.revision, taken.rule_id) == (status, 2, "n1.occupation")
        assert taken.occupation_id == before[link].occupation_id
        assert taken.id != link and taken.specification_id not in made.values()
    assert await adopt_interpretation(connection, copy) == 0


async def test_an_occupation_with_its_iri_is_aligned_to_esco_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    unnamed, named = await an_occupation(connection, base=None), await an_occupation(connection, KNICKER)

    for source, system in ((unnamed, "esco"), (named, "wikidata"), (named, "gnd"), (uuid.uuid4(), "esco")):
        with pytest.raises((errors.CheckViolation, errors.ForeignKeyViolation)) as refused:
            add_alignment(sync, source, system=system)
        assert refused.value.diag.constraint_name == "alignment_fits"
    add_alignment(sync, named, system="esco")


async def test_an_occupation_goes_the_ways_of_a_concept(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    await load(
        connection, "esco", of_esco(1, "Glimmerfalter"), of_esco(2, "Glimmerknicker"), skill(3, "falten")
    )
    release = await active_release(connection, "esco")
    assert release is not None
    await an_occupation(connection, KNICKER, base=None)  # none confirmed yet
    source = await an_occupation(connection)

    [due] = await due_sources(connection, "esco", release.id, after=None, limit=9)
    assert (due.id, due.concept_class, due.label, due.qualifier, due.alternatives) == (
        source, "occupation", "Glimmerfalter/in", "", (),
    )  # fmt: skip
    await note_lookups(connection, "esco", release.id, [(due, "open")])
    assert await due_sources(connection, "esco", release.id, after=None, limit=9) == []
    [case] = await open_cases(connection, "esco", ASKER)
    assert (case.source, case.definition, case.broader) == (due, None, None)
    assert (await count_open(connection, "esco", ASKER), await any_open(connection, "esco", ASKER)) == (
        1,
        True,
    )
    [item] = await alignments_to_review(connection, system=None, after=None, limit=9)
    assert (item.concept.id, item.concept.revision, item.concept.label, item.concept.concept_class) == (
        source, 2, "Glimmerfalter/in", "occupation",
    )  # fmt: skip
    assert (await review_counts(connection))["esco"].open == 1

    # by hand: an occupation, never a skill, and seen as it is
    for wrong in (iri(3), iri(1)):
        with pytest.raises(UnknownTarget):
            await set_alignment(
                connection, source, "esco", wrong, CLOSE, concept_revision=2, role="redaktion"
            )
    with pytest.raises(StaleConcept):
        await set_alignment(
            connection, source, "esco", iri(1, "occupation"), CLOSE, concept_revision=1, role="redaktion"
        )
    with pytest.raises(FieldError):
        await load(connection, "wikidata", of_esco(1, "Glimmerfalter", kind="item"))
        await set_alignment(
            connection, source, "wikidata", iri(1, "occupation"), CLOSE, concept_revision=2, role="redaktion"
        )
    made = await set_alignment(
        connection, source, "esco", iri(1, "occupation"), CLOSE, concept_revision=2, role="redaktion"
    )
    assert (made.new, made.revision) == (True, 1)
    assert await open_cases(connection, "esco", ASKER) == []

    # turned down, it is due again; confirmed once more, and a case closed
    assert await review_alignment(
        connection, made.id, "rejected", revision=1, concept=None, relation=None, role="redaktion"
    ) == 2  # fmt: skip
    assert [each.id for each in await due_sources(connection, "esco", release.id, after=None, limit=9)] == [
        source
    ]
    await note_lookups(connection, "esco", release.id, [(due, "open")])
    await close_case(connection, source, "esco", concept_revision=2, role="redaktion")
    assert await open_cases(connection, "esco", ASKER) == []
    with pytest.raises(StaleConcept):
        await review_alignment(
            connection, made.id, "confirmed", revision=2, concept=(source, 1), relation=None, role="admin"
        )
    assert await review_alignment(
        connection, made.id, "confirmed", revision=2, concept=(source, 2), relation=None, role="admin"
    ) == 3  # fmt: skip
    [row] = (await alignments_of(connection, [source]))[source]
    assert (row.review_status, row.target_label) == (CONFIRMED, "Glimmerfalter")
    # no concept for what concepts alone can do
    with pytest.raises(NoConcept):
        await standing(connection, [source])


async def test_the_directory_is_searched_by_the_words_of_the_texts(
    connection: psycopg.AsyncConnection,
) -> None:
    assert (await directory_names(connection, ["Glimmerfalter"])).names == ()  # none loaded
    chef = OccupationName("99990", "Glimmerangestellte/r")
    await directory(connection, FALTER, KNICKER, chef, version="2021")

    found = await directory_names(connection, ["Die GLIMMERFALTERIN", "Glimmerangestellter 100 %_"])

    assert (set(found.names), found.version) == ({FALTER, chef}, "2021")
    assert (await directory_names(connection, [])).names == ()


async def test_candidates_come_from_the_key_s_groups_first(connection: psycopg.AsyncConnection) -> None:
    await directory(
        connection, FALTER, KNICKER, key=(Relation("99998", "9998", 1), Relation("99998", "9997", 2))
    )
    await load(
        connection, "esco",
        of_esco(1, "Funkelwart", group="9997"), of_esco(2, "Glimmerfalter", group="9997"),
        of_esco(3, "Schimmerwart"), of_esco(4, "Glimmerfalter für Lampen"),
        of_esco(5, "Glimmerfalter/Glimmerfalterin", group="9111"), skill(6, "Glimmerfalter", code="9998"),
    )  # fmt: skip

    keyed, keyless = await esco_occupations(connection, [FALTER, KNICKER])

    # the main group's, in it by words, then the other's; what is outside is none, called so or not
    assert [each.id for each in keyed.candidates] == [iri(n, "occupation") for n in (4, 3, 2, 1)]
    assert [each.rank for each in keyed.candidates] == [1, 2, 3, 4]
    assert keyed.named == {iri(2, "occupation")}
    # the key leads nowhere: by words among all, which find no skill
    assert {each.kind for each in keyless.candidates} <= {"occupation"}
    assert keyless.named == frozenset()
    [unkeyed] = await esco_occupations(connection, [OccupationName("99997", "Glimmerfalter/in")])
    assert {iri(2, "occupation"), iri(5, "occupation")} == unkeyed.named
    assert {each.id for each in unkeyed.candidates} >= unkeyed.named
    assert await esco_occupations(connection, []) == []


async def test_of_two_reviews_at_once_the_second_is_told(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    link = await a_link(connection, document.id, await specification(connection, document.id, None))
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            # as a job that writes the document's links: under the tree's lock alone
            await lock_tree(other, document.id)
            late = asyncio.create_task(
                review_occupation(connection, document.id, link, CONFIRMED, revision=1, base=BASE)
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
            await other.execute(
                "UPDATE occupation_link SET review_status_iri = %s, revision = 2 WHERE id = %s",
                (REJECTED, link),
            )
        with pytest.raises(StaleInterpretation) as stale:
            await late
    assert stale.value.current == {link: 2}
    [row] = await occupations_of(connection, document.id, SERVICE)
    assert (row.review_status, row.iri) == (REJECTED, None)


async def test_two_documents_that_confirm_an_occupation_at_once_give_it_one_iri(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    link = await a_link(connection, document.id, await specification(connection, document.id, None))
    [row] = await occupations_of(connection, document.id, SERVICE)
    given = f"https://other.example/occupation/{row.occupation_id}"
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            # as the review of another document's link does it, whose tree is another
            await lock_concepts(other)
            late = asyncio.create_task(
                review_occupation(connection, document.id, link, CONFIRMED, revision=1, base=BASE)
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
            await other.execute(
                "UPDATE occupation SET iri = %s, revision = 2 WHERE id = %s", (given, row.occupation_id)
            )
        assert await late == 2
    assert await occupation(connection, row.occupation_id) == (given, 2)
