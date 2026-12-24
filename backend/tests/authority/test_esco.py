"""ESCO's skills, occupations and ISCO groups out of its CSV files (plan M3c B3). Every entry is invented."""

import csv
import logging
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import psycopg
import pytest

from app.authority.esco import read_esco
from app.authority.files import Dump, DumpFile, DumpUnreadable
from app.db.authority import Entry, replace_release
from app.db.migrate import migrate

ESCO = "http://data.europa.eu/esco/"
SKILL = f"{ESCO}skill/00000000-0000-4000-8000-00000000000"
OCCUPATION = f"{ESCO}occupation/00000000-0000-4000-8000-00000000000"
GROUP = f"{ESCO}isco/C"
DUMP = Dump(
    "esco",
    "0.0.1",
    date(2026, 1, 2),
    tuple(
        DumpFile(f"esco/{name}_de.csv", 1, "0" * 64, None) for name in ("occupations", "ISCOGroups", "skills")
    ),
)

Row = Sequence[str]
SKILLS_HEAD = ("conceptType", "conceptUri", "preferredLabel", "altLabels", "status", "description")
OCCUPATIONS_HEAD = ("description", "conceptUri", "iscoGroup", "preferredLabel", "altLabels", "code")
GROUPS_HEAD = ("conceptUri", "code", "preferredLabel", "altLabels", "description")
ONE_SKILL: Sequence[Row] = [("X", f"{SKILL}9", "Etwas", "", "", "")]
ONE_OCCUPATION: Sequence[Row] = [("", f"{OCCUPATION}9", "9990", "Jemand", "", "")]
ONE_GROUP: Sequence[Row] = [(f"{GROUP}9990", "9990", "Alle", "", "")]


def _written(folder: Path, name: str, rows: Sequence[Row]) -> None:
    (folder / "esco").mkdir(exist_ok=True)
    with (folder / "esco" / name).open("w", encoding="utf-8", newline="") as opened:
        csv.writer(opened).writerows(rows)


def _folder(
    folder: Path,
    skills: Sequence[Row] = ONE_SKILL,
    occupations: Sequence[Row] = ONE_OCCUPATION,
    groups: Sequence[Row] = ONE_GROUP,
) -> Path:
    _written(folder, "skills_de.csv", [SKILLS_HEAD, *skills])
    _written(folder, "occupations_de.csv", [OCCUPATIONS_HEAD, *occupations])
    _written(folder, "ISCOGroups_de.csv", [GROUPS_HEAD, *groups])
    return folder


def _skill(number: int, label: str, others: str = "", description: str = "") -> Row:
    return ("X", f"{SKILL}{number}", label, others, "released", description)


def test_skills_occupations_and_groups_are_read(tmp_path: Path) -> None:
    folder = _folder(
        tmp_path,
        [_skill(1, " Glimmer falten ", description='Faltet Glimmer,\nauch "nass". ')],
        [("", f"{OCCUPATION}1", "9998", "Glimmerfalter", "", "9998.7")],
        [(f"{GROUP}9998", "9998", "Glimmerberufe", "", "Alle mit Glimmer")],
    )

    assert list(read_esco(folder, DUMP)) == [
        Entry(f"{SKILL}1", "skill", "Glimmer falten", 'Faltet Glimmer,\nauch "nass".', None, None, False, ()),
        Entry(f"{OCCUPATION}1", "occupation", "Glimmerfalter", None, "9998", None, False, ()),
        Entry("9998", "isco", "Glimmerberufe", "Alle mit Glimmer", "9998", None, False, ()),
    ]


def test_alternatives_come_one_a_line(tmp_path: Path) -> None:
    others = "Glimmer knicken\r\n\n Glimmer, gefaltet \nGlimmer falten\nGlimmer knicken"
    folder = _folder(tmp_path, [_skill(1, "Glimmer falten", others)])

    entry = next(read_esco(folder, DUMP))

    assert entry.alternatives == ("Glimmer knicken", "Glimmer, gefaltet")


def test_a_code_keeps_its_leading_zeros(tmp_path: Path) -> None:
    folder = _folder(
        tmp_path,
        occupations=[("", f"{OCCUPATION}1", "0999", "Glimmerwache", "", "0999.1")],
        groups=[(f"{GROUP}0", "0", "Wachen", "", ""), (f"{GROUP}0999", "0999", "Glimmerwachen", "", "")],
    )

    assert [entry.code for entry in read_esco(folder, DUMP)] == [None, "0999", "0", "0999"]


@pytest.mark.parametrize(
    ("name", "column"),
    [("skills_de.csv", "altLabels"), ("occupations_de.csv", "iscoGroup"), ("ISCOGroups_de.csv", "code")],
)
def test_a_missing_column_is_named(tmp_path: Path, name: str, column: str) -> None:
    folder = _folder(tmp_path)
    path = folder / "esco" / name
    path.write_text(path.read_text(encoding="utf-8").replace(column, "other"), encoding="utf-8")

    with pytest.raises(DumpUnreadable, match=rf"^{name} has no column {column}$"):
        list(read_esco(folder, DUMP))


