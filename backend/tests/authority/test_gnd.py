"""The subject headings and places of the GND, read from its Turtle dumps (plan M3c B2). Every record here is
invented."""

import gzip
import logging
from pathlib import Path

import psycopg
import pytest

from app.authority import dump_lines
from app.authority.files import DumpUnreadable
from app.authority.gnd import read_gnd
from app.db.authority import Entry, replace_release
from app.db.migrate import migrate
from tests.authority.dumps import PLACES, SUBJECTS, about, dump, gnd, preferred, record

ONE = "9000000-1"
ITEM = "<http://www.wikidata.org/entity/Q900000001>"
ELSEWHERE = "<http://example.org/9000000-1>"


def subject(label: str, *alternatives: str, number: str = ONE, same_as: str | None = None) -> Entry:
    return Entry(number, "subject", label, None, None, same_as, False, alternatives)


def subjects(folder: Path, text: str) -> list[Entry]:
    return [each for each in read_gnd(folder, gnd(folder, text)) if each.kind == "subject"]


def test_a_gnd_record_carries_its_item_and_variants(tmp_path: Path) -> None:
    text = record(
        ONE,
        f"owl:sameAs {ELSEWHERE} , {ITEM}",
        preferred("Erfundenes"),
        'gndo:variantNameForTheSubjectHeading "Ausgedachtes, frei" , "\\"Er\\u0066undenes\\"; so"@de',
        'gndo:definition "kein Name"',
    )

    assert list(read_gnd(tmp_path, gnd(tmp_path, text))) == [
        subject("Erfundenes", "Ausgedachtes, frei", '"Erfundenes"; so', same_as="Q900000001"),
        Entry("9999999-9", "place", "Erfundenort", None, None, None, False, ()),
    ]


def test_angle_brackets_become_a_qualifier(tmp_path: Path) -> None:
    text = record(
        ONE, preferred("Wort <Erfindung>"), 'gndo:variantNameForTheSubjectHeading "Wörter <A, B>" , "a < b"'
    )

    assert subjects(tmp_path, text) == [subject("Wort (Erfindung)", "Wörter (A, B)", "a < b")]


def test_a_name_is_composed_and_without_the_marks_of_sorting(tmp_path: Path) -> None:
    # as the GND writes them: an umlaut in two signs, and U+0098, U+009C around what sorting passes by
    text = record(
        ONE,
        preferred("Wo\u0308rter"),
        'gndo:variantNameForTheSubjectHeading "\x98Das\x9c Wort" , "\\u0098Ein\\u009C Wort"',
    )

    assert subjects(tmp_path, text) == [subject("W\u00f6rter", "Das Wort", "Ein Wort")]


def test_a_statement_parted_across_blocks_is_joined(tmp_path: Path) -> None:
    # a list wrapped over lines, and the record's own block parted by the one about it
    text = (
        f"<https://d-nb.info/gnd/{ONE}> a gndo:SubjectHeadingSensoStricto ;\n"
        '\tgndo:variantNameForTheSubjectHeading "Eins" ,\n\n# a comment\n\t\t"Zwei" ,\n\t\t"Drei" .\n'
        f"{about(ONE)}"
        f"<https://d-nb.info/gnd/{ONE}>\n\t{preferred('Erfundenes')} ;\n"
        f"\towl:sameAs {ELSEWHERE} ,\n\t\t{ITEM} .\n"
    )

    assert subjects(tmp_path, text + record("9000000-2", preferred("Danach"))) == [
        subject("Erfundenes", "Eins", "Zwei", "Drei", same_as="Q900000001"),
        subject("Danach", number="9000000-2"),
    ]


def test_a_block_of_another_subject_adds_no_name(tmp_path: Path) -> None:
    other = f"_:node1 a gndo:Other ;\n\t{preferred('Fremdes')} .\n"

    assert subjects(tmp_path, record(ONE, preferred("Erfundenes")) + other) == [subject("Erfundenes")]


