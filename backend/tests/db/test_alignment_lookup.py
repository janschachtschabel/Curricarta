"""Which confirmed concepts are due to be looked up in a system (app/db/alignment_lookup.py; plan M3c C2)."""

import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

import psycopg
import pytest

from app.db.alignment_lookup import (
    DueSource,
    count_due,
    due_sources,
    gnd_due_again,
    note_lookups,
    outcomes_of,
    still_due,
)
from app.db.migrate import migrate
from app.domain.alignment import System, source_hash, target_iri
from tests.db.alignment_rows import add_alignment, seed_alignment_vocabulary
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import CV, add_conversion, add_document

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

RELEASE, NEXT = uuid.uuid4(), uuid.uuid4()


@pytest.fixture
def sync(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_alignment_vocabulary(opened)
        yield opened


@pytest.fixture
async def connection(sync: psycopg.Connection, database_url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as opened:
        yield opened


def look_up(sync: psycopg.Connection, source: DueSource, system: System = "wikidata") -> None:
    """The source noted as looked up in RELEASE, by what it was read as."""
    sync.execute(
        "INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"
        " VALUES (%s, %s, %s, %s, 'none')",
        (source.id, system, source.source_hash, RELEASE),
    )


def name(sync: psycopg.Connection, concept: uuid.UUID, label: str, role: str, language: str = "de") -> None:
    sync.execute(
        "INSERT INTO concept_label (concept_id, label, label_key, role, language)"
        " VALUES (%s, %s, %s, %s, %s)",
        (concept, label, label.casefold(), role, language),
    )


async def due(
    connection: psycopg.AsyncConnection, system: System = "wikidata", release: uuid.UUID = RELEASE,
    after: uuid.UUID | None = None, limit: int = 100,
) -> list[DueSource]:  # fmt: skip
    return await due_sources(connection, system, release, after=after, limit=limit)


async def test_a_confirmed_concept_is_due_with_all_it_is_called(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    concept = add_concept(sync, None, "Folge", qualifier="Mathematik")
    for label, role in (("Reihe", "alt"), ("Kette", "alt"), ("Volge", "hidden"), ("Serie", "ambiguous")):
        name(sync, concept, label, role)
    name(sync, concept, "sequence", "alt", "en")  # the entries' names are German

    assert await due(connection) == [
        DueSource(
            concept, "content", "Folge", "Mathematik", ("Kette", "Reihe"), source_hash("Folge", "Mathematik")
        )
    ]


async def test_only_confirmed_concepts_of_the_system_s_class_are_due(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    content = add_concept(sync, None, "Folge")
    competency = add_competency(sync, None, content)
    add_concept(sync, None, "Analysis", concept_class="area")
    add_concept(sync, add_document(sync, add_conversion(sync)), "Reihe")
    add_concept(sync, None, "sequence", language="en")  # the entries' names are German
    merge(sync, add_concept(sync, None, "Abfolge"), content, uuid.uuid4())

    found = {
        system: [each.id for each in await due(connection, system)] for system in ("wikidata", "gnd", "esco")
    }

    assert found == {"wikidata": [content], "gnd": [content], "esco": [competency]}
    look_up(sync, (await due(connection))[0])
    counts = [await count_due(connection, system, RELEASE) for system in ("wikidata", "gnd", "esco")]
    assert (counts, await count_due(connection, "wikidata", NEXT)) == ([0, 1, 1], 1)


async def test_a_concept_looked_up_is_not_due_there(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    add_concept(sync, None, "Folge")
    (source,) = await due(connection)

    look_up(sync, source)

    assert await due(connection) == []
    assert await due(connection, "gnd") == [source]


async def test_a_new_release_makes_every_concept_due(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    for label in ("Folge", "Reihe"):
        add_concept(sync, None, label)
    sources = await due(connection)
    for source in sources:
        look_up(sync, source)

    assert await due(connection, release=NEXT) == sources


@pytest.mark.parametrize("change", ["pref_label = 'Reihe', label_key = 'reihe'", "qualifier = 'Mathematik'"])
async def test_a_renamed_concept_is_due(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, change: str
) -> None:
    concept = add_concept(sync, None, "Folge")
    look_up(sync, (await due(connection))[0])

    sync.execute(f"UPDATE concept SET {change} WHERE id = %s".encode(), (concept,))  # noqa: S608 - fixed

    assert [each.id for each in await due(connection)] == [concept]


async def test_the_due_are_read_in_pages(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    concepts = sorted(add_concept(sync, None, f"Folge {number}") for number in range(5))
    # the first lies last in the table, and no plan gives the order by chance
    sync.execute("UPDATE concept SET revision = 2 WHERE id = %s", (concepts[0],))
    for way in ("indexscan", "bitmapscan", "mergejoin"):
        await connection.execute(f"SET enable_{way} = off".encode())

    first = await due(connection, limit=2)
    rest = await due(connection, after=first[-1].id)

    assert [each.id for each in [*first, *rest]] == concepts


@pytest.mark.parametrize(
    ("label", "qualifier"),
    [
        ("Folge", ""),
        ("Maße \\ 'x' (Länge)", "Größe & Zahl"),
        ("U\N{COMBINING DIAERESIS}bung\t\N{GRINNING FACE}", ""),
    ],
    ids=["plain", "signs", "beyond"],
)
async def test_the_hash_is_one_in_sql_and_python(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, label: str, qualifier: str
) -> None:
    add_concept(sync, None, label, qualifier=qualifier)

    (source,) = await due(connection)

    assert source.source_hash == source_hash(label, qualifier)


async def test_a_look_up_keeps_what_the_model_was_asked_while_the_label_is_the_same(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    concept = add_concept(sync, None, "Folge")
    (source,) = await due(connection)
    await note_lookups(connection, "wikidata", RELEASE, [(source, "open")])
    sync.execute("UPDATE alignment_lookup SET asked_model = 'modell', asked_prompt = 'n2/1'")
    noted = "SELECT release_id, outcome, asked_model, asked_prompt FROM alignment_lookup"

    await note_lookups(connection, "wikidata", NEXT, [(source, "linked")])
    assert sync.execute(noted).fetchall() == [(NEXT, "linked", "modell", "n2/1")]
    assert await due(connection, release=NEXT) == []
    assert await outcomes_of(connection, "wikidata", [concept, uuid.uuid4()]) == {concept: "linked"}
    assert await outcomes_of(connection, "gnd", [concept]) == {}

    sync.execute("UPDATE concept SET pref_label = 'Reihe', label_key = 'reihe'")
    await note_lookups(connection, "wikidata", NEXT, [((await due(connection, release=NEXT))[0], "none")])
    assert sync.execute(noted).fetchall() == [(NEXT, "none", None, None)]


@pytest.mark.parametrize("change", ["none", "renamed", "merged", "alternative", "looked up", "another"])
async def test_still_due_is_what_is_as_it_was_read(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, change: str
) -> None:
    concept, other = add_concept(sync, None, "Folge"), add_concept(sync, None, "Reihe")
    read = {each.id: each for each in await due(connection)}
    if change == "renamed":
        sync.execute("UPDATE concept SET qualifier = 'Mathematik' WHERE id = %s", (concept,))
    elif change == "merged":
        merge(sync, concept, other, uuid.uuid4())
    elif change == "alternative":
        name(sync, concept, "Kette", "alt")
    elif change == "looked up":
        look_up(sync, read[concept])

    asked = [other if change == "another" else concept]

    assert (read[concept] in await still_due(connection, "wikidata", RELEASE, asked)) == (change == "none")


async def test_the_gnd_is_due_again_without_what_nobody_decided_on(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    concept, other = add_concept(sync, None, "Folge"), add_concept(sync, None, "Reihe")
    for source in await due(connection):
        look_up(sync, source)
        look_up(sync, source, "gnd")
    by_rule: dict[str, Any] = {"system": "gnd", "origin_iri": CV + "orig_rule", "rule_id": "n2.item"}
    gone = add_alignment(sync, concept, target_iri=target_iri("gnd", "900000001"), **by_rule)
    kept = {
        add_alignment(sync, concept, target_iri=target_iri("gnd", f"90000000{number}"), **columns)
        for number, columns in enumerate(
            [
                by_rule | {"review_status_iri": CV + "rev_confirmed", "revision": 2},
                by_rule | {"review_status_iri": CV + "rev_rejected", "revision": 2},
                by_rule | {"revision": 3},  # a decision taken back
                {"system": "gnd"},  # the model's
            ],
            start=2,
        )
    }
    kept.add(add_alignment(sync, concept, **(by_rule | {"system": "wikidata"})))
    kept.add(add_alignment(sync, other, target_iri=target_iri("gnd", "900000001"), **by_rule))

    await gnd_due_again(connection, [concept])

    left = {row[0] for row in sync.execute("SELECT id FROM alignment")}
    assert (left, gone in left) == (kept, False)
    assert [each.id for each in await due(connection, "gnd")] == [concept]
    assert await due(connection) == []