def test_a_byte_order_mark_hides_no_column(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    path = folder / "esco" / "ISCOGroups_de.csv"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes() + b"\r\n")  # and a blank line is no record

    assert [entry.id for entry in read_esco(folder, DUMP)][2:] == ["9990"]


def test_a_line_break_within_a_field_stays(tmp_path: Path) -> None:
    folder = _folder(tmp_path, [_skill(1, "Glimmer falten", description="Erst\r\ndann")])

    assert next(read_esco(folder, DUMP)).description == "Erst\r\ndann"


def test_a_column_that_comes_twice_is_refused(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    path = folder / "esco" / "skills_de.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("status", "altLabels"), encoding="utf-8")

    with pytest.raises(DumpUnreadable, match=r"^skills_de\.csv has the column altLabels twice$"):
        list(read_esco(folder, DUMP))


def test_a_file_without_a_record_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DumpUnreadable, match=r"^occupations_de\.csv has no record under its head$"):
        list(read_esco(_folder(tmp_path, occupations=[]), DUMP))


@pytest.mark.parametrize(
    "iri",
    ["http://example.org/esco/skill/1", "https://data.europa.eu/esco/skill/1", ESCO, f"{ESCO}skill/a b", ""],
)
def test_an_iri_of_another_place_is_refused(tmp_path: Path, iri: str) -> None:
    folder = _folder(tmp_path, [_skill(1, "Glimmer falten"), ("X", iri, "Geheimwort", "", "", "")])

    with pytest.raises(
        DumpUnreadable, match=r"^skills_de\.csv, line 3: its conceptUri is none under"
    ) as refused:
        list(read_esco(folder, DUMP))
    assert "Geheimwort" not in str(refused.value)


def _amiss(tmp_path: Path) -> Path:
    """Entries no release takes, among some it does."""
    return _folder(
        tmp_path,
        [
            _skill(1, "Glimmer falten"),
            _skill(1, "Glimmer noch einmal"),
            _skill(2, " "),
            _skill(3, "g" * 501),
            _skill(4, "g" * 500, description="d" * 10_001),
            _skill(5, "Glimmer\0"),
        ],
        [
            ("", f"{OCCUPATION}1", "", "Glimmerfalter", "", ""),
            ("", f"{OCCUPATION}2", "C9998", "Glimmerknicker", "", ""),
        ],
        [(f"{GROUP}9998", "", "Glimmerberufe", "", ""), (f"{GROUP}99988", "99988", "Glimmerberufe", "", "")],
    )


def test_what_no_release_takes_is_left_out_and_counted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folder = _amiss(tmp_path)

    with caplog.at_level(logging.INFO, logger="app.authority.esco"):
        entries = list(read_esco(folder, DUMP))

    assert [(entry.id[-1], entry.label[:9]) for entry in entries] == [
        ("1", "Glimmer f"), ("4", "ggggggggg"), ("1", "Glimmerfa"), ("2", "Glimmerkn"),
    ]  # fmt: skip
    assert entries[1].description == "d" * 10_000
    assert [entry.code for entry in entries] == [None] * 4
    assert caplog.messages == [
        "esco read: 2 skills, 2 occupations, 0 ISCO groups; "
        "3 left out for their label, 1 as named before, 2 groups without a code; "
        "1 descriptions cut, 2 occupations without a group"
    ]


@pytest.mark.parametrize(
    ("ending", "reason"),
    [
        (b'X,http://data.europa.eu/esco/skill/1,"Glimmer', "line 3: unexpected end of data"),
        (b"X,http://data.europa.eu/esco/skill/1," + b"g" * 131_073, "line 3: field larger than field limit"),
        (b"X,http://data.europa.eu/esco/skill/1,Glimmer\r\n", r"line 3: 3 fields, not 6"),
        (b"X,http://data.europa.eu/esco/skill/1,Gl\xfcck,,,\r\n", "is no CSV file that can be read"),
    ],
    ids=["open-quote", "long-field", "few-fields", "no-utf-8"],
)
def test_a_file_cut_short_or_of_another_form_is_refused(tmp_path: Path, ending: bytes, reason: str) -> None:
    folder = _folder(tmp_path)
    with (folder / "esco" / "skills_de.csv").open("ab") as opened:
        opened.write(ending)

    with pytest.raises(DumpUnreadable, match=reason):
        list(read_esco(folder, DUMP))


def test_a_file_the_list_lacks_is_named(tmp_path: Path) -> None:
    dump = Dump("esco", "0.0.1", date(2026, 1, 2), DUMP.files[:2])

    with pytest.raises(DumpUnreadable, match=r"no file skills_de\.csv"):
        list(read_esco(_folder(tmp_path), dump))


@pytest.mark.pg
@pytest.mark.anyio
async def test_a_release_takes_all_that_is_read(tmp_path: Path, database_url: str) -> None:
    migrate(database_url)
    entries, relations = read_esco(_amiss(tmp_path), DUMP), ()
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as connection:
        release = await replace_release(
            connection, "esco", DUMP.version, DUMP.released_on, "0" * 64, entries, relations
        )

    assert release.entries == 4
