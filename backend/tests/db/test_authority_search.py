"""The search in the authority tables (app/db/authority_search.py; plan M3c C2): by key, by the item a record
names, by words - in the active release alone, always in one order. Every entry is invented."""

import json
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import psycopg
import pytest

from app.db import authority_search
from app.db.authority import Entry, Source, replace_release
from app.db.authority_search import LIKENED, Found, entries_like, of_ids, of_items, skills_like, titled
from app.db.migrate import migrate
from tests.db.test_candidate_indexes import scans

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

ITEMS = [f"Q90000000{number}" for number in range(10)]
SIGNS = "& | ! ' :* \\ <-> ( \" %"


@pytest.fixture
async def connection(database_url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    migrate(database_url)
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as opened:
        yield opened


def iri(number: int, kind: str = "skill") -> str:
    return f"http://data.europa.eu/esco/{kind}/00000000-0000-0000-0000-{number:012}"


def entry(id: str, label: str, *alternatives: str, **changes: Any) -> Entry:
    values = {
        "kind": "item", "description": None, "code": None, "same_as": None, "ambiguous": False,
    } | changes  # fmt: skip
    return Entry(id=id, label=label, alternatives=alternatives, **values)


def skill(number: int, label: str, *alternatives: str, **changes: Any) -> Entry:
    return entry(iri(number), label, *alternatives, **({"kind": "skill"} | changes))


async def load(
    connection: psycopg.AsyncConnection, source: Source, *entries: Entry, version: str = "1"
) -> None:
    await replace_release(connection, source, version, date(2026, 12, 1), "0" * 64, entries, ())


def ids(found: list[Found]) -> list[str]:
    assert [each.rank for each in found] == list(range(1, len(found) + 1))
    return [each.id for each in found]


def labels(found: list[Found]) -> list[str]:
    return [each.label for each in found]


async def test_a_word_finds_every_title_whatever_its_qualifier(connection: psycopg.AsyncConnection) -> None:
    await load(
        connection, "wikidata",
        entry(ITEMS[1], "Folge (Mathematik)", ambiguous=True), entry(ITEMS[2], "Folge"),
        entry(ITEMS[3], "Folgen"), entry(ITEMS[4], "Reihe"),
    )  # fmt: skip
    await load(connection, "gnd", entry("900000001", "Folge", kind="subject"))

    found = await titled(connection, "wikidata", ["folge", "nichts", "reihe", "folge"])

    assert {key: ids(entries) for key, entries in found.items()} == {
        "folge": [ITEMS[2], ITEMS[1]], "nichts": [], "reihe": [ITEMS[4]],
    }  # fmt: skip
    assert found["folge"][1] == Found(
        id=ITEMS[1], kind="item", label="Folge (Mathematik)", description=None, code=None, same_as=None,
        ambiguous=True, version="1", rank=2,
    )  # fmt: skip
    assert await titled(connection, "wikidata", []) == {}


async def test_an_entry_of_many_names_of_a_key_is_found_once(connection: psycopg.AsyncConnection) -> None:
    await load(
        connection, "gnd",
        entry("900000001", "Aufeinanderfolge", "Folge", "die Folge", "Folge (Reihe)", kind="subject"),
        entry("900000002", "Folge", "FOLGE", kind="subject", description="Erfunden.", same_as=ITEMS[1]),
    )  # fmt: skip

    found = (await titled(connection, "gnd", ["folge"]))["folge"]

    # by its own name before by a variant
    assert ids(found) == ["900000002", "900000001"]
    assert (found[0].description, found[0].same_as) == ("Erfunden.", ITEMS[1])


async def test_masse_is_not_masze(connection: psycopg.AsyncConnection) -> None:
    await load(connection, "wikidata", entry(ITEMS[1], "Masse"), entry(ITEMS[2], "Maße"))

    found = await titled(connection, "wikidata", ["masse", "maße"])

    assert {key: labels(entries) for key, entries in found.items()} == {"masse": ["Masse"], "maße": ["Maße"]}
    assert labels(await entries_like(connection, "wikidata", "Maße")) == ["Maße"]


async def test_records_are_found_by_their_item(connection: psycopg.AsyncConnection) -> None:
    await load(
        connection, "gnd",
        entry("900000002", "Reihe", kind="subject", same_as=ITEMS[1]),
        entry("900000001", "Folge", kind="subject", same_as=ITEMS[1]),
        entry("900000003", "Liste", kind="place", same_as=ITEMS[2]),
        entry("900000004", "Kette", kind="subject"),
    )  # fmt: skip

    found = await of_items(connection, [ITEMS[1], ITEMS[2], ITEMS[3]])

    assert {item: ids(records) for item, records in found.items()} == {
        ITEMS[1]: ["900000001", "900000002"], ITEMS[2]: ["900000003"], ITEMS[3]: [],
    }  # fmt: skip
    assert await of_items(connection, []) == {}


async def test_an_editor_finds_a_title_by_its_wording_or_id(connection: psycopg.AsyncConnection) -> None:
    await load(
        connection, "wikidata",
        entry(ITEMS[1], "Folge"), entry(ITEMS[2], "Folge (Film)"), entry(ITEMS[3], "Folge (Mathematik)"),
        entry(ITEMS[4], "Zahlenfolge"),
    )  # fmt: skip
    await load(connection, "gnd", entry("90000000X", "Folge", "Reihe", kind="subject"))

    assert ids(await entries_like(connection, "wikidata", " die Folge ")) == ITEMS[1:4]
    # the title typed whole goes first, however many others there are
    assert ids(await entries_like(connection, "wikidata", "Folge (Mathematik)", limit=2)) == [
        ITEMS[3], ITEMS[1]
    ]  # fmt: skip
    assert ids(await entries_like(connection, "wikidata", ITEMS[4].lower())) == [ITEMS[4]]
    assert ids(await entries_like(connection, "gnd", "90000000x")) == ["90000000X"]
    assert ids(await entries_like(connection, "gnd", "Reihe")) == ["90000000X"]
    assert await entries_like(connection, "wikidata", "?!") == []


async def test_an_editor_finds_esco_and_kldb_by_words(connection: psycopg.AsyncConnection) -> None:
    await load(
        connection, "esco",
        skill(1, "Folgen erfinden", "Reihen ausdenken"),
        entry(iri(2, "occupation"), "Erfinder von Folgen", kind="occupation", code="9999"),
    )  # fmt: skip
    await load(connection, "kldb", entry("99999", "Erfundene Berufe", "Folgenerfinder/in", kind="kldb"))

    found = await entries_like(connection, "esco", "Folge")
    assert {each.kind for each in found} == {"skill", "occupation"}
    assert ids(await entries_like(connection, "esco", "Folge", limit=1)) == [found[0].id]
    assert ids(await entries_like(connection, "esco", "Reihe")) == [iri(1)]
    assert ids(await entries_like(connection, "kldb", "erfundener Beruf")) == ["99999"]
    assert await entries_like(connection, "kldb", "Magnet") == []


async def test_an_editor_asks_for_entries_of_a_kind(connection: psycopg.AsyncConnection) -> None:
    groups = (entry(f"isco/{n}", "Folgen erfinden", kind="isco") for n in range(3))
    await load(connection, "esco", *groups, skill(1, "neue Folgen erfinden und ordnen"))
    await load(
        connection,
        "gnd",
        entry("900000001", "Folge", kind="place"),
        entry("900000002", "Folge", kind="subject"),
    )

    # the best fitting are groups, which leave the skill no place
    assert iri(1) not in ids(await entries_like(connection, "esco", "Folgen erfinden", limit=3))
    skills = await entries_like(connection, "esco", "Folgen erfinden", kind="skill", limit=3)
    assert ids(skills) == [iri(1)]
    assert ids(await entries_like(connection, "gnd", "Folge", kind="subject")) == ["900000002"]


async def test_of_an_editor_s_long_text_the_longest_words_are_compared(
    connection: psycopg.AsyncConnection,
) -> None:
    await load(connection, "esco", skill(1, "Magnetisieren"), skill(2, "Zahl"), skill(3, "Kette"))
    # a name written wrong, as only its likeness tells, among words more than are compared
    beside = " ".join(f"unbekanntes{number}" for number in range(LIKENED))
    long, short = f"{beside} Magnetisirren", f"{beside} Zahk Kette"

    assert ids(await entries_like(connection, "esco", long)) == [iri(1)]
    # a short word is found as it is, not by its likeness; the jobs' search compares it still
    assert ids(await entries_like(connection, "esco", short)) == [iri(3)]
    assert set(ids((await skills_like(connection, [short]))[0])) == {iri(2), iri(3)}


async def test_a_skill_is_found_by_an_inflected_word(connection: psycopg.AsyncConnection) -> None:
    await load(
        connection, "esco",
        skill(1, "Schaltung entwerfen"), skill(2, "Schaltungen prüfen", "Stromkreise kontrollieren"),
        skill(3, "Gedichte vortragen"),
        entry(iri(4, "occupation"), "Schaltungen entwerfen", kind="occupation"),
    )  # fmt: skip

    designing, checking, nothing = await skills_like(
        connection, ["Schaltungen entwirft, entwerfen", "einen Stromkreis kontrolliert", ""]
    )

    assert ids(designing) == [iri(1), iri(2)]  # both words before one; an occupation is no skill
    assert ids(checking) == [iri(2)]  # by its other name
    assert nothing == []
    assert await skills_like(connection, []) == []


async def test_a_skill_is_found_by_a_compound_and_by_a_likeness(connection: psycopg.AsyncConnection) -> None:
    await load(connection, "esco", skill(1, "Messung"), skill(2, "Stromstärke"), skill(3, "Optik"))

    compound, misspelt = await skills_like(connection, ["Geschwindigkeitsmessungen", "Stromsterke"])

    assert ids(compound) == [iri(1)]
    assert ids(misspelt) == [iri(2)]


async def test_the_name_the_text_says_most_of_comes_first(connection: psycopg.AsyncConnection) -> None:
    # against the order of their ids
    await load(
        connection, "esco",
        skill(1, "Folgen erfinden und lange Listen in Tabellen pflegen"), skill(2, "Folgen"),
        skill(3, "Folgen erfinden"),
    )  # fmt: skip

    (found,) = await skills_like(connection, ["Folgen erfinden"])

    assert ids(found) == [iri(3), iri(2), iri(1)]


@pytest.mark.parametrize("text", [SIGNS, f"Schaltung {SIGNS} Gedicht", "x'y\\z:*Schaltung&Gedicht"])
async def test_signs_of_a_query_are_words(connection: psycopg.AsyncConnection, text: str) -> None:
    await load(connection, "esco", skill(1, "Schaltung"), skill(2, "Gedicht"), skill(3, "Optik"))
    expected = {iri(1), iri(2)} if "Schaltung" in text else set()

    (found,) = await skills_like(connection, [text])

    assert {each.id for each in found} == expected
    assert {each.id for each in await entries_like(connection, "esco", text)} == expected


async def test_the_same_question_gives_the_same_list(connection: psycopg.AsyncConnection) -> None:
    alike = [skill(number, "Folgen erfinden") for number in (5, 3, 8, 1, 7, 2, 6, 4)]
    await load(connection, "esco", *alike)
    by_id = [iri(number) for number in range(1, 9)]

    for _ in range(2):
        (found,) = await skills_like(connection, ["Folgen erfinden"])
        assert ids(found) == by_id
        assert ids((await titled(connection, "esco", ["folgen erfinden"]))["folgen erfinden"]) == by_id
        await load(connection, "esco", *reversed(alike), version="2")  # laid down in another order
    (first,) = await skills_like(connection, ["Folgen erfinden"], limit=3)
    assert ids(first) == by_id[:3]


async def test_an_inactive_release_is_never_read(connection: psycopg.AsyncConnection) -> None:
    for version in ("1", "2"):
        beside = [skill(2, "Folgen ausdenken")] if version == "1" else []
        await load(connection, "esco", skill(1, "Folgen erfinden"), *beside, version=version)
        gone = [entry("900000002", "Folge", kind="subject", same_as=ITEMS[1])] if version == "1" else []
        await load(
            connection, "gnd", entry("900000001", "Folge", kind="subject", same_as=ITEMS[1]), *gone,
            version=version,
        )  # fmt: skip

    (skills,) = await skills_like(connection, ["Folgen"])
    answers = [
        skills,
        await entries_like(connection, "esco", "Folgen"),
        (await titled(connection, "gnd", ["folge"]))["folge"],
        (await of_items(connection, [ITEMS[1]]))[ITEMS[1]],
        await entries_like(connection, "gnd", "Folge"),
    ]
    assert [[each.version for each in found] for found in answers] == [["2"]] * 5
    assert await entries_like(connection, "gnd", "900000002") == []


async def test_a_source_never_loaded_has_no_entries(connection: psycopg.AsyncConnection) -> None:
    assert await titled(connection, "wikidata", ["folge"]) == {"folge": []}
    assert await of_items(connection, [ITEMS[1]]) == {ITEMS[1]: []}
    assert await skills_like(connection, ["Folge"]) == [[]]
    assert await entries_like(connection, "kldb", "Folge") == []


async def test_the_searches_are_led_by_their_indexes(connection: psycopg.AsyncConnection) -> None:
    many = [f"{number * 7919 % 100_003:x} {number * 104_729 % 1_000_003:x}" for number in range(6000)]
    await load(connection, "wikidata", *(entry(f"Q9{n:08}", label) for n, label in enumerate(many)))
    await load(
        connection, "gnd",
        *(entry(f"9{n:08}", label, kind="subject", same_as=f"Q9{n:08}") for n, label in enumerate(many)),
    )  # fmt: skip
    await load(connection, "esco", *(skill(n, label) for n, label in enumerate(many)))

    # before the server has counted the rows, as after a swap, and after
    for _ in range(2):
        by_key = await led_by(connection, authority_search.keyed("wikidata", many[:200]))
        by_item = await led_by(connection, authority_search.recorded(["Q900000001"]))
        by_words = await led_by(
            connection, authority_search.worded("esco", ["Folgen erfinden"], ["skill"], 40)
        )
        assert "authority_label_of_base" in by_key
        assert "authority_entry_of_item" in by_item
        assert {"authority_label_words", "authority_label_trigrams"} <= by_words
        assert "authority_label" not in by_key | by_words
        assert "authority_entry" not in by_item
        await connection.execute("ANALYZE authority_label, authority_entry")


async def test_each_id_is_looked_up_by_itself(connection: psycopg.AsyncConnection) -> None:
    many = [f"Q{900000000 + number}" for number in range(20_000)]
    await load(connection, "wikidata", *(entry(item, "Folge") for item in many))

    # before the server has counted the rows, as after the first load of all, and after
    for _ in range(2):
        asked = {"source": "wikidata", "ids": many[:20]}
        assert await led_by(connection, (authority_search._BY_ID, asked)) == {
            "authority_source_pkey", "authority_release_id_source_key", "authority_entry_pkey",
        }  # fmt: skip
        assert list(await of_ids(connection, "wikidata", [*many[:20], "Q1"])) == many[:20]
        await connection.execute("ANALYZE authority_entry")


async def led_by(connection: psycopg.AsyncConnection, asked: tuple[str, dict[str, Any]]) -> set[str]:
    """What the query reads: indexes by their names, a table read whole by its own."""
    query, values = asked
    async with psycopg.AsyncClientCursor(connection) as cursor:
        await cursor.execute(f"EXPLAIN (FORMAT JSON) {query}".encode(), values)
        (((explained,),),) = await cursor.fetchall()
    read = set(scans(explained["Plan"]))
    assert read, json.dumps(explained)
    return {name for how, name in read if how != "Bitmap Heap Scan"}
