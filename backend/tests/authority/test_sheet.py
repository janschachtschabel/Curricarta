"""Spreadsheets read with the standard library (plan M3c B3), within limits whatever their archive states."""

import tracemalloc
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import quoteattr

import pytest

from app.authority import sheet
from app.authority.files import DumpUnreadable
from app.authority.sheet import BareNumber, rows, sheet_count
from tests.authority.workbooks import MAIN, packed, workbook


def _inline(text: str) -> str:
    return f'<c t="inlineStr"><is><t>{text}</t></is></c>'


def test_a_shared_string_and_an_inline_one_read_the_same(tmp_path: Path) -> None:
    shared = workbook(tmp_path / "shared.xlsx", [["Glimmerer & Co", "zwei"]])
    inline = packed(tmp_path / "inline.xlsx", f"<row>{_inline('Glimmerer &amp; Co')}{_inline('zwei')}</row>")

    assert list(rows(shared)) == list(rows(inline)) == [("Glimmerer & Co", "zwei")]


def test_a_text_of_several_runs_is_one_without_its_reading_aid(tmp_path: Path) -> None:
    text = "<r><t>Glim</t></r><r><rPr><b/></rPr><t>merer</t></r><rPh sb='0' eb='1'><t>aid</t></rPh>"
    path = packed(
        tmp_path / "a.xlsx",
        f'<row><c t="s"><v>0</v></c><c t="inlineStr"><is>{text}</is></c></row>',
        more={"xl/sharedStrings.xml": f'<sst xmlns="{MAIN}"><si>{text}</si></sst>'},
    )

    assert list(rows(path)) == [("Glimmerer", "Glimmerer")]


def test_an_empty_cell_keeps_its_column(tmp_path: Path) -> None:
    path = packed(
        tmp_path / "a.xlsx",
        '<row><c r="B1"><v>1</v></c><c r="C1" s="0"/><c r="E1"><v>2</v></c><c><v>3</v></c></row><row/>',
    )

    assert list(rows(path)) == [("", "1", "", "", "2", "3"), ()]


@pytest.mark.parametrize(
    ("shown", "read"),
    [
        ("00000", "01999"),
        ("000000", "001999"),
        ("00000;@", "01999"),
        ("00000_-", "01999"),
        ("[$-407]00000", "01999"),
        ("00000;-00000", "01999"),
        ('* "Nr; "00\\-000', "01999"),
        ("0", "1999"),
        ("[>=10000]00000;0000", "1999"),
        ("00000;[<5]0", "1999"),
        ("#,##0", "1999"),
        ("0.00", "1999"),
        ("@", "1999"),
    ],
)
def test_a_number_has_the_leading_zeros_its_format_shows(tmp_path: Path, shown: str, read: str) -> None:
    styles = (
        f'<styleSheet xmlns="{MAIN}"><numFmts>'
        f'<numFmt numFmtId="164" formatCode={quoteattr(shown)}/></numFmts>'
        '<cellStyleXfs><xf numFmtId="164"/></cellStyleXfs>'
        '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    path = packed(
        tmp_path / "a.xlsx",
        '<row><c s="1"><v>1999</v></c><c s="0"><v>1999</v></c><c><v>7</v></c>'
        '<c s="1" t="str"><v>12</v></c></row>',
        more={"xl/styles.xml": styles},
    )

    [row] = rows(path)

    assert row == (read, "1999", "7", "12")
    # a number whose format says no width is told from one that has all its digits, and from a text
    assert [isinstance(cell, BareNumber) for cell in row] == [read == "1999", True, True, False]


def test_an_empty_text_and_an_error_are_empty_cells(tmp_path: Path) -> None:
    path = packed(
        tmp_path / "a.xlsx",
        '<row><c t="s"/><c t="s"><v></v></c><c t="e"><v>#N/A</v></c><c t="str"><v> a </v></c></row>',
    )

    assert list(rows(path)) == [("", "", "", "a")]


