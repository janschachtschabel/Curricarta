"""An occupation an editor chooses for a specification (app/db/occupation_choice.py; plan M3c F2): set and
confirmed in one step, over no decision nobody showed them, and the names they look it up by. Every entry is
invented."""

import asyncio
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from app.db.alignment_review import UnknownTarget
from app.db.concept_review import NoIriBase
from app.db.documents import create_document
from app.db.interpretation_review import StaleInterpretation
from app.db.nodes import lock_tree
from app.db.occupation_choice import NoSpecification, choose_occupation
from app.db.occupation_search import names_like
from app.db.occupations import OccupationLink, occupations_of, review_occupation
from app.db.source_queries import SERVICE, Reader
from app.domain.occupation import OccupationName
from tests.db.l1 import add_conversion
from tests.db.occupation_rows import BASE, FALTER, KNICKER, a_link, directory, specification
from tests.db.test_editing import document
from tests.db.test_nodes import CV, connection, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures

PROPOSED, CONFIRMED, REJECTED = CV + "rev_proposed", CV + "rev_confirmed", CV + "rev_rejected"
HUMAN, RULE = CV + "orig_human", CV + "orig_rule"


async def choose(
    connection: psycopg.AsyncConnection, document: Any, of: UUID, name: OccupationName,
    seen: dict[UUID, int] | None = None, *, replaces: UUID | None = None, base: str | None = BASE,
) -> Any:  # fmt: skip
    return await choose_occupation(
        connection, document.id, of, name, seen=seen or {}, replaces=replaces, base=base
    )


async def standing(connection: psycopg.AsyncConnection, document: Any) -> dict[str, OccupationLink]:
    links = await occupations_of(connection, document.id, SERVICE)
    return {str(each.name): each for each in links}


