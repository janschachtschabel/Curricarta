"""Spreadsheets as Excel writes them, small and invented: what the tests of their readers build."""

import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from xml.sax.saxutils import escape

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELATED = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"

Cell = str | int | None  # a text, a number, nothing


def workbook(path: Path, *sheets: Sequence[Sequence[Cell]]) -> Path:
    """The workbook of ``sheets`` at ``path``: its texts shared, its numbers as they are."""
    texts: list[str] = []

    def cell(name: str, value: Cell) -> str:
        if value is None:
            return ""
        if isinstance(value, int):
            return f'<c r="{name}"><v>{value}</v></c>'
        texts.append(value)
        return f'<c r="{name}" t="s"><v>{len(texts) - 1}</v></c>'

    made = [
        "".join(
            f'<row r="{number}">'
            + "".join(cell(f"{chr(65 + column)}{number}", value) for column, value in enumerate(row))
            + "</row>"
            for number, row in enumerate(sheet, start=1)
        )
        for sheet in sheets
    ]
    shared = "".join(f"<si><t>{escape(text)}</t></si>" for text in texts)
    return packed(path, *made, more={"xl/sharedStrings.xml": f'<sst xmlns="{MAIN}">{shared}</sst>'})


def packed(path: Path, *sheets: str, more: Mapping[str, str | bytes] | None = None) -> Path:
    """The workbook whose sheets hold these rows, given as XML, with the members of ``more`` beside or in
    place of its own. The sheets' files are numbered from the last: their order is the workbook's to say."""
    count = len(sheets)
    listed = "".join(f'<sheet name="S{i}" sheetId="{i}" r:id="r{i}"/>' for i in range(count))
    related = "".join(
        f'<Relationship Id="r{i}" Type="t" Target="worksheets/sheet{count - i}.xml"/>' for i in range(count)
    )
    members: dict[str, str | bytes] = {
        "xl/workbook.xml": (
            f'<workbook xmlns="{MAIN}" xmlns:r="{RELATED}"><sheets>{listed}</sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PACKAGE}">{related}</Relationships>',
    }
    for i, rows in enumerate(sheets):
        members[f"xl/worksheets/sheet{count - i}.xml"] = (
            f'<worksheet xmlns="{MAIN}"><sheetData>{rows}</sheetData></worksheet>'
        )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in (members | dict(more or {})).items():
            archive.writestr(name, content)
    return path
