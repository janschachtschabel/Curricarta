"""The KldB's codes, the names of occupations and the key to ISCO out of three spreadsheets (plan M3c B3).
Every code and name is invented; the heads are those of the files as they are pinned."""

import logging
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import psycopg
import pytest

from app.authority.files import Dump, DumpFile, DumpUnreadable
from app.authority.kldb import KEY, NAMES, SYSTEMATIC, Table, read_kldb
from app.db.authority import Entry, Relation, replace_release
from app.db.migrate import migrate
from tests.authority.workbooks import Cell, workbook

DUMP = Dump(
    "kldb",
    "0",
    date(2026, 1, 2),
    tuple(DumpFile(f"kldb/{table.file}", 1, "0" * 64, None) for table in (SYSTEMATIC, NAMES, KEY)),
)
Rows = Sequence[Sequence[Cell]]
SYSTEMATIC_HEAD: Rows = [
    ["Systematisches Verzeichnis"], [], ["KldB 2010", "Ebene", "Langbezeichnungen der Systematikpositionen"]
]  # fmt: skip
NAMES_HEAD: Rows = [["Berufsbenennungen und ihre KldB 2010"], ["Berufsbenennungen", "KldB 2010\n(5-Steller)"]]
KEY_HEAD: Rows = [
    [None, None, None, None, None, None, None, "Klassifikation der Berufe 2010"],
    ["Umsteigeschlüssel von der KldB 2010 zur ISCO-08"],
    ["KldB 2010\n(5-Steller)", "Bezeichnungen", "Title", "ISCO-08\n(4-Steller)", "Bezeichnungen der ISCO-08",
     "Unit Group", "Umstieg eindeutig (1)", "Schwerpunkt (1)"],
]  # fmt: skip


def _key(kldb: Cell, isco: Cell, main: Cell) -> Sequence[Cell]:
    return [kldb, "Glimmer", "x", isco, "Glimmer", "x", 0, main]


ONE_KEY: Rows = [_key("99998", "9998", 1)]


def _folder(
    folder: Path,
    systematic: Rows = (["99998", 5, "Glimmerberufe"],),
    names: Rows = (["Glimmerfalter/in", "99998"],),
    key: Rows = ONE_KEY,
) -> Path:
    (folder / "kldb").mkdir(exist_ok=True)
    cover: Rows = [["Hinweise"]]
    workbook(folder / "kldb" / SYSTEMATIC.file, cover, [*SYSTEMATIC_HEAD, *systematic])
    workbook(folder / "kldb" / NAMES.file, [*NAMES_HEAD, *names])
    workbook(folder / "kldb" / KEY.file, cover, [*KEY_HEAD, *key, [*[None] * 7, "© Niemand"]])
    return folder


def test_a_code_has_the_names_of_the_directory(tmp_path: Path) -> None:
    folder = _folder(
        tmp_path,
        [["9", 1, "Glimmer"], ["9999", 4, "Glimmer"], ["99998", 5, " Glimmerberufe "], ["99999", 5, "Sonst"]],
        [["Glimmerfalter/in", "99998"], ["Glimmerknicker/in", "99998"], ["Glimmerberufe", "99998"],
         ["Glimmerfalter/in", "99998"]],
    )  # fmt: skip

    entries, relations = read_kldb(folder, DUMP)

    assert list(entries) == [
        Entry("99998", "kldb", "Glimmerberufe", None, "99998", None, False,
              ("Glimmerfalter/in", "Glimmerknicker/in")),
        Entry("99999", "kldb", "Sonst", None, "99999", None, False, ()),
    ]  # fmt: skip
    assert list(relations) == [Relation("99998", "9998", 1)]


