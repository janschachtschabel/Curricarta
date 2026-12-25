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

from app.db.concept_editing import edit_concept
from app.db.concept_links import Holder, NewLink, add_links
from app.db.concepts import NewConcept, by_label, canonical, propose
from app.db.decompositions import MODEL
from app.db.interpretation_copy import adopt_interpretation
from app.db.interpretations import interpretation_of
from app.db.source_queries import SERVICE
from tests.db.concept_rows import OP, add_competency, add_concept, merge
from tests.db.l1 import add_conversion, add_document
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
    held = (await interpretation_of(connection, document.id, SERVICE)).decompositions[0]
    assert held.text_hash is not None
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

    read = await interpretation_of(connection, third.id, SERVICE)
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
    (link,) = (await interpretation_of(connection, third.id, SERVICE)).links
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


@pytest.mark.parametrize("why", ["merged", "renamed"])
async def test_a_label_that_leads_to_a_confirmed_concept_is_not_proposed_again(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, why: str
) -> None:
    top = await frozen(connection, document)
    volt, ohm = add_concept(sync, document.id, "Volt"), add_concept(sync, document.id, "Ohm")
    turned_down = add_concept(sync, document.id, "Licht", review_status_iri=REJECTED)
    ampere = add_competency(sync, document.id, volt, review_status_iri=REJECTED)
    links = [mentions(Holder("node", top), each, "Optik") for each in (volt, ohm, turned_down)]
    assert await add_links(connection, document.id, links) == 3
    known = {}
    for label in ("Volt", "Licht"):
        known[label] = add_concept(sync, None, label if why == "renamed" else label + "wert")
        if why == "renamed":
            await edit_concept(connection, known[label], 1, {"label": label + "wert"})
        else:
            merge(sync, add_concept(sync, None, label), known[label], uuid.uuid4())
    copy = await copied(connection, document)

    await adopt_interpretation(connection, copy.id)

    own = await named_concepts(connection, copy.id)
    # the rejected one that a link names stays one, and a competency is of what its content's label leads to
    assert sorted(name for _, name, *_ in own.values()) == ["", "('de', 'licht', '')", "('de', 'ohm', '')"]
    ((content, status),) = [each[3:] for each in own.values() if each[0] == "competency"]
    assert (content, status) == (str(known["Volt"]), REJECTED)
    named = {link.concept_id for link in (await interpretation_of(connection, copy.id, SERVICE)).links}
    assert known["Volt"] in named and known["Licht"] not in named and len(named) == 3
    assert ampere not in own