def test_signs_need_no_space_before_them(tmp_path: Path) -> None:
    text = (
        f"<https://d-nb.info/gnd/900000-X> a gndo:SubjectHeadingSensoStricto;\n"
        f"\t{preferred('Erfundenes')};\n"
        '\tgndo:variantNameForTheSubjectHeading "Eins", "Zwei"@de-DE,\n\t\t"a\\tb\\bc\\nd\\re\\ff";\n'
        "\towl:sameAs <https://www.wikidata.org/entity/Q900000001>.\n"
    )

    assert subjects(tmp_path, text) == [
        subject("Erfundenes", "Eins", "Zwei", "a\tb\bc\nd\re\ff", number="900000-X", same_as="Q900000001")
    ]


def test_a_number_that_comes_again_counts_once(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    # after another record, there without a name too, and in the other file
    text = record(ONE, preferred("Eins")) + record("9000000-2", preferred("Zwei"))
    text += record(ONE, preferred("Drei")) + record("9000000-2")
    places = record(ONE, preferred("Vier"))

    with caplog.at_level(logging.INFO, "app.authority.gnd"):
        found = list(read_gnd(tmp_path, gnd(tmp_path, text, places)))

    assert found == [subject("Eins"), subject("Zwei", number="9000000-2")]
    assert "left out: 3 records of a number named before, 0 unreadable ones" in caplog.text


def test_a_number_first_unreadable_is_read_where_it_comes_again(tmp_path: Path) -> None:
    text = record(ONE) + record("9000000-2", preferred("Zwei")) + record(ONE, preferred("Eins"))

    assert subjects(tmp_path, text) == [subject("Zwei", number="9000000-2"), subject("Eins")]


@pytest.mark.parametrize(
    "same_as",
    ["", f"owl:sameAs {ITEM}", f"owl:sameAs {ITEM} , {ITEM.replace('1>', '2>')}"],
    ids=["no item", "an item", "two items"],
)
def test_a_reading_without_an_item_is_warned_of(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, same_as: str
) -> None:
    text = record(ONE, preferred("Geheim"), *filter(None, [same_as]))

    assert len(list(read_gnd(tmp_path, gnd(tmp_path, text)))) == 2

    assert [each.getMessage() for each in caplog.records if each.levelno == logging.WARNING] == (
        [] if same_as else ["gnd read: no record names a Wikidata item; are the links of another form?"]
    )


def test_what_stands_in_brackets_is_not_the_record_s(tmp_path: Path) -> None:
    other = f"a gndo:Other ,\n\t\t\tgndo:Second ;\n\t\t{preferred('Fremdes')} ;\n\t\towl:sameAs {ITEM}"
    part = 'gndo:part [\n\t\t\tgndo:definition "]"\n\t\t]'
    text = record(
        ONE,
        f"gndo:related [ {other} ;\n\t\t{part}\n\t] ,\n\t[ {other}\n\t]",
        preferred("Wort [A"),
        'gndo:variantNameForTheSubjectHeading "Zwei"',
    )

    assert subjects(tmp_path, text) == [subject("Wort [A", "Zwei")]


def test_a_literal_over_lines_ends_with_its_quotes(tmp_path: Path) -> None:
    # in the block of another subject it costs no record; what looks like one within it is none
    other = f'_:node1 gndo:definition """x\ny \\""" z\n{record("9000000-3", preferred("Fremdes"))}""" .\n'
    text = record(ONE, preferred("Eins")) + other + record("9000000-2", preferred("Zwei")) + other

    assert subjects(tmp_path, text) == [subject("Eins"), subject("Zwei", number="9000000-2")]


@pytest.mark.parametrize(
    "value",
    [
        r'"""a""\""\""""',
        "<http://example.org/a[1>",
        '"""a 5" [ c"""',
        '"""a "b [ b" c"""',
        r'"""a \""" [ ""b"""',
        r'"a \" [ b"@de',
    ],
)
def test_quotes_and_brackets_within_a_value_open_nothing(tmp_path: Path, value: str) -> None:
    text = record(ONE, f"gndo:definition {value}", preferred("Eins"))
    after = record("9000000-2", f"gndo:definition {value}", preferred("Zwei"))

    assert subjects(tmp_path, text + after) == [subject("Eins"), subject("Zwei", number="9000000-2")]


@pytest.mark.parametrize(("over", "refused"), [(1000, False), (1001, True)])
def test_a_literal_over_too_many_lines_is_refused(tmp_path: Path, over: int, refused: bool) -> None:
    # quotes that open none pass over the records up to the next such ones
    literal = "\n".join(["x"] * over)
    text = f'_:node1 gndo:definition """{literal}""" .\n' + record(ONE, preferred("Eins"))

    if refused:
        with pytest.raises(DumpUnreadable) as told:
            subjects(tmp_path, text)
        assert str(told.value) == f"{SUBJECTS}: the literal of line 4 goes on over more than 1000 lines"
    else:
        assert subjects(tmp_path, text) == [subject("Eins")]


@pytest.mark.parametrize(
    "end",
    ['_:node1 gndo:definition """x .\n', f"<https://d-nb.info/gnd/{ONE}> gndo:related [\n\ta gndo:Other .\n"],
    ids=["a literal", "a bracket"],
)
def test_what_stays_open_at_the_end_is_refused(tmp_path: Path, end: str) -> None:
    text = record(ONE, preferred("Eins")) + end

    with pytest.raises(DumpUnreadable, match=f"{SUBJECTS} ends within a statement"):
        list(read_gnd(tmp_path, gnd(tmp_path, text)))


def test_a_list_ends_with_its_block(tmp_path: Path) -> None:
    text = f"<https://d-nb.info/gnd/{ONE}> {preferred('Erfundenes')} ,\n\n"

    assert subjects(tmp_path, text + f"<https://d-nb.info/gnd/9000000-2> {preferred('Danach')} .\n") == [
        subject("Erfundenes"),
        subject("Danach", number="9000000-2"),
    ]


def test_a_second_preferred_name_is_a_variant(tmp_path: Path) -> None:
    text = record(ONE, 'gndo:variantNameForTheSubjectHeading "Drei"', preferred("Eins"), preferred("Zwei"))

    assert subjects(tmp_path, text) == [subject("Eins", "Zwei", "Drei")]


def test_a_record_of_two_items_names_none(tmp_path: Path) -> None:
    text = record(ONE, preferred("Erfundenes"), f"owl:sameAs {ITEM} , {ITEM.replace('1>', '2>')}")

    assert subjects(tmp_path, text) == [subject("Erfundenes")]


BROKEN = {
    "no string's end": record(ONE, 'gndo:preferredNameForTheSubjectHeading "Wort'),
    "a list that breaks off": record(
        ONE, preferred("Wort"), 'gndo:variantNameForTheSubjectHeading "Eins" "Zwei"'
    ),
    "an escape Turtle has not": record(ONE, preferred("Wo\\qrt")),
    "half an escape": record(ONE, preferred("Wo\\u12rt")),
    "a number no sign has": record(ONE, preferred("Wort\\UFFFFFFFF")),
    "half a surrogate pair": record(ONE, preferred("Wort"), 'gndo:variantNameForTheWork "x\\uD800"'),
    "a NUL": record(ONE, preferred("Wort"), 'gndo:variantNameForTheWork "x\\u0000"'),
    "no name": record(ONE),
    "a blank name": record(ONE, preferred(" ")),
    "a name too long": record(ONE, preferred("x" * 501)),
    "a literal over lines": record(
        ONE,
        preferred("Wort"),
        'gndo:definition """x\n\tgndo:variantNameForTheWork "falsch" ;\ny \\""" ,\n# z"""',
        'gndo:variantNameForTheWork "Zwei"',
    ),
    "a literal over lines beside the number": (
        f'<https://d-nb.info/gnd/{ONE}> gndo:definition """x\ny""" ;\n\t{preferred("Wort")} .\n'
    ),
    "a bracket that stays open": record(ONE, preferred("Wort"), "gndo:related [ a gndo:Other"),
    "no number": f"<https://d-nb.info/gnd/{ONE} a gndo:Subject ;\n\t{preferred('Wort')} .\n",
}


@pytest.mark.parametrize("broken", BROKEN.values(), ids=BROKEN.keys())
def test_an_unreadable_record_is_left_out(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, broken: str
) -> None:
    with caplog.at_level(logging.INFO, "app.authority.gnd"):
        found = subjects(tmp_path, broken + record("9000000-2", preferred("Danach")))

    assert found == [subject("Danach", number="9000000-2")]
    assert [message.getMessage() for message in caplog.records if message.levelno == logging.INFO] == [
        "gnd read: 2 entries, 0 of them with a Wikidata item, 0 with several and so none; "
        "left out: 0 records of a number named before, 1 unreadable ones"
    ]


def test_a_name_that_is_no_utf_8_makes_its_record_unreadable(tmp_path: Path) -> None:
    pinned = gnd(tmp_path, record(ONE, preferred("Wort")) + record("9000000-2", preferred("Danach")))
    text = gzip.decompress((tmp_path / SUBJECTS).read_bytes())
    (tmp_path / SUBJECTS).write_bytes(gzip.compress(text.replace(b"Wort", b"W\xffrt")))

    assert [each.label for each in read_gnd(tmp_path, pinned)] == ["Danach", "Erfundenort"]


@pytest.mark.parametrize(("bad", "good", "refused"), [(10, 1, False), (11, 1, True), (11, 10_989, False)])
def test_more_than_one_unreadable_record_in_a_thousand_refuse_the_dump(
    tmp_path: Path, bad: int, good: int, refused: bool
) -> None:
    text = "".join(record(f"8000000-{number}") for number in range(bad))
    text += "".join(record(f"9000000-{number}", preferred("Wort")) for number in range(good))
    entries = read_gnd(tmp_path, gnd(tmp_path, text))

    if refused:
        with pytest.raises(DumpUnreadable) as told:
            list(entries)
        assert str(told.value) == f"{SUBJECTS}: 11 of 12 records are unreadable, the first in line 4"
    else:
        assert len(list(entries)) == good + 1


@pytest.mark.parametrize("name", [SUBJECTS, PLACES])
def test_a_dump_cut_short_is_refused(tmp_path: Path, name: str) -> None:
    pinned = gnd(tmp_path, record(ONE, preferred("Wort")))
    (tmp_path / name).write_bytes((tmp_path / name).read_bytes()[:-12])

    with pytest.raises(DumpUnreadable, match=f"{name} cannot be unpacked"):
        list(read_gnd(tmp_path, pinned))


def test_a_statement_without_its_end_is_refused(tmp_path: Path) -> None:
    text = record(ONE, preferred("Wort"), 'gndo:definition "x"')

    with pytest.raises(DumpUnreadable, match=f"{SUBJECTS} ends within a statement"):
        list(read_gnd(tmp_path, gnd(tmp_path, text[: text.index("gndo:definition")])))


def test_a_dump_without_a_record_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DumpUnreadable, match=f"{PLACES} holds no record"):
        list(read_gnd(tmp_path, gnd(tmp_path, record(ONE, preferred("Wort")), places="")))


