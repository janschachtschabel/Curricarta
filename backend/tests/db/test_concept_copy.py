"""The concepts a draft copy takes from the revisions it goes back to (app/db/concept_copy.py; plan M3b B2):
found one as ``propose`` (app/db/concepts.py) finds them one, after what the editors did in the copy, in a
nearer revision and to the confirmed ones - and the same as ``propose`` one by one makes of a mix."""

import random
import uuid
from collections.abc import Sequence, Set
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from app.db.concept_links import Holder, NewLink, add_links
from app.db.concepts import NewConcept, by_label, canonical, propose
from app.db.decompositions import MODEL
from app.db.interpretation_copy import adopt_interpretation
from app.db.interpretations import interpretation_of
from tests.db.concept_rows import OP, add_competency, add_concept, merge
from tests.db.test_decompositions import MEASURE, PROPOSED, REJECTED, WORDING, decomposed, mentions, sync
from tests.db.test_editing import document
from tests.db.test_interpretation_copy import copied, frozen
from tests.db.test_interpretation_revisions import next_revision
from tests.db.test_nodes import CV, connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with test_decompositions


async def named_concepts(
    connection: psycopg.AsyncConnection, home: uuid.UUID
) -> dict[uuid.UUID, tuple[Any, ...]]:
    """The proposals of ``home``, each by what it is without its id: a competency's content by what that is by
    now."""
    cursor = await connection.execute(
        "SELECT id, concept_class, language, label_key, qualifier, operator_iri, content_concept_id,"
        " review_status_iri FROM concept WHERE home_document_id = %s",
        (home,),
    )
    rows = await cursor.fetchall()
    ends = await canonical(connection, [row[6] for row in rows if row[6]])
    named = {row[0]: row[1:5] for row in rows}
    return {
        row[0]: (
            row[1],
            "" if row[6] else str(row[2:5]),
            str(row[5]),
            str(named.get(ends[row[6]], ends[row[6]])) if row[6] else "",
            row[7],
        )
        for row in rows
    }


async def concepts_of(connection: psycopg.AsyncConnection, home: uuid.UUID) -> list[tuple[Any, ...]]:
    return sorted((await named_concepts(connection, home)).values())


async def idents(connection: psycopg.AsyncConnection, home: uuid.UUID) -> dict[str, uuid.UUID]:
    cursor = await connection.execute(
        "SELECT pref_label, id FROM concept WHERE home_document_id = %s", (home,)
    )
    return dict(await cursor.fetchall())