def test_the_long_names_are_read_and_the_sheet_of_short_ones_passed_by(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    title: Rows = [[None, None, "Klassifikation der Berufe 2010"], [], ["Systematik der Klassifikation"], []]
    level = "Filter zur Auswahl der Ebenen"
    workbook(
        folder / "kldb" / SYSTEMATIC.file,
        [["Impressum"], ["Titel:", None, "Klassifikation der Berufe"]],
        [["Tabellenblatt", "Inhalt"], ["Blatt 2: Langbezeichnungen", "Blatt 2 hat die KldB 2010"]],
        [["Berufsbereich", "Anzahl"], [None, "Berufsgruppen", "Berufsgattungen"], [9, 1, 1]],
        [*title, ["KldB 2010", "Langbezeichnungen der Systematikpositionen", level],
         ["9", "Glimmer", "1-Steller"], ["99998", "Berufe im Glimmern", "5-Steller"]],
        [*title, ["KldB 2010", "Kurzbezeichnungen der Systematikpositionen", level],
         ["9", "Gl.", "1-Steller"], ["99998", "Ber. Glimmern", "5-Steller"]],
    )  # fmt: skip

    assert [(entry.id, entry.label) for entry in read_kldb(folder, DUMP)[0]] == [
        ("99998", "Berufe im Glimmern")
    ]


def test_a_code_keeps_its_leading_zeros(tmp_path: Path) -> None:
    folder = _folder(
        tmp_path, [["09998", 5, "Glimmerwache"]], [["Glimmerwächter/in", "09998"]], [_key("09998", "0998", 1)]
    )

    entries, relations = read_kldb(folder, DUMP)

    assert [(entry.id, entry.code, entry.alternatives) for entry in entries] == [
        ("09998", "09998", ("Glimmerwächter/in",))
    ]
    assert list(relations) == [Relation("09998", "0998", 1)]


def test_a_code_in_a_cell_of_a_number_is_text(tmp_path: Path) -> None:
    folder = _folder(
        tmp_path, [[99998, 5, "Glimmerberufe"]], [["Glimmerfalter/in", 99998]], [_key(99998, 9998, 1)]
    )

    entries, relations = read_kldb(folder, DUMP)

    assert [(entry.id, entry.alternatives) for entry in entries] == [("99998", ("Glimmerfalter/in",))]
    assert list(relations) == [Relation("99998", "9998", 1)]


def test_a_number_that_may_have_lost_its_zeros_is_counted_apart(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folder = _folder(
        tmp_path,
        [["9998", 4, "Glimmer"], [9998, 5, "Glimmerwache"], ["99998", 5, "Glimmerberufe"]],
        [["Glimmerwächter/in", 9998], ["Glimmerfalter/in", "99998"]],
        [_key(9998, "9998", 1), _key("99998", 998, 1), _key("99998", 9998, 1)],
    )

    with caplog.at_level(logging.INFO, logger="app.authority.kldb"):
        entries, relations = read_kldb(folder, DUMP)
        assert [entry.id for entry in entries] == ["99998"]
        assert list(relations) == [Relation("99998", "9998", 1)]

    assert "; 1 rows of other levels" in caplog.messages[0]
    assert "; 0 names without a code" in caplog.messages[0]
    assert caplog.messages[0].endswith("; 2 numbers of fewer digits than a code, their zeros perhaps lost")
    assert "; 1 rows left out without both codes" in caplog.messages[1]  # the line under the table
    assert caplog.messages[1].endswith("; 2 numbers of fewer digits than a code, their zeros perhaps lost")


def test_a_table_in_parts_is_read_from_every_sheet(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    folder = _folder(tmp_path)
    parts: list[Rows] = [
        [*NAMES_HEAD, ["Glimmerfalter/in", "99998"]],
        [["Hinweise"]],
        [["BERUFSBENENNUNGEN", "KldB 2010\n(5-Steller)", " "], ["Glimmerknicker/in", "99998"]],
        [NAMES_HEAD[1], ["Glimmerwächter/in", 9998]],
    ]
    workbook(folder / "kldb" / NAMES.file, *parts)

    with caplog.at_level(logging.INFO, logger="app.authority.kldb"):
        [entry] = read_kldb(folder, DUMP)[0]

    assert entry.alternatives == ("Glimmerfalter/in", "Glimmerknicker/in")
    assert "; 1 numbers of fewer digits" in caplog.text  # of the last part, which has no whole code


def test_a_key_the_other_way_round_is_no_part_of_it(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    workbook(
        folder / "kldb" / KEY.file,
        [["KldB 2010", "ISCO-08", "Schwerpunkt"], ["99998", "9991", 2], ["99998", "9992", 1]],
        [["ISCO-08", "KldB 2010", "Schwerpunkt"], ["9991", "99998", 1]],
    )

    with pytest.raises(
        DumpUnreadable, match=rf"^{KEY.file}, sheet 2: its head is not that of the table's first sheet"
    ):
        list(read_kldb(folder, DUMP)[1])


def test_another_table_with_the_words_is_no_part_of_the_names(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    workbook(
        folder / "kldb" / NAMES.file,
        [*NAMES_HEAD, ["Glimmerfalter/in", "99998"]],
        [["Hinweise"]],
        [["KldB, gelöscht", "Berufsbenennung"], ["99998", "Geheimwort"]],
    )

    with pytest.raises(DumpUnreadable, match=rf"^{NAMES.file}, sheet 3: its head is not that") as refused:
        list(read_kldb(folder, DUMP)[0])
    assert "Geheimwort" not in str(refused.value)


def test_the_last_head_before_a_code_counts(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    workbook(
        folder / "kldb" / SYSTEMATIC.file,
        [["KldB 2010", None, "Langbezeichnungen"], [2010],
         ["KldB 2010", "Langbezeichnung", "Erläuterung"], ["9", "Glimmer", "Alles"],
         ["99998", "Glimmerberufe", "Alle"], ["KldB", "x", "Langbezeichnung"], ["99997", "Sonst", "Rest"]],
    )  # fmt: skip

    assert [entry.label for entry in read_kldb(folder, DUMP)[0]] == ["Glimmerberufe", "Sonst"]


def test_a_main_group_stays_so_when_it_comes_again(tmp_path: Path) -> None:
    key = [_key("99998", "9993", 2), _key("99998", "9991", 1), _key("99998", "9991", 2)]

    relations = read_kldb(_folder(tmp_path, key=key), DUMP)[1]

    assert list(relations) == [Relation("99998", "9991", 1), Relation("99998", "9993", 2)]


def test_the_main_group_of_a_code_comes_first(tmp_path: Path) -> None:
    key = [
        _key("99998", "9993", 2), _key("99998", "9992", 3), _key("99997", "9990", None),
        _key("99998", "9991", "1"), _key("99997", "9989", None),
    ]  # fmt: skip

    relations = list(read_kldb(_folder(tmp_path, key=key), DUMP)[1])

    assert relations == [
        Relation("99998", "9991", 1), Relation("99998", "9993", 2), Relation("99998", "9992", 3),
        Relation("99997", "9990", 1), Relation("99997", "9989", 2),
    ]  # fmt: skip


def test_a_name_of_two_codes_belongs_to_both(tmp_path: Path) -> None:
    folder = _folder(
        tmp_path,
        [["99998", 5, "Glimmerberufe"], ["99997", 5, "Knickberufe"]],
        [["Glimmerknicker/in", "99998"], ["Glimmerknicker/in", "99997"]],
    )

    entries = read_kldb(folder, DUMP)[0]

    assert [entry.alternatives for entry in entries] == [("Glimmerknicker/in",)] * 2


def _amiss(tmp_path: Path) -> Path:
    """Entries no release takes, among some it does."""
    return _folder(
        tmp_path,
        [["9", 1, "Glimmer"], ["99998", 5, "Glimmerberufe"], ["99998", 5, "Noch einmal"], ["99997", 5, None],
         ["99996", 5, "g" * 501]],
        [["Glimmerfalter/in", "99998"], ["Ohne", None], [None, "99998"], ["Fremd", "99990"], []],
        [_key("99998", "9998", 1), _key("99998", "9998", 2), _key("99998", "998", 2),
         _key("99997", "9998", 2), _key("99997", "9997", 2),
         _key("99996", "9998", None)],
    )  # fmt: skip


def test_what_is_left_out_is_counted_not_named(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    folder = _amiss(tmp_path)

    with caplog.at_level(logging.INFO, logger="app.authority.kldb"):
        entries, relations = read_kldb(folder, DUMP)
        assert [entry.label for entry in entries] == ["Glimmerberufe"]
        assert len(list(relations)) == 4

    assert caplog.messages == [
        "kldb read: 1 entries; 1 rows of other levels, 2 left out for their label, 1 as named before; "
        "1 names without a code, 1 codes without a name, 1 names of a code that is no entry; "
        "read were 1 of 1 sheets of names.xlsx, 1 of 2 sheets of systematic.xlsx; "
        "0 numbers of fewer digits than a code, their zeros perhaps lost",
        "the key of kldb to isco read: 4 relations; 2 rows left out without both codes, 1 as named before; "
        "1 codes of several groups without one main group; "
        "read were 1 of 2 sheets of key-isco08.xlsx; "
        "0 numbers of fewer digits than a code, their zeros perhaps lost",
    ]


@pytest.mark.parametrize("table", [SYSTEMATIC, NAMES, KEY])
def test_a_table_is_found_by_its_head_or_refused(tmp_path: Path, table: Table) -> None:
    path = _folder(tmp_path) / "kldb" / table.file
    headless: Rows = [["Geheimwort"], ["99998", 5, "Glimmer"]]
    empty: Rows = [[*table.columns], ["Geheimwort"]]

    for sheet, reason in ((headless, "no row that heads its columns"), (empty, "no code of five digits")):
        workbook(path, sheet)
        with pytest.raises(DumpUnreadable, match=reason) as refused:
            for read in read_kldb(tmp_path, DUMP):
                list(read)
        assert table.file in str(refused.value)
        assert "Geheimwort" not in str(refused.value)


def test_a_file_the_list_lacks_is_named(tmp_path: Path) -> None:
    dump = Dump("kldb", "0", date(2026, 1, 2), DUMP.files[:2])

    with pytest.raises(DumpUnreadable, match=f"no file {KEY.file}"):
        for read in read_kldb(_folder(tmp_path), dump):
            list(read)


@pytest.mark.pg
@pytest.mark.anyio
async def test_a_release_takes_all_that_is_read(tmp_path: Path, database_url: str) -> None:
    migrate(database_url)
    entries, relations = read_kldb(_amiss(tmp_path), DUMP)
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as connection:
        release = await replace_release(
            connection, "kldb", DUMP.version, DUMP.released_on, "0" * 64, entries, relations
        )

    assert release.entries == 1
