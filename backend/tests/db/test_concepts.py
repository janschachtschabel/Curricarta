"""Concepts proposed, followed to what they merged into and found by their labels (app/db/concepts.py; plan
M3b B1): one row a label and document however many propose it, and no other document's proposals."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from decimal import Decimal

import psycopg
import pytest
from psycopg import errors

from app.db.concepts import End, NewConcept, by_label, canonical, led_to, propose
from app.db.migrate import migrate
from app.domain.concepts import label_key
from tests.db.concept_rows import OP, add_competency, add_concept, confirm, merge, seed_concept_vocabulary
from tests.db.l1 import CV, add_conversion, add_document, add_run
from tests.db.test_nodes import waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

CURRENT = NewConcept(
    concept_class="content",
    label="Die Stromstärke",
    granularity=CV + "gran_concept",
    origin=CV + "orig_model",
    method=CV + "meth_llmChoice",
    confidence=Decimal("0.5"),
)


@pytest.fixture
def sync(database_url: str) -> psycopg.Connection:
    migrate(database_url)
    opened = psycopg.connect(database_url, autocommit=True)
    seed_concept_vocabulary(opened)
    return opened


@pytest.fixture
async def connection(sync: psycopg.Connection, database_url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    with sync:
        async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as opened:
            yield opened


@pytest.fixture
def document(sync: psycopg.Connection) -> uuid.UUID:
    return add_document(sync, add_conversion(sync))


@pytest.fixture
def other(sync: psycopg.Connection) -> uuid.UUID:
    return add_document(sync, add_conversion(sync, b"\x02" * 32))


def label(sync: psycopg.Connection, concept: uuid.UUID, text: str, role: str, language: str = "de") -> None:
    sync.execute(
        "INSERT INTO concept_label (concept_id, label, language, label_key, role)"
        " VALUES (%s, %s, %s, %s, %s)",
        (concept, text, language, label_key(text), role),
    )


async def test_a_proposal_says_what_was_proposed(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    run = add_run(sync, document)

    made = await propose(connection, document, replace(CURRENT, run_id=run))

    (row,) = (await by_label(connection, document, ["stromstärke"]))["stromstärke"]
    assert (row.id, row.concept_class, row.label, row.language) == (made, "content", "Die Stromstärke", "de")
    assert (row.granularity, row.origin, row.method) == (CURRENT.granularity, CURRENT.origin, CURRENT.method)
    assert (row.review_status, row.confidence, row.revision) == (CV + "rev_proposed", Decimal("0.5"), 1)
    assert (row.home_document_id, row.iri, row.merged_into_id) == (document, None, None)
    assert sync.execute("SELECT run_id FROM concept").fetchone() == (run,)


async def test_a_label_proposed_again_is_the_document_s_row(
    connection: psycopg.AsyncConnection, document: uuid.UUID, other: uuid.UUID
) -> None:
    made = await propose(connection, document, CURRENT)

    assert await propose(connection, document, replace(CURRENT, label="STROMSTÄRKE")) == made
    assert await propose(connection, other, CURRENT) != made
    assert await propose(connection, document, replace(CURRENT, language="en")) != made
    area = replace(CURRENT, concept_class="area", granularity=None)
    assert await propose(connection, document, area) != made


async def test_a_competency_is_proposed_by_its_parts(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    content = await propose(connection, document, CURRENT)
    competency = applying(content)

    made = await propose(connection, document, competency)

    # its content renamed by an editor, the competency is the same
    assert await propose(connection, document, replace(competency, label="Strom anwenden")) == made
    assert await propose(connection, document, replace(competency, operator_iri=OP + "beschreiben")) != made
    # nor does its label stand in the way of a content of that name
    assert await propose(connection, document, replace(CURRENT, label="Stromstärke anwenden")) != made
    assert sync.execute("SELECT count(*) FROM entity WHERE kind = 'concept'").fetchone() == (4,)


def applying(content: uuid.UUID) -> NewConcept:
    return NewConcept(
        concept_class="competency",
        label="Stromstärke anwenden",
        operator_iri=OP + "anwenden",
        content_concept_id=content,
        origin=CV + "orig_rule",
        rule_id="n1.competency",
        method=CV + "meth_pattern",
    )


@pytest.mark.parametrize("standing", ["rejected", "proposed", "merged"])
async def test_a_competency_whose_content_was_merged_is_not_made_again(
    sync: psycopg.Connection,
    connection: psycopg.AsyncConnection,
    document: uuid.UUID,
    other: uuid.UUID,
    standing: str,
) -> None:
    general, own = add_concept(sync, document), add_concept(sync, other)
    competency = add_competency(sync, other, own)
    confirm(sync, general)
    merge(sync, own, general, uuid.uuid4())
    if standing == "rejected":
        sync.execute(
            "UPDATE concept SET review_status_iri = %s WHERE id = %s", (CV + "rev_rejected", competency)
        )
    if standing == "merged":
        merge(sync, competency, add_competency(sync, None, general), uuid.uuid4())

    assert await propose(connection, other, applying(general)) == competency
    assert await propose(connection, other, applying(own)) == competency
    assert await propose(connection, document, applying(general)) != competency
    assert await propose(connection, other, applying(add_concept(sync, None, "Spannung"))) != competency


async def test_of_competencies_that_became_one_the_editors_word_goes_first(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    contents = [add_concept(sync, document, name) for name in ("A", "B", "C", "D")]
    first, second, merged, rejected = (add_competency(sync, document, content) for content in contents)
    for content in contents[1:]:
        merge(sync, content, contents[0], uuid.uuid4())
    merge(sync, merged, second, uuid.uuid4())
    sync.execute("UPDATE concept SET review_status_iri = %s WHERE id = %s", (CV + "rev_rejected", rejected))

    found = []
    for gone in (rejected, merged, None):
        found.append(await propose(connection, document, applying(contents[0])))
        if gone is not None:
            sync.execute("DELETE FROM concept WHERE id = %s", (gone,))

    assert found == [rejected, merged, min(first, second)]


async def test_two_replicas_proposing_a_competency_by_two_names_of_its_content_keep_one_row(
    database_url: str, sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    general, own = add_concept(sync, None), add_concept(sync, document)
    merge(sync, own, general, uuid.uuid4())
    async with (
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as second,
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as watcher,
    ):
        async with connection.transaction():
            made = await propose(connection, document, applying(own))
            waiting = asyncio.create_task(propose(second, document, applying(general)))
            await waiting_for_a_lock(watcher, second.info.backend_pid)
        assert await waiting == made


async def test_a_rejected_proposal_is_not_made_again(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    made = await propose(connection, document, CURRENT)
    sync.execute("UPDATE concept SET review_status_iri = %s", (CV + "rev_rejected",))

    assert await propose(connection, document, CURRENT) == made

    (row,) = (await by_label(connection, document, ["stromstärke"]))["stromstärke"]
    assert row.review_status == CV + "rev_rejected"


# the last: 500 signs whose key, each folded to two letters, is too long for an index
@pytest.mark.parametrize("unkeepable", ["\u2013", "Strom\x00", "Strom\ud800", "x" * 501, "\u1f80" * 500])
async def test_a_label_the_table_does_not_keep_is_a_value_error(
    connection: psycopg.AsyncConnection, document: uuid.UUID, unkeepable: str
) -> None:
    with pytest.raises(ValueError, match=r"label|text"):
        await propose(connection, document, replace(CURRENT, label=unkeepable))


async def test_two_replicas_proposing_one_label_keep_one_row(
    database_url: str, sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    async with (
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as second,
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as watcher,
    ):
        async with connection.transaction():
            made = await propose(connection, document, CURRENT)
            waiting = asyncio.create_task(propose(second, document, CURRENT))
            await waiting_for_a_lock(watcher, second.info.backend_pid)
        assert await waiting == made

    assert sync.execute("SELECT count(*) FROM concept").fetchone() == (1,)
    # nor did the second leave an entity without its concept: nothing would ever take it away
    assert sync.execute("SELECT count(*) FROM entity WHERE kind = 'concept'").fetchone() == (1,)


async def test_a_proposal_whose_rival_came_to_nothing_is_made(
    database_url: str, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    async with (
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as second,
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as watcher,
    ):
        async with connection.transaction(force_rollback=True):
            gone = await propose(connection, document, CURRENT)
            waiting = asyncio.create_task(propose(second, document, CURRENT))
            await waiting_for_a_lock(watcher, second.info.backend_pid)
        made = await waiting

    assert made != gone
    assert await canonical(connection, [made]) == {made: made}


async def test_a_proposal_confirmed_while_another_proposes_it_leaves_the_document_a_new_one(
    database_url: str, sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    # the document's row of the key became everyone's: what the second made is a proposal of its own
    async with (
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as second,
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as watcher,
    ):
        async with connection.transaction():
            first = await propose(connection, document, CURRENT)
            waiting = asyncio.create_task(propose(second, document, CURRENT))
            await waiting_for_a_lock(watcher, second.info.backend_pid)
            await connection.execute(
                "UPDATE concept SET review_status_iri = %s, home_document_id = NULL, iri = %s WHERE id = %s",
                (CV + "rev_confirmed", "https://example.org/concept/1", first),
            )
        made = await waiting

    assert made != first


@pytest.mark.parametrize(
    ("query", "constraint"),
    [
        (
            "INSERT INTO concept_broader (concept_id, broader_id) VALUES (%s, %s)",
            "concept_broader_without_ring",
        ),
        (
            "UPDATE concept SET merged_into_id = pair.target FROM (VALUES (%s::uuid, %s::uuid))"
            " AS pair (source, target) WHERE id = pair.source",
            "concept_merge_without_ring",
        ),
    ],
    ids=["broader", "merged"],
)
async def test_two_sessions_close_no_ring_between_them(
    database_url: str,
    sync: psycopg.Connection,
    connection: psycopg.AsyncConnection,
    query: str,
    constraint: str,
) -> None:
    a, b = add_concept(sync, None, "A"), add_concept(sync, None, "B")
    async with (
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as second,
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as watcher,
    ):
        async with connection.transaction():
            await connection.execute(query.encode(), (a, b))
            waiting = asyncio.create_task(second.execute(query.encode(), (b, a)))
            await waiting_for_a_lock(watcher, second.info.backend_pid)
        with pytest.raises(errors.CheckViolation) as error:
            await waiting

    assert error.value.diag.constraint_name == constraint


async def test_a_merged_concept_is_followed_to_its_end(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    end, middle = add_concept(sync, None, "Strom"), add_concept(sync, None)
    start, alone = add_concept(sync, document), add_concept(sync, document, "Spannung")
    merge(sync, start, middle, uuid.uuid4())
    merge(sync, middle, end, uuid.uuid4())
    unknown = uuid.uuid4()

    found = await canonical(connection, [start, middle, end, alone, unknown])

    assert found == {start: end, middle: end, end: end, alone: alone}
    assert await canonical(connection, []) == {}


async def test_another_document_s_proposal_is_not_found_by_its_label(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID, other: uuid.UUID
) -> None:
    foreign, own = add_concept(sync, other), add_concept(sync, document)
    label(sync, foreign, "Strom", "alt")

    found = await by_label(connection, document, ["stromstärke", "strom"])

    assert {key: [row.id for row in rows] for key, rows in found.items()} == {
        "stromstärke": [own],
        "strom": [],
    }
    confirm(sync, foreign)
    found = await by_label(connection, document, ["stromstärke", "strom"])
    assert {key: {row.id for row in rows} for key, rows in found.items()} == {
        "stromstärke": {own, foreign},
        "strom": {foreign},
    }


async def test_another_document_s_merged_proposal_leads_by_its_label_to_what_is_confirmed(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID, other: uuid.UUID
) -> None:
    survivor, between = add_concept(sync, None, "Resistanz"), add_concept(sync, None, "Hemmung")
    foreign, hidden = add_concept(sync, other, "Widerstand"), add_concept(sync, other, "Leitwert")
    label(sync, foreign, "Ohmzahl", "alt")
    label(sync, survivor, "Ohmzahl", "alt")
    merge(sync, foreign, between, uuid.uuid4())
    merge(sync, between, survivor, uuid.uuid4())
    # into a proposal of its own document: nobody else's
    merge(sync, hidden, add_concept(sync, other, "Leitfähigkeit"), uuid.uuid4())

    async def named() -> dict[str, list[tuple[uuid.UUID, str]]]:
        found = await by_label(connection, document, ["widerstand", "ohmzahl", "leitwert"])
        return {key: [(row.id, row.label) for row in rows] for key, rows in found.items()}

    # the other document's row itself is not shown, and the survivor once
    end = [(survivor, "Resistanz")]
    assert await named() == {"widerstand": end, "ohmzahl": end, "leitwert": []}
    merge(sync, foreign, None)
    assert await named() == {"widerstand": [], "ohmzahl": end, "leitwert": []}


@pytest.mark.parametrize("whose", ["own", "another's", "everyone's"])
async def test_a_label_merged_away_is_not_proposed_again(
    sync: psycopg.Connection,
    connection: psycopg.AsyncConnection,
    document: uuid.UUID,
    other: uuid.UUID,
    whose: str,
) -> None:
    survivor = add_concept(sync, None, "Resistanz")
    merged = add_concept(sync, {"own": document, "another's": other}.get(whose), "Widerstand")
    merge(sync, merged, survivor, uuid.uuid4())
    before = sync.execute("SELECT count(*) FROM concept").fetchone()
    resistance = replace(CURRENT, label="Der Widerstand")

    assert await propose(connection, document, resistance) == survivor

    assert sync.execute("SELECT count(*) FROM concept").fetchone() == before
    # of the same class and language alone
    assert await propose(connection, document, replace(resistance, language="en")) != survivor
    area = replace(resistance, concept_class="area", granularity=None)
    assert await propose(connection, document, area) != survivor


@pytest.mark.parametrize("whose", ["own", "another's", "everyone's"])
async def test_a_homonym_merged_away_does_not_take_the_bare_label_along(
    sync: psycopg.Connection,
    connection: psycopg.AsyncConnection,
    document: uuid.UUID,
    other: uuid.UUID,
    whose: str,
) -> None:
    river, resistance = add_concept(sync, None, "Großer Fluss"), add_concept(sync, None, "Resistanz")
    home = {"own": document, "another's": other}.get(whose)
    homonym = add_concept(sync, home, "Strom", qualifier="Fluss")
    merge(sync, homonym, river, uuid.uuid4())

    found = await by_label(connection, document, ["strom"])
    made = await propose(connection, document, replace(CURRENT, label="Strom"))

    # shown as it stands, with its qualifier, but for another document's
    assert [row.id for row in found["strom"]] == ([] if whose == "another's" else [homonym])
    assert made != river
    # where the bare label was merged away too, the homonym that is seen leaves it open what is meant
    sync.execute("DELETE FROM concept WHERE id = %s", (made,))
    merge(sync, add_concept(sync, None, "Strom"), resistance, uuid.uuid4())
    again = await propose(connection, document, replace(CURRENT, label="Strom"))
    assert (again == resistance) == (whose == "another's")


@pytest.mark.parametrize("whose", ["own", "another's"])
async def test_a_label_rejected_and_merged_leads_nowhere(
    sync: psycopg.Connection,
    connection: psycopg.AsyncConnection,
    document: uuid.UUID,
    other: uuid.UUID,
    whose: str,
) -> None:
    survivor = add_concept(sync, None, "Resistanz")
    home = document if whose == "own" else other
    refused = add_concept(sync, home, "Widerstand", review_status_iri=CV + "rev_rejected")
    merge(sync, refused, survivor, uuid.uuid4())

    found = await by_label(connection, document, ["widerstand"])
    made = await propose(connection, document, replace(CURRENT, label="Widerstand"))

    # the document's own is told as it stands, another's not at all
    assert [row.id for row in found["widerstand"]] == ([refused] if whose == "own" else [])
    assert (made == refused) == (whose == "own")
    assert made != survivor


@pytest.mark.parametrize("why", ["its end is unconfirmed", "two ends", "a confirmed concept has the label"])
async def test_a_label_merged_away_that_leads_to_no_one_concept_is_proposed(
    sync: psycopg.Connection,
    connection: psycopg.AsyncConnection,
    document: uuid.UUID,
    other: uuid.UUID,
    why: str,
) -> None:
    end = add_concept(sync, other if why == "its end is unconfirmed" else None, "Resistanz")
    merge(sync, add_concept(sync, other, "Widerstand"), end, uuid.uuid4())
    if why == "two ends":
        merge(sync, add_concept(sync, None, "Widerstand"), add_concept(sync, None, "Abwehr"), uuid.uuid4())
    if why == "a confirmed concept has the label":
        add_concept(sync, None, "Widerstand")

    made = await propose(connection, document, replace(CURRENT, label="Widerstand"))

    home = sync.execute("SELECT home_document_id FROM concept WHERE id = %s", (made,)).fetchone()
    assert home == (document,)


async def test_a_concept_is_found_by_what_names_it_alone(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    concept = add_concept(sync, None)
    roles = {
        "Strom": "alt",
        "Stromstaerke": "hidden",
        "Fluss": "ambiguous",
        "Ampere": "context",
        "Meer": "counter",
    }
    for text, role in roles.items():
        label(sync, concept, text, role)
    label(sync, concept, "stromstärke", "hidden")  # by two labels it is found once
    label(sync, concept, "current", "alt", "en")
    keys = [label_key(text) for text in (*roles, "Stromstärke", "current")]

    found = await by_label(connection, document, keys)
    english = await by_label(connection, document, ["current", "strom"], "en")

    assert {key for key, rows in found.items() if rows} == {"strom", "stromstaerke", "stromstärke"}
    assert [row.id for row in found["stromstärke"]] == [concept]
    assert {key: len(rows) for key, rows in english.items()} == {"current": 1, "strom": 0}


async def test_a_competency_found_by_its_label_says_its_parts(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    content = add_concept(sync, None)
    add_competency(sync, None, content, label_key="stromstärke anwenden")

    (row,) = (await by_label(connection, document, ["stromstärke anwenden"]))["stromstärke anwenden"]

    assert (row.concept_class, row.operator_iri, row.content_concept_id) == (
        "competency",
        OP + "anwenden",
        content,
    )


async def test_an_own_label_merged_into_a_rejected_concept_stops_there(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, document: uuid.UUID
) -> None:
    end, start = add_concept(sync, None, "Strom"), add_concept(sync, document)
    refused = add_concept(sync, document, "Ampere", review_status_iri=CV + "rev_rejected")
    merge(sync, start, refused, uuid.uuid4())
    merge(sync, refused, end, uuid.uuid4())

    assert await propose(connection, document, CURRENT) == refused
    assert await led_to(connection, [start, refused, end, uuid.uuid4()]) == {
        start: End(refused, True), refused: End(refused, True), end: End(end, False),
    }  # fmt: skip