def test_an_escaped_sign_is_read_as_itself(tmp_path: Path) -> None:
    text = "a_x000D_\nb_x005F_x000D_ c_x0000__xD83D_d_x00e4_"
    path = packed(tmp_path / "a.xlsx", f'<row>{_inline(text)}<c t="str"><v>_x0041_</v></c></row>')

    assert list(rows(path)) == [("a\r\nb_x000D_ cd\u00e4", "A")]


def test_sheets_come_in_the_order_of_the_workbook(tmp_path: Path) -> None:
    path = workbook(tmp_path / "a.xlsx", [["erstes"]], [["zweites"]])

    assert sheet_count(path) == 2
    assert [list(rows(path, sheet=number)) for number in range(2)] == [[("erstes",)], [("zweites",)]]
    with pytest.raises(DumpUnreadable, match=r"a\.xlsx has no sheet 3"):
        list(rows(path, sheet=2))


@pytest.mark.parametrize(
    ("content", "count"),
    [("<row><c><v>1</v></c></row>" * 50_000, 50_000), (f"<row>{'<c/>' * 100_000}</row>", 1),
     ("<x/>" * 100_000, 0)],
    ids=["rows", "empty-cells", "other-elements"],
)  # fmt: skip
def test_what_is_read_is_forgotten(tmp_path: Path, content: str, count: int) -> None:
    path = packed(tmp_path / "a.xlsx", content)

    tracemalloc.start()
    try:
        assert sum(1 for _ in rows(path)) == count
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 5_000_000  # held whole, each takes some 10 MB or more


def test_a_member_past_its_limit_is_refused(tmp_path: Path) -> None:
    filled = f'<worksheet xmlns="{MAIN}">{" " * sheet.MEMBER_LIMIT}<sheetData/></worksheet>'
    path = packed(tmp_path / "a.xlsx", "", more={"xl/worksheets/sheet1.xml": filled})
    assert path.stat().st_size < 1_000_000

    with pytest.raises(DumpUnreadable, match=r"sheet1\.xml unpacks to more than 50000000 bytes"):
        list(rows(path))


def test_a_member_that_states_less_than_it_holds_is_refused(tmp_path: Path) -> None:
    path = packed(tmp_path / "a.xlsx", "<row><c><v>1</v></c></row>")
    with zipfile.ZipFile(path) as archive:
        size = archive.getinfo("xl/worksheets/sheet1.xml").file_size
    stated = size.to_bytes(4, "little")
    content = path.read_bytes()
    assert content.count(stated) == 2  # before the member, and in the directory
    path.write_bytes(content.replace(stated, (size - 9).to_bytes(4, "little")))

    with pytest.raises(DumpUnreadable, match=r"a\.xlsx"):
        list(rows(path))