async def test_a_renamed_proposal_keeps_its_former_label_in_the_copy(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    volt = add_concept(sync, document.id, "Volt")
    assert await add_links(connection, document.id, [mentions(Holder("node", top), volt, "Optik")]) == 1
    second = await copied(connection, document)
    await edit_concept(connection, volt, 1, {"label": "Spannung"})

    await adopt_interpretation(connection, second.id)

    (link,) = (await interpretation_of(connection, second.id, SERVICE)).links
    assert link.concept_id != volt
    again = NewConcept("content", "Volt", CV + "orig_model", CV + "meth_llmChoice")
    assert await propose(connection, second.id, again) == link.concept_id


async def test_a_proposal_renamed_in_the_copy_is_the_one_its_former_label_names(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    volt = add_concept(sync, document.id, "Volt")
    add_competency(sync, document.id, volt, review_status_iri=REJECTED)
    assert await add_links(connection, document.id, [mentions(Holder("node", top), volt, "Optik")]) == 1
    copy = await copied(connection, document)
    own = add_concept(sync, copy.id, "Volt")
    await edit_concept(connection, own, 1, {"label": "Spannung"})
    ampere = add_competency(sync, copy.id, own)

    await adopt_interpretation(connection, copy.id)

    assert (await named_concepts(connection, copy.id)).keys() == {own, ampere}
    (link,) = (await interpretation_of(connection, copy.id, SERVICE)).links
    assert link.concept_id == own


async def test_a_rejection_is_not_brought_where_the_label_leads_to_a_confirmed_concept(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    add_concept(sync, document.id, "Volt", review_status_iri=REJECTED)
    ohm = add_concept(sync, document.id, "Ohm")
    add_competency(sync, document.id, ohm, review_status_iri=REJECTED)
    # another document's labels were merged away; the competency of the one is confirmed
    other, light = add_document(sync, add_conversion(sync, b"\x02" * 32)), add_concept(sync, None, "Licht")
    for label in ("Volt", "Ohm"):
        merge(sync, add_concept(sync, other, label), light, uuid.uuid4())
    add_competency(sync, None, light)
    copy = await copied(connection, document)
    own = add_concept(sync, copy.id, "Ohm")

    await adopt_interpretation(connection, copy.id)

    assert (await named_concepts(connection, copy.id)).keys() == {own}


@pytest.mark.parametrize(
    ("named", "qualifier", "leads"),
    [
        ("merged", "Physik", True),
        ("merged", "", False),  # the name alone is no name of one that needed a qualifier
        ("merged both", "", True),
        ("another's", "", True),
        ("renamed", "", False),
        ("merged", "Chemie", False),  # another concept than the one merged away
        ("two ends", "", False),
        ("merged in the copy", "", False),  # into a proposal of its own
    ],
)
async def test_a_label_leads_to_one_concept_alone(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    named: str,
    qualifier: str,
    leads: bool,
) -> None:
    top = await frozen(connection, document)
    volt = add_concept(sync, document.id, "Volt", qualifier=qualifier)
    assert await add_links(connection, document.id, [mentions(Holder("node", top), volt, "Optik")]) == 1
    copy = await copied(connection, document)
    home = copy.id if named == "merged in the copy" else None
    light = add_concept(sync, home, "Licht")
    physical = add_concept(sync, home, "Volt", qualifier="Physik")
    if named == "renamed":
        await edit_concept(connection, physical, 1, {"label": "Voltzahl", "qualifier": ""})
        light = physical
    else:
        merge(sync, physical, light, uuid.uuid4())
    if named in ("merged both", "another's"):
        merge(sync, add_concept(sync, None, "Volt"), light, uuid.uuid4())
    if named == "another's":  # its homonym says nothing to this document
        other = add_document(sync, add_conversion(sync, b"\x02" * 32))
        merge(sync, add_concept(sync, other, "Volt", qualifier="Chemie"), add_concept(sync, None, "Ohm"),
              uuid.uuid4())  # fmt: skip
    if named == "two ends":
        merge(sync, add_concept(sync, None, "Volt"), add_concept(sync, None, "Ohm"), uuid.uuid4())

    await adopt_interpretation(connection, copy.id)

    (link,) = (await interpretation_of(connection, copy.id, SERVICE)).links
    assert (link.concept_id == light) == leads
    if not leads:
        name = str(("de", "volt", qualifier))
        assert (await named_concepts(connection, copy.id))[link.concept_id][1] == name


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
                if there[0]["review_status_iri"] == REJECTED:
                    return None
                last = await end(there[0]["id"])
                return last if await rows("id = %s AND home_document_id IS NULL", last) else None
        return None

    async def led(row: dict[str, Any]) -> uuid.UUID | None:
        """Where the label leads by a merge or as a former one, if to one concept alone. One without a
        qualifier does not lead by a homonym that has one, but this must not lead elsewhere, if it is
        everyone's or the copy's."""
        of = (row["concept_class"], row["language"], row["label_key"])
        called = await rows("concept_class = %s AND language = %s AND label_key = %s", *of)
        starts = [
            (each, False)
            for each in called
            if (each["home_document_id"] is None or each["merged_into_id"] is not None)
            and (
                row["qualifier"] == each["qualifier"]
                or (not row["qualifier"] and each["home_document_id"] in (None, copy))
            )
        ]
        if not row["qualifier"]:
            former = await rows(
                "concept_class = %s AND id IN (SELECT concept_id FROM concept_label"
                " WHERE language = %s AND label_key = %s AND role = 'hidden')",
                *of,
            )
            starts += [(each, True) for each in former]
        ends: dict[uuid.UUID, bool] = {}
        for start, renamed in starts:
            at = start
            while at["merged_into_id"] is not None and at["review_status_iri"] != REJECTED:
                (at,) = await rows("id = %s", at["merged_into_id"])
            home = at["home_document_id"]
            if at["merged_into_id"] is None and (home is None or (renamed and home == copy)):
                ends[at["id"]] = (
                    ends.get(at["id"], False)
                    or renamed
                    or (at is not start and start["qualifier"] == row["qualifier"])
                )
        return next(iter(ends)) if len(ends) == 1 and all(ends.values()) else None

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
        if (into := await led(content)) is not None:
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
        to = await led(row) if content is None and status != REJECTED else None
        if to is not None and row["qualifier"]:
            return to
        # one rejected, or with a qualifier, is no label to propose: it is made by another, and named after
        plain = content is None and status != REJECTED and not row["qualifier"]
        label = row["pref_label"] if plain else f"{row['pref_label']} {uuid.uuid4()}"
        new = NewConcept(row["concept_class"], label, row["origin_iri"], row["method_iri"],
                         operator_iri=row["operator_iri"], content_concept_id=content)  # fmt: skip
        made = await propose(connection, copy, new)
        assert to is None or made == to
        if to is not None:
            return to
        relabelled.append((made, row["id"]))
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
            return bool(await confirmed(row)) or await led(row) is not None
        (content,) = await rows("id = %s", await end(row["content_concept_id"]))
        names = {await content_of(row)}
        if content["home_document_id"] is not None:
            to = await led(content)
            ends = {to} if to else {await end(each) for each in await confirmed(content)}
            names |= ends if len(ends) == 1 else set()
        same = await rows("home_document_id IS NULL AND operator_iri = %s", row["operator_iri"])
        return any([await end(each["content_concept_id"]) in names for each in same])

    relabelled: list[tuple[uuid.UUID, uuid.UUID]] = []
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
    found = {each: await named(proposals[last]) if last in proposals else last for each, last in ends.items()}
    for new, old in relabelled:  # last: in the source they stood beside each other
        await connection.execute(
            "INSERT INTO concept_label (concept_id, label, language, label_key, role)"
            " SELECT %s, label, language, label_key, role FROM concept_label WHERE concept_id = %s",
            (new, old),
        )
    return found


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
        for concept in contents:
            if dice.random() < 0.2:
                former = dice.choice(LABELS)
                sync.execute(
                    "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, %s, %s, %s)",
                    (concept, former, former.casefold(), dice.choice(("hidden", "hidden", "ambiguous"))),
                )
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
        each = (await interpretation_of(connection, revision.id, SERVICE)).decompositions
        links = [
            NewLink(Holder("decomposition", held.id), "expresses" if of == "competency" else "mentions",
                    concept, str(held.text_hash), MODEL, CV + "meth_llmChoice")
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
                for each in (await interpretation_of(connection, copy.id, SERVICE)).decompositions
                for link in each.links
            ]  # fmt: skip
            return sorted(named.values()), sorted(links)

    at_once = await adopted()
    assert at_once[1]
    monkeypatch.setattr("app.db.interpretation_copy.own_concepts", one_by_one)
    assert at_once == await adopted()