def test_a_list_without_one_of_the_files_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DumpUnreadable, match="geografikum"):
        next(read_gnd(tmp_path, dump("gnd", SUBJECTS)))


@pytest.mark.pg
@pytest.mark.anyio
async def test_the_tables_take_what_is_read(tmp_path: Path, database_url: str) -> None:
    migrate(database_url)
    text = record(ONE, f"owl:sameAs {ITEM}", preferred("Wort <A>"), 'gndo:variantNameForTheWork "" , "Zwei"')
    pinned = gnd(tmp_path, text)

    async with await psycopg.AsyncConnection.connect(database_url) as connection:
        made = await replace_release(
            connection, "gnd", pinned.version, pinned.released_on, "0" * 64, read_gnd(tmp_path, pinned), []
        )

    assert made.entries == 2


def test_a_line_past_the_limit_makes_its_record_unreadable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dump_lines, "LINE_LIMIT", 1000)
    long = 'gndo:variantNameForTheSubjectHeading "' + "a" * 1000 + '"'
    # in a record, which is not told without that name, and between two of them
    text = f"# {long}\n" + record(ONE, preferred("Eins"), long) + record("9000000-2", preferred("Zwei"))

    with caplog.at_level(logging.INFO, "app.authority.gnd"):
        found = subjects(tmp_path, text)

    assert found == [subject("Zwei", number="9000000-2")]
    assert "2 unreadable ones" in caplog.text