async def test_a_content_merged_in_the_copy_does_not_bring_its_competency_again(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    volt = add_concept(sync, document.id, "Volt")
    add_competency(sync, document.id, volt, review_status_iri=REJECTED)
    copy = await copied(connection, document)
    await adopt_interpretation(connection, copy.id)
    before = await idents(connection, copy.id)
    assert before.keys() == {"Volt", "Stromstärke anwenden"}
    merge(sync, before["Volt"], add_concept(sync, None, "Licht"), uuid.uuid4())

    await adopt_interpretation(connection, copy.id)

    assert await idents(connection, copy.id) == before


async def test_a_competency_of_what_the_copys_content_was_merged_into_is_the_same(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    add_competency(sync, document.id, add_concept(sync, document.id, "Volt"), review_status_iri=REJECTED)
    copy = await copied(connection, document)
    light = add_concept(sync, None, "Licht")
    merge(sync, add_concept(sync, copy.id, "Volt"), light, uuid.uuid4())
    add_competency(sync, copy.id, light)
    before = await idents(connection, copy.id)

    await adopt_interpretation(connection, copy.id)

    assert await idents(connection, copy.id) == before


async def test_a_rejection_taken_back_in_a_nearer_revision_does_not_return(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    volt = add_concept(sync, document.id, "Volt", review_status_iri=REJECTED)
    ohm = add_concept(sync, document.id, "Ohm", review_status_iri=REJECTED)
    add_competency(sync, document.id, volt, review_status_iri=REJECTED)
    assert await add_links(connection, document.id, [mentions(Holder("node", top), ohm, "Optik")]) == 1
    second = await next_revision(connection, document)
    add_competency(sync, second.id, add_concept(sync, second.id, "Volt"))
    add_concept(sync, second.id, "Ohm")
    third = await copied(connection, second)

    await adopt_interpretation(connection, third.id)

    # what a link names comes along, as the nearer revision has it
    ((of, name, *_, status),) = await concepts_of(connection, third.id)
    assert (of, name, status) == ("content", "('de', 'ohm', '')", PROPOSED)


async def test_a_merge_in_a_nearer_revision_is_followed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    volt = add_concept(sync, document.id, "Volt")
    ampere = add_competency(sync, document.id, volt)
    held = (await interpretation_of(connection, document.id)).decompositions[0]
    expresses = NewLink(
        Holder("decomposition", held.id), "expresses", ampere, held.text_hash, MODEL, CV + "meth_llmChoice"
    )
    links = [mentions(Holder("node", top), volt, "Optik"), expresses]
    assert await add_links(connection, document.id, links) == 2
    second = await next_revision(connection, document)
    light = add_concept(sync, None, "Licht")
    merge(sync, add_concept(sync, second.id, "Volt"), light, uuid.uuid4())
    third = await copied(connection, second)

    await adopt_interpretation(connection, third.id)

    read = await interpretation_of(connection, third.id)
    assert [link.concept_id for link in read.links] == [light]
    cursor = await connection.execute(
        "SELECT id, content_concept_id FROM concept WHERE home_document_id = %s", (third.id,)
    )
    ((competency, content),) = await cursor.fetchall()
    assert content == light
    assert [link.concept_id for each in read.decompositions for link in each.links] == [competency]


async def test_what_the_copy_has_itself_goes_before_a_nearer_merge(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    volt, ohm = add_concept(sync, document.id, "Volt"), add_concept(sync, document.id, "Ohm")
    add_competency(sync, document.id, ohm, review_status_iri=REJECTED)
    assert await add_links(connection, document.id, [mentions(Holder("node", top), volt, "Optik")]) == 1
    second = await next_revision(connection, document)
    light = add_concept(sync, None, "Licht")
    for label in ("Volt", "Ohm"):
        merge(sync, add_concept(sync, second.id, label), light, uuid.uuid4())
    third = await copied(connection, second)
    own = {add_concept(sync, third.id, "Volt"), add_competency(sync, third.id, light)}

    await adopt_interpretation(connection, third.id)

    # its own Volt is named; the rejected competency of Ohm is the one of Licht it has
    assert set((await named_concepts(connection, third.id)).keys()) == own
    (link,) = (await interpretation_of(connection, third.id)).links
    assert link.concept_id in own


async def test_a_rejected_competency_names_the_confirmed_content_of_the_label(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    for label in ("Volt", "Ohm"):
        content = add_concept(sync, document.id, label)
        add_competency(sync, document.id, content, review_status_iri=REJECTED, pref_label=label + " anwenden")
    volt, ohm = add_concept(sync, None, "Volt"), add_concept(sync, None, "Ohm")
    add_competency(sync, None, ohm)
    # another that is called so too does not come before the one of the label
    sync.execute(
        "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, 'Volt', 'volt', 'alt')",
        (ohm,),
    )
    copy = await copied(connection, document)

    await adopt_interpretation(connection, copy.id)

    # of Volt no second one; of Ohm the competency itself is confirmed
    cursor = await connection.execute(
        "SELECT content_concept_id, review_status_iri FROM concept WHERE home_document_id = %s", (copy.id,)
    )
    assert await cursor.fetchall() == [(volt, REJECTED)]


async def one_by_one(
    connection: psycopg.AsyncConnection,
    copy: uuid.UUID,
    source: uuid.UUID,
    linked: Set[uuid.UUID],
    nearer: Sequence[uuid.UUID],
) -> dict[uuid.UUID, uuid.UUID]:
    """What ``own_concepts`` does, by ``propose``, ``by_label`` and ``canonical`` for each concept."""

    async def rows(where: str, *values: Any) -> list[dict[str, Any]]:
        async with connection.cursor(row_factory=dict_row) as cursor:
            await cursor.execute(
                f"SELECT * FROM concept WHERE {where} ORDER BY id",  # noqa: S608
                values,
            )
            return await cursor.fetchall()

    async def end(concept: uuid.UUID) -> uuid.UUID:
        return (await canonical(connection, [concept]))[concept]

    async def held(home: uuid.UUID, row: dict[str, Any]) -> list[dict[str, Any]]:
        """The proposals of ``home`` that are ``row``, the rejected first."""
        if row["content_concept_id"] is None:
            found = await rows(
                "home_document_id = %s AND concept_class = %s AND language = %s AND label_key = %s"
                " AND qualifier = %s",
                home, row["concept_class"], row["language"], row["label_key"], row["qualifier"],
            )  # fmt: skip
        else:
            wanted = await content_of(row)
            found = [
                each
                for each in await rows(
                    "home_document_id = %s AND operator_iri = %s", home, row["operator_iri"]
                )
                if await content_of(each) == wanted
            ]
        return sorted(
            found, key=lambda each: (each["review_status_iri"] != REJECTED, each["merged_into_id"] is None)
        )

    async def merged(row: dict[str, Any]) -> uuid.UUID | None:
        """The confirmed concept that the nearest revision with ``row`` merged it into."""
        for revision in nearer:
            if there := await held(revision, row):
                last = await end(there[0]["id"])
                return last if await rows("id = %s AND home_document_id IS NULL", last) else None
        return None

    async def confirmed(row: dict[str, Any]) -> list[uuid.UUID]:
        """The confirmed concepts the label names: that of the label alone, where there is one."""
        found = [
            each
            for each in (await by_label(connection, copy, [row["label_key"]], row["language"]))[
                row["label_key"]
            ]
            if each.home_document_id is None and each.concept_class == row["concept_class"]
        ]
        of_label = {
            each["id"]: each["merged_into_id"]
            for each in await rows(
                "home_document_id IS NULL AND label_key = %s AND qualifier = %s",
                row["label_key"], row["qualifier"],
            )
        }  # fmt: skip
        found = [each for each in found if each.id in of_label or not row["qualifier"]]
        found = [
            each
            for each in found
            if each.id in of_label
            or (await rows("id IN (SELECT concept_id FROM concept_label WHERE label_key = %s) AND id = %s",
                           row["label_key"], each.id))
        ]  # fmt: skip
        alone = [each.id for each in found if each.id in of_label and of_label[each.id] is None]
        return alone or [each.id for each in found]

    async def content_of(row: dict[str, Any]) -> Any:
        """What the competency's content is in the copy: a concept, or the label of one it has not."""
        last = await end(row["content_concept_id"])
        (content,) = await rows("id = %s", last)
        if content["home_document_id"] is None:
            return last
        if own := await held(copy, content):
            return await end(own[0]["id"])
        if (into := await merged(content)) is not None:
            return into
        ends = {await end(each) for each in await confirmed(content)}
        return ends.pop() if len(ends) == 1 else (content["label_key"], content["qualifier"])

    async def named(row: dict[str, Any]) -> uuid.UUID:
        if standing := await held(copy, row):
            found: uuid.UUID = standing[0]["id"]
            return found
        if (into := await merged(row)) is not None:
            return into
        content = None
        if row["content_concept_id"] is not None:
            content = await content_of(row)
            if isinstance(content, tuple):
                (of,) = await rows("id = %s", await end(row["content_concept_id"]))
                content = await named(of)
        status = row["review_status_iri"]
        for revision in nearer:
            if there := await held(revision, row):
                status = there[0]["review_status_iri"]
                break
        label = row["pref_label"] + row["qualifier"]
        new = NewConcept(row["concept_class"], label, row["origin_iri"], row["method_iri"],
                         operator_iri=row["operator_iri"], content_concept_id=content)  # fmt: skip
        made = await propose(connection, copy, new)
        await connection.execute(
            "UPDATE concept SET pref_label = %s, label_key = %s, qualifier = %s, review_status_iri = %s"
            " WHERE id = %s",
            (row["pref_label"], row["label_key"], row["qualifier"],
             REJECTED if status == REJECTED else PROPOSED, made),
        )  # fmt: skip
        return made

    async def told(row: dict[str, Any]) -> bool:
        for revision in nearer:
            if await held(revision, row):
                return True
        if row["content_concept_id"] is None:
            return bool(await confirmed(row))
        (content,) = await rows("id = %s", await end(row["content_concept_id"]))
        names = {await content_of(row)}
        if content["home_document_id"] is not None:
            ends = {await end(each) for each in await confirmed(content)}
            names |= ends if len(ends) == 1 else set()
        same = await rows("home_document_id IS NULL AND operator_iri = %s", row["operator_iri"])
        return any([await end(each["content_concept_id"]) in names for each in same])

    of_source = await rows("home_document_id = %s", source)
    proposals = {row["id"]: row for row in of_source}
    ends = {each: await end(each) for each in linked if each in proposals}
    # contents and areas before the competencies made of them, a rejected one before its equals
    ordered = sorted(
        of_source,
        key=lambda row: (row["concept_class"] == "competency", row["review_status_iri"] != REJECTED),
    )
    for row in ordered:
        if row["id"] in ends.values() or (row["review_status_iri"] == REJECTED and not await told(row)):
            await named(row)
    return {each: await named(proposals[last]) if last in proposals else last for each, last in ends.items()}


LABELS = ("Volt", "Ohm", "Licht", "Strom")


def a_mix(sync: psycopg.Connection, dice: random.Random, homes: Sequence[uuid.UUID]) -> None:
    """Concepts of few names, confirmed and of each of ``homes``, some rejected, some merged. What the
    tables refuse - a second of the name, a ring - is left out."""

    def tried(write: Any, *args: Any, **columns: Any) -> list[uuid.UUID]:
        try:
            made = write(sync, *args, **columns)
        except (psycopg.errors.UniqueViolation, psycopg.errors.CheckViolation):
            return []
        return [] if made is None else [made]

    general: list[uuid.UUID] = []
    for home in (None, *homes):
        contents: list[uuid.UUID] = []
        for _ in range(3 if home is None else 5):
            status = {} if home is None or dice.random() < 0.5 else {"review_status_iri": REJECTED}
            contents += tried(
                add_concept,
                home,
                dice.choice(LABELS),
                qualifier=dice.choice(("", "", "", "Physik")),
                **status,
            )
        competencies: list[uuid.UUID] = []
        for _ in range(2 if home is None else 5):
            status = {} if home is None or dice.random() < 0.4 else {"review_status_iri": REJECTED}
            of = dice.choice(contents + (general if home else []))
            competencies += tried(
                add_competency, home, of, operator_iri=OP + dice.choice(("anwenden", "beschreiben")), **status
            )
        for group, targets in ((contents, contents + general), (competencies, competencies)):
            for source in group:
                if dice.random() < 0.3:
                    tried(merge, source, dice.choice(targets), uuid.uuid4())
        if home is None:
            general = contents
            sync.execute(
                "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, %s, %s, 'alt')",
                (contents[0], LABELS[3], LABELS[3].casefold()),
            )


@pytest.mark.parametrize("seed", range(6))
async def test_the_copy_has_the_concepts_that_proposing_one_by_one_makes(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    monkeypatch: pytest.MonkeyPatch,
    seed: int,
) -> None:
    dice = random.Random(seed)  # noqa: S311 - a mix, no secret
    await frozen(connection, document)
    second = await next_revision(connection, document)
    await decomposed(connection, second, WORDING, MEASURE)
    copy = await copied(connection, second)
    a_mix(sync, dice, (document.id, second.id, copy.id))
    for revision in (document, second):
        cursor = await connection.execute(
            "SELECT id, concept_class FROM concept WHERE home_document_id = %s ORDER BY id", (revision.id,)
        )
        each = (await interpretation_of(connection, revision.id)).decompositions
        links = [
            NewLink(Holder("decomposition", held.id), "expresses" if of == "competency" else "mentions",
                    concept, held.text_hash, MODEL, CV + "meth_llmChoice")
            for concept, of in await cursor.fetchall() for held in each if dice.random() < 0.3
        ]  # fmt: skip
        await add_links(connection, revision.id, links)

    async def adopted() -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
        """The copy's concepts, and its links: the statement and place, the relation, and what they name."""
        async with connection.transaction(force_rollback=True):
            for _ in range(2):  # a second time nothing comes
                taken = await adopt_interpretation(connection, copy.id)
            assert taken == 0
            named = await named_concepts(connection, copy.id)
            links = [
                (each.statement_id, each.position, link.relation,
                 str(named.get(link.concept_id, link.concept_id)))
                for each in (await interpretation_of(connection, copy.id)).decompositions
                for link in each.links
            ]  # fmt: skip
            return sorted(named.values()), sorted(links)

    at_once = await adopted()
    assert at_once[1]
    monkeypatch.setattr("app.db.interpretation_copy.own_concepts", one_by_one)
    assert at_once == await adopted()
