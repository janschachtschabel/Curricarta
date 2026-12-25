"""An entry of Wikidata or the GND found by the beginning of its name, as an editor types it
(app/db/authority_search.py, entries_like; plan M3c C2) - and by nobody else. Every entry is invented."""

import psycopg
import pytest

from app.db import authority_search
from app.db.authority_search import entries_like, titled
from tests.db.test_authority_search import ITEMS, connection, entry, ids, labels, led_by, load, skill

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection"]  # the fixture, shared


async def test_the_beginning_of_a_name_finds_it_the_shortest_first(
    connection: psycopg.AsyncConnection,
) -> None:
    await load(
        connection, "wikidata",
        entry(ITEMS[1], "Schimmerlampenschirm"), entry(ITEMS[2], "Schimmerlampe"),
        entry(ITEMS[3], "Schimmer (Film)"), entry(ITEMS[4], "Schimmer"), entry(ITEMS[5], "Alter Schimmer"),
        entry(ITEMS[6], "Schimmerlampen"), entry(ITEMS[7], "Der Schimmerling"),
    )  # fmt: skip

    # the exact ones as before, then by length, an article left out as in every key
    whole = [ITEMS[4], ITEMS[3]]
    longer = [ITEMS[7], ITEMS[2], ITEMS[6], ITEMS[1]]
    assert ids(await entries_like(connection, "wikidata", "Schimmer")) == whole + longer
    assert ids(await entries_like(connection, "wikidata", "Schimmer", limit=3)) == [*whole, ITEMS[7]]
    assert ids(await entries_like(connection, "wikidata", "der schimmerl")) == longer
    assert ids(await entries_like(connection, "wikidata", "Schimmer (Fi")) == [ITEMS[3]]
    assert ids(await entries_like(connection, "wikidata", "lampe")) == []


async def test_a_name_is_searched_by_three_signs_and_more(connection: psycopg.AsyncConnection) -> None:
    await load(connection, "gnd", entry("900000001", "Folge", kind="subject"))

    found = [await entries_like(connection, "gnd", words) for words in ("Fo", "die Fo", "Fol", "die Fol")]

    assert [labels(each) for each in found] == [[], [], ["Folge"], ["Folge"]]


async def test_an_entry_of_many_such_names_is_found_once(connection: psycopg.AsyncConnection) -> None:
    await load(
        connection, "gnd",
        entry("900000001", "Aufreihung", "Folgenreihe", "Folgen", "Folgende", kind="subject"),
        entry("900000002", "Folgern", "Folgerung", kind="subject"),
        entry("900000003", "Folgenau", kind="place"),
    )  # fmt: skip

    # placed by the shortest of them
    assert ids(await entries_like(connection, "gnd", "Folg")) == ["900000001", "900000002", "900000003"]
    assert ids(await entries_like(connection, "gnd", "Folg", kind="place", limit=1)) == ["900000003"]
    assert ids(await entries_like(connection, "gnd", "Folg", limit=2)) == ["900000001", "900000002"]


async def test_names_of_a_kind_are_found_behind_any_number_of_another(
    connection: psycopg.AsyncConnection,
) -> None:
    places = (entry(f"9{n:08}", f"Folge {n:03}", kind="place") for n in range(300))
    await load(connection, "gnd", *places, entry("800000000", "Folge der Reihen", kind="subject"))

    assert ids(await entries_like(connection, "gnd", "Folg", kind="subject")) == ["800000000"]


@pytest.mark.parametrize("sign", ["%", "_", "\\"])
async def test_signs_of_a_pattern_are_plain_signs(connection: psycopg.AsyncConnection, sign: str) -> None:
    await load(
        connection, "wikidata", entry(ITEMS[1], f"Teil{sign}Ganzes"), entry(ITEMS[2], "Teilbares Ganzes")
    )  # fmt: skip

    assert ids(await entries_like(connection, "wikidata", f"teil{sign}g")) == [ITEMS[1]]
    assert ids(await entries_like(connection, "wikidata", f"{sign}eil")) == []


async def test_a_name_goes_on_with_any_sign(connection: psycopg.AsyncConnection) -> None:
    # whatever order the server's locale has them in
    going_on = [" 1", "-x", "ß", "z", "ž", "ω", "я", "ש", "一", "龥", "龥x", "한", "😀", "'s"]
    named = {f"Q9{n:08}": f"Folg{sign}" for n, sign in enumerate(going_on)}
    await load(connection, "wikidata", *(entry(id, label) for id, label in named.items()))

    found = await entries_like(connection, "wikidata", "Folg")

    assert {each.id: each.label for each in found} == named


async def test_the_rules_find_whole_names_alone(connection: psycopg.AsyncConnection) -> None:
    for source in ("wikidata", "gnd"):
        kind = "item" if source == "wikidata" else "subject"
        await load(connection, source, entry(ITEMS[1], "Folgen", kind=kind))

        assert ids(await entries_like(connection, source, "Folge")) == [ITEMS[1]]
        assert await titled(connection, source, ["folge"]) == {"folge": []}


async def test_esco_is_searched_by_words_as_before(connection: psycopg.AsyncConnection) -> None:
    await load(connection, "esco", skill(1, "Magnetisieren"))

    assert await entries_like(connection, "esco", "Mag") == []


async def test_a_beginning_is_led_by_the_index_of_the_names(connection: psycopg.AsyncConnection) -> None:
    many = [f"{number * 7919 % 100_003:x} {number * 104_729 % 1_000_003:x}" for number in range(6000)]
    await load(connection, "wikidata", *(entry(f"Q9{n:08}", label) for n, label in enumerate(many)))

    # before the server has counted the rows, as after a swap, and after
    for _ in range(2):
        for kinds in (None, ["item"]):
            read = await led_by(connection, authority_search.phrased("wikidata", "abc", kinds, 20))
            assert {"authority_label_of_base", "authority_label_of_key"} <= read
            assert not {"authority_label", "authority_entry"} & read
        await connection.execute("ANALYZE authority_label, authority_entry")