@pytest.mark.parametrize("member", ["xl/worksheets/sheet1.xml", "xl/sharedStrings.xml", "xl/workbook.xml"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_a_doctype_is_refused(
    tmp_path: Path, member: str, encoding: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    declared = (
        f'<?xml version="1.0" encoding="{encoding}"?><!-- {" " * 100_000} -->'
        f'<!DOCTYPE x [<!ENTITY a "aaaa">]><x xmlns="{MAIN}">&a;</x>'
    )
    path = packed(tmp_path / "a.xlsx", "<row/>", more={member: declared.encode(encoding)})
    parsed: list[object] = []
    iterparse = ET.iterparse

    def watched(member: sheet._Member, events: tuple[Literal["start", "end"], ...]) -> object:
        parsed.append(member.name)
        return iterparse(member, events)

    monkeypatch.setattr(ET, "iterparse", watched)

    with pytest.raises(DumpUnreadable, match="declares a document type"):
        list(rows(path))
    assert member not in parsed


def test_too_many_rows_or_columns_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sheet, "ROW_LIMIT", 2)
    path = packed(tmp_path / "rows.xlsx", "<row/>" * 3)
    with pytest.raises(DumpUnreadable, match=r"rows\.xlsx has more than 2 rows"):
        list(rows(path))

    last = '<row><c r="CV1"><v>1</v></c><c r="CW1" s="1"/></row>'  # an empty cell past the last is no column
    assert [len(row) for row in rows(packed(tmp_path / "last.xlsx", last))] == [100]
    for past in ('<c r="CW1"><v>1</v></c>', '<c r="CV1"/><c><v>1</v></c>', '<c r="ZZZZZ1"><v>1</v></c>'):
        with pytest.raises(DumpUnreadable, match="a cell past column 100"):
            list(rows(packed(tmp_path / "columns.xlsx", f"<row>{past}</row>")))


@pytest.mark.parametrize(
    "row", ['<row><c t="s"><v>1</v></c></row>', '<row><c t="s"><v>x</v></c></row>', "<row><c>"]
)
def test_a_broken_sheet_is_refused(tmp_path: Path, row: str) -> None:
    texts = f'<sst xmlns="{MAIN}"><si><t>Geheimwort</t></si></sst>'

    with pytest.raises(DumpUnreadable, match=r"a\.xlsx") as refused:
        list(rows(packed(tmp_path / "a.xlsx", row, more={"xl/sharedStrings.xml": texts})))
    assert "Geheimwort" not in str(refused.value)


def test_what_is_no_workbook_is_refused(tmp_path: Path) -> None:
    page = tmp_path / "page.xlsx"
    page.write_text("<html>", encoding="utf-8")
    cut = workbook(tmp_path / "cut.xlsx", [["a"]])
    cut.write_bytes(cut.read_bytes()[:-30])
    other = tmp_path / "other.xlsx"
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("a.txt", "a")
    packed_otherwise = tmp_path / "bzip2.xlsx"
    whole = workbook(tmp_path / "whole.xlsx", [["a"]])
    with (
        zipfile.ZipFile(whole) as archive,
        zipfile.ZipFile(packed_otherwise, "w", zipfile.ZIP_BZIP2) as again,
    ):
        for name in archive.namelist():
            again.writestr(name, archive.read(name))

    for path in (page, cut, other, packed_otherwise):
        with pytest.raises(DumpUnreadable, match=path.name):
            list(rows(path))


def _whole(folder: Path) -> tuple[Path, str]:
    return packed(folder / "a.xlsx", "<row><c><v>1</v></c></row>"), "xl/worksheets/sheet1.xml"


def test_a_sheet_named_from_the_root_is_found(tmp_path: Path) -> None:
    path, _ = _whole(tmp_path)
    name = "xl/_rels/workbook.xml.rels"
    with zipfile.ZipFile(path) as archive:
        related = archive.read(name).decode().replace('Target="', 'Target="/xl/')

    assert list(rows(packed(path, "<row><c><v>1</v></c></row>", more={name: related}))) == [("1",)]


@pytest.mark.parametrize(
    "content",
    [b"no XML", b'<?xml version="1.0" encoding="shift_jis"?><a/>',
     b'<?xml version="1.0" encoding="x"?><a/>'],
    ids=["no-xml", "several-bytes-a-sign", "unknown-encoding"],
)  # fmt: skip
def test_a_member_no_parser_reads_is_refused(tmp_path: Path, content: bytes) -> None:
    path = packed(tmp_path / "a.xlsx", "", more={"xl/worksheets/sheet1.xml": content})

    with pytest.raises(DumpUnreadable, match=r"a\.xlsx is no spreadsheet"):
        list(rows(path))


def test_an_encrypted_or_damaged_member_is_refused(tmp_path: Path) -> None:
    path, name = _whole(tmp_path)
    whole = path.read_bytes()
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo(name)
    data = info.header_offset + 30 + len(name)
    flags = whole.rindex(name.encode()) - 46 + 8  # in the member's entry of the directory

    for place, byte in ((data, 0xFF), (flags, 0x01)):
        path.write_bytes(whole[:place] + bytes([byte]) + whole[place + 1 :])
        with pytest.raises(DumpUnreadable, match=r"a\.xlsx is no spreadsheet"):
            list(rows(path))