async def test_a_choice_is_set_and_confirmed_at_once(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await directory(connection, FALTER, KNICKER)
    of = await specification(connection, document.id, "Glimmerfalterin und Glimmerknicker")

    made = await choose(connection, document, of, FALTER)

    link = (await standing(connection, document))[FALTER.name]
    assert (made.id, made.revision, made.changed) == (link.id, link.revision, True)
    assert (link.review_status, link.origin, link.method) == (CONFIRMED, HUMAN, CV + "meth_manual")
    assert (link.rule_id, link.confidence, link.kldb_version) == (None, None, "2020")
    assert link.mention_text == "Glimmerfalterin"  # the document's word, not the directory's
    assert link.iri == f"{BASE}occupation/{link.occupation_id}"
    # one more beside it: a curriculum may train for two
    await choose(connection, document, of, KNICKER, {link.id: link.revision})
    assert {each.review_status for each in (await standing(connection, document)).values()} == {CONFIRMED}


async def test_the_document_s_words_are_kept_though_it_names_more_than_the_chosen(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await directory(connection, FALTER, KNICKER)
    texts = {"a": "Glimmerfalter für Geräte", "b": "Glimmerknicker/in, Glimmerfalterin", "c": None}

    for key, text in texts.items():
        of = await specification(connection, document.id, text, "Lampenbau/Glimmerfalter", key=key)
        await choose(connection, document, of, FALTER)

    said = [each.mention_text for each in await occupations_of(connection, document.id, SERVICE)]
    assert said == ["Glimmerfalter", "Glimmerfalterin", "Glimmerfalter"]


async def test_an_occupation_the_document_does_not_name_has_no_words_of_it(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await directory(connection, FALTER)
    of = await specification(connection, document.id, "Lichttechnik")

    await choose(connection, document, of, FALTER)

    assert (await standing(connection, document))[FALTER.name].mention_text is None


async def test_a_choice_in_place_of_another_rejects_that_alone(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await directory(connection, FALTER, KNICKER)
    of = await specification(connection, document.id, "Glimmerfalter/in", key="a")
    other = await specification(connection, document.id, "Glimmerfalter/in", key="b")
    proposed = await a_link(connection, document.id, of)
    beside = await a_link(connection, document.id, other)

    await choose(connection, document, of, KNICKER, {proposed: 1}, replaces=proposed)

    links = {each.id: each for each in await occupations_of(connection, document.id, SERVICE)}
    assert (links[proposed].review_status, links[beside].review_status) == (REJECTED, PROPOSED)
    # chosen again, the rejected one is confirmed, whose proposal it was
    chosen = next(each for each in links.values() if each.kldb_code == KNICKER.code)
    again = await choose(connection, document, of, FALTER, {proposed: 2, chosen.id: 2}, replaces=chosen.id)
    links = {each.id: each for each in await occupations_of(connection, document.id, SERVICE)}
    assert (again.id, links[proposed].review_status, links[proposed].origin) == (proposed, CONFIRMED, RULE)
    assert links[chosen.id].review_status == REJECTED


async def test_the_occupation_there_is_already_stays_as_it_is(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await directory(connection, FALTER)
    of = await specification(connection, document.id, "Glimmerfalter/in")
    made = await choose(connection, document, of, FALTER)

    again = await choose(connection, document, of, FALTER, {made.id: made.revision}, replaces=made.id)

    assert (again.id, again.revision, again.changed) == (made.id, made.revision, False)


async def test_what_was_not_seen_is_not_written_over(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await directory(connection, FALTER, KNICKER)
    of = await specification(connection, document.id, "Glimmerfalter/in")
    link = await a_link(connection, document.id, of)
    await review_occupation(connection, document.id, link, REJECTED, revision=1, base=BASE)
    gone = uuid4()

    for seen, stale in (
        ({}, {link: 2}),  # there meanwhile
        ({link: 1}, {link: 2}),  # decided on meanwhile
        ({link: 2, gone: 1}, {gone: None}),  # taken away meanwhile
    ):
        with pytest.raises(StaleInterpretation) as refused:
            await choose(connection, document, of, FALTER, seen)
        assert refused.value.current == stale
    with pytest.raises(StaleInterpretation) as refused:
        await choose(connection, document, of, KNICKER, {link: 2}, replaces=gone)
    assert refused.value.current == {gone: None}
    [stands] = await occupations_of(connection, document.id, SERVICE)
    assert (stands.revision, stands.review_status) == (2, REJECTED)


async def test_a_choice_that_cannot_be_leaves_nothing(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    of = await specification(connection, document.id, "Glimmerfalter/in")
    with pytest.raises(UnknownTarget):  # no directory at all
        await choose(connection, document, of, FALTER)
    await directory(connection, FALTER)

    for unknown in (KNICKER, OccupationName("99998", "Glimmerfalter"), OccupationName("99998", "?")):
        with pytest.raises(UnknownTarget):
            await choose(connection, document, of, unknown)
    with pytest.raises(NoSpecification):
        await choose(connection, document, uuid4(), FALTER)
    with pytest.raises(NoIriBase):
        await choose(connection, document, of, FALTER, base=None)

    assert await occupations_of(connection, document.id, SERVICE) == []
    cursor = await connection.execute("SELECT count(*) FROM occupation")
    assert await cursor.fetchone() == (0,)


async def test_of_two_choices_at_once_the_second_is_told(
    connection: psycopg.AsyncConnection, document: Any, url: str
) -> None:
    await directory(connection, FALTER, KNICKER)
    of = await specification(connection, document.id, "Glimmerfalter/in")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as first,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as second,
    ):
        async with first.transaction():
            await lock_tree(first, document.id)
            late = asyncio.create_task(choose(second, document, of, KNICKER))
            await waiting_for_a_lock(connection, second.info.backend_pid)
            made = await choose(first, document, of, FALTER)
        with pytest.raises(StaleInterpretation) as refused:
            await late

    assert refused.value.current == {made.id: made.revision}
    assert set(await standing(connection, document)) == {FALTER.name}


async def test_two_documents_choosing_a_new_occupation_at_once_share_it(
    connection: psycopg.AsyncConnection, document: Any, url: str
) -> None:
    await directory(connection, FALTER)
    with psycopg.connect(url, autocommit=True) as sync:
        made = add_conversion(sync, b"\x02" * 32)
    other = await create_document(
        connection, Reader(made["owner"], sees_all=False),
        source_id=made["source"], conversion_id=made["conversion"], sector="school",
    )  # fmt: skip
    ofs = [await specification(connection, each.id, "Glimmerfalter/in") for each in (document, other)]
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as first,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as second,
    ):
        async with first.transaction():
            await choose(first, document, ofs[0], FALTER)
            late = asyncio.create_task(choose(second, other, ofs[1], FALTER))
            await waiting_for_a_lock(connection, second.info.backend_pid)
        await late

    links = [
        link for each in (document, other) for link in await occupations_of(connection, each.id, SERVICE)
    ]
    assert len(links) == 2
    assert len({link.occupation_id for link in links}) == 1


async def test_names_are_found_by_every_word_typed(connection: psycopg.AsyncConnection) -> None:
    field = OccupationName("99997", "Kaufmann/-frau - Glimmerhandel")
    await directory(
        connection, FALTER, KNICKER, field, OccupationName("99998", "Glimmerfalter/in - Nachtlicht")
    )

    async def found(words: str, limit: int = 20) -> list[str]:
        return [each.name for each in (await names_like(connection, words, limit=limit)).names]

    assert await found("Glimmerfalter") == ["Glimmerfalter/in", "Glimmerfalter/in - Nachtlicht"]
    assert await found("nachtl glimmerf") == ["Glimmerfalter/in - Nachtlicht"]
    # as a document writes them
    for written in ("Glimmerfalterin", "Glimmerfalter*in", "Glimmerfalter/-in"):
        assert (await found(written))[0] == "Glimmerfalter/in"
    assert await found("Kauffrau für Glimmerhandel") == [field.name]
    # as a title is pasted, whichever way it tells both
    for written in (
        "Glimmerfalter und Glimmerfalterin", "Glimmerfalter (m/w/d)", "Glimmerfalter /-in",
        "Glimmerfalterin oder Glimmerfalter (w/m/d)", "Glimmerfalter/in",
    ):  # fmt: skip
        assert (await found(written))[0] == "Glimmerfalter/in", written
    for written in (
        "Kaufmann und Kauffrau für Glimmerhandel",
        "Kaufmann/-frau für Glimmerhandel (d)",
        "Kaufmann ODER Kauffrau, Glimmerhandel",
        "Glimmerhandel und Kauffrau",
        "Glimmerhandel bzw. Kauffrau",
    ):
        assert await found(written) == [field.name], written
    # a short word narrows as any other, and is looked for alone
    assert await found("Glimmerfalter Nac") == ["Glimmerfalter/in - Nachtlicht"]
    assert await found("Glimmerfalter IT") == []
    assert set(await found("k")) == {KNICKER.name, field.name}
    assert await found("fal") == ["Glimmerfalter/in", "Glimmerfalter/in - Nachtlicht"]
    # signs are no pattern, and one name is enough where no more are asked for
    assert await found("%") == await found("_") == await found("\\") == []
    assert len(await found("Glimmer", limit=1)) == 1
    assert (await names_like(connection, "Glimmerfalter", limit=1)).version == "2020"


async def test_without_the_directory_no_name_is_found(connection: psycopg.AsyncConnection) -> None:
    assert (await names_like(connection, "Glimmerfalter", limit=5)).names == ()
