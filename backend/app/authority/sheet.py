"""The rows of a spreadsheet (.xlsx), as text, read with the standard library (plan M3c B3): the KldB's files
are a few tables, and a library for them stands in the converter's image alone.

A sheet is read as it is asked for, a row at a time; its shared texts are held whole. The files are pinned
(app/authority/files.py), and still nothing of theirs is taken at its word: a member is unpacked in blocks and
what comes out is counted, whatever size the archive states, rows and columns have a limit, and a member that
declares a document type is refused before ElementTree meets it - that resolves no external entity, but it
does expand internal ones. DumpUnreadable names the file, never what a cell holds.
"""

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Final
from xml.parsers import expat

from app.authority.files import DumpUnreadable

MEMBER_LIMIT: Final = 50_000_000  # bytes, unpacked
ROW_LIMIT: Final = 200_000
COLUMN_LIMIT: Final = 100

_BLOCK: Final = 65_536
# zipfile unpacks these a block at a time; what it reads of a BZIP2 or LZMA member, without a limit
_PACKED_WITH: Final = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
_MAIN: Final = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RELATED_BY: Final = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_RELATIONSHIP: Final = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_TEXTS: Final = "xl/sharedStrings.xml"
_STYLES: Final = "xl/styles.xml"
_REFERENCE = re.compile(r"([A-Z]{1,3})[0-9]{1,7}")
# In a number format: a text of its own, a sign escaped, one left as wide as another, one that fills the cell,
# a colour or a language, and the signs that stand for themselves
_BESIDE = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]<>=]*\]|[ ()+-]')
_ZEROS = re.compile(r"0{2,20}")  # what is left of one that shows a code's leading zeros
_ESCAPED = re.compile(r"_x([0-9A-Fa-f]{4})_")
_NUMBER = re.compile(r"[0-9]+")
# What zipfile, zlib and expat raise for the file's own bytes; NotImplementedError and RuntimeError are
# zipfile's for a feature it lacks and an encrypted member, LookupError and ValueError are of an encoding
# nobody knows, or expat does not read, and of a name in none
_UNREADABLE: Final = (
    zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, LookupError,
    ValueError, ET.ParseError, expat.ExpatError,
)  # fmt: skip


class BareNumber(str):
    """A whole number whose format does not say how many digits it shows: if it is a code, leading zeros of it
    may be lost, and the file cannot tell."""


def sheet_count(path: Path) -> int:
    """How many sheets the workbook at ``path`` has."""
    try:
        with zipfile.ZipFile(path) as archive:
            return len(_sheets(archive))
    except _UNREADABLE as error:
        raise _no_spreadsheet(path) from error


def rows(path: Path, *, sheet: int = 0) -> Iterator[tuple[str, ...]]:
    """The rows of a sheet, the first where none is named, each up to its last cell that is not empty; an
    empty cell before it, or one with an error, is "". The space around a text is left out. A number is the
    text the file has for it, with the leading zeros its format shows, else a BareNumber where it is whole; a
    row the file leaves out is not told."""
    try:
        with zipfile.ZipFile(path) as archive:
            sheets = _sheets(archive)
            if sheet >= len(sheets):
                raise DumpUnreadable(f"{path.name} has no sheet {sheet + 1}")
            texts = [_text(item) for item in _elements(archive, _TEXTS, "si")]
            widths = _widths(archive)
            values: list[str] = []
            column, count = -1, 0
            for element in _elements(archive, sheets[sheet], "c", "row"):  # a row ends after its cells
                if element.tag == f"{_MAIN}row":
                    count += 1
                    if count > ROW_LIMIT:
                        raise DumpUnreadable(f"{path.name} has more than {ROW_LIMIT} rows in a sheet")
                    yield tuple(values)
                    values, column = [], -1
                    continue
                reference = element.get("r")
                column = column + 1 if reference is None else _column(path, reference)
                if not (value := _value(path, element, texts, widths)):
                    continue
                if column >= COLUMN_LIMIT:
                    raise DumpUnreadable(f"{path.name} has a cell past column {COLUMN_LIMIT}")
                values.extend([""] * (column + 1 - len(values)))
                values[column] = value
    except _UNREADABLE as error:
        raise _no_spreadsheet(path) from error


def _no_spreadsheet(path: Path) -> DumpUnreadable:
    return DumpUnreadable(f"{path.name} is no spreadsheet that can be read")


def _sheets(archive: zipfile.ZipFile) -> list[str]:
    """The members the sheets are, in the workbook's order: their numbers say nothing of it."""
    targets = {
        related.get("Id"): posixpath.normpath(posixpath.join("/xl", related.get("Target", ""))).lstrip("/")
        for related in _elements(archive, "xl/_rels/workbook.xml.rels", _RELATIONSHIP)
    }
    # KeyError, a LookupError, where the workbook names a sheet that is nowhere
    found = [targets[sheet.get(_RELATED_BY)] for sheet in _elements(archive, "xl/workbook.xml", "sheet")]
    for name in found:
        archive.getinfo(name)
    if not found:
        raise zipfile.BadZipFile("no sheet")
    return found


def _widths(archive: zipfile.ZipFile) -> list[int]:
    """How many digits a number of each cell style shows at least; 0 where its format is another."""
    formats: dict[str | None, int] = {}
    for style in _elements(archive, _STYLES, "numFmt", "cellXfs"):
        if style.tag == f"{_MAIN}numFmt":
            # the first section is that of numbers above zero, unless a condition, left in brackets, says else
            shown = _BESIDE.sub("", style.get("formatCode", ""))
            digits = shown.split(";")[0]
            says = "[" not in shown and _ZEROS.fullmatch(digits)
            formats[style.get("numFmtId")] = len(digits) if says else 0
        else:
            return [formats.get(each.get("numFmtId"), 0) for each in style.iterfind(f"{_MAIN}xf")]
    return []


def _column(path: Path, reference: str) -> int:
    """0 for A; the reference has three letters at most, as Excel's last column does."""
    if (found := _REFERENCE.fullmatch(reference)) is None:
        raise DumpUnreadable(f"{path.name} has a cell past column {COLUMN_LIMIT} or without a place")
    index = 0
    for letter in found[1]:
        index = index * 26 + ord(letter) - ord("A") + 1
    return index - 1


def _value(path: Path, cell: ET.Element, texts: list[str], widths: list[int]) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        inline = cell.find(f"{_MAIN}is")
        return "" if inline is None else _text(inline)
    value = cell.findtext(f"{_MAIN}v", "").strip()
    if not value or kind == "e":
        return ""
    if kind == "s":
        if not _NUMBER.fullmatch(value) or len(value) > 9 or int(value) >= len(texts):
            raise DumpUnreadable(f"{path.name} names a shared text it does not have")
        return texts[int(value)]
    if kind == "n" and _NUMBER.fullmatch(value):
        style = cell.get("s", "0")
        known = _NUMBER.fullmatch(style) and len(style) <= 9 and int(style) < len(widths)
        width = widths[int(style)] if known else 0
        return value.zfill(width) if width else BareNumber(value)
    return _unescaped(value).strip()


def _text(element: ET.Element) -> str:
    """A text and its runs; not the reading aid (rPh) that may stand beside them."""
    parts = (*element.iterfind(f"{_MAIN}t"), *element.iterfind(f"{_MAIN}r/{_MAIN}t"))
    return "".join(_unescaped(part.text or "") for part in parts).strip()


def _unescaped(text: str) -> str:
    """``text`` with the signs Excel writes as _x000D_; one no text can hold in the store falls away."""

    def sign(found: re.Match[str]) -> str:
        code = int(found[1], 16)
        return "" if code == 0 or 0xD800 <= code <= 0xDFFF else chr(code)

    return _ESCAPED.sub(sign, text)


def _elements(archive: zipfile.ZipFile, name: str, *tags: str) -> Iterator[ET.Element]:
    """The elements of a member that have one of ``tags`` (of the spreadsheet's own names, where none is
    given), as they end, each forgotten as the next is asked for, and all outside them as it ends; none where
    the archive lacks a member it may lack."""
    if name in (_TEXTS, _STYLES) and name not in archive.NameToInfo:
        return
    wanted = {tag if tag.startswith("{") else f"{_MAIN}{tag}" for tag in tags}
    with _Member(archive, name) as member:
        _refuse_doctype(member)
    with _Member(archive, name) as member:
        around: list[ET.Element] = []
        within = 0  # how many of those around are wanted
        # a member that declares a document type, and so any entity, was refused above
        for event, element in ET.iterparse(member, ("start", "end")):  # noqa: S314
            if event == "start":
                around.append(element)
                within += element.tag in wanted
                continue
            around.pop()
            if element.tag in wanted:
                within -= 1
                yield element
            elif within:
                continue
            if around:
                around[-1].clear()


class _Member:
    """A member read in blocks: what comes out is counted, the size the archive states is not asked."""

    def __init__(self, archive: zipfile.ZipFile, name: str) -> None:
        info = archive.getinfo(name)
        if info.compress_type not in _PACKED_WITH:
            raise NotImplementedError("a member packed another way")
        self.name = name
        self._file = Path(archive.filename or "").name
        self._opened = archive.open(info)
        self._read = 0

    def __enter__(self) -> "_Member":
        return self

    def __exit__(self, *_: object) -> None:
        self._opened.close()

    def read(self, size: int = _BLOCK) -> bytes:
        block = self._opened.read(min(size, _BLOCK) if size > 0 else _BLOCK)
        self._read += len(block)
        if self._read > MEMBER_LIMIT:
            raise DumpUnreadable(f"{self._file}: {self.name} unpacks to more than {MEMBER_LIMIT} bytes")
        return block


class _Seen(Exception):
    """The first element: no document type can come after it."""


def _refuse_doctype(member: _Member) -> None:
    """Refuse a member that declares a document type. Asked of expat itself, which reads it in whatever
    encoding it tells, up to its first element."""

    def declared(*_: object) -> None:
        raise DumpUnreadable(f"{member._file}: {member.name} declares a document type")

    def seen(*_: object) -> None:
        raise _Seen

    checker = expat.ParserCreate()
    checker.StartDoctypeDeclHandler = declared
    checker.StartElementHandler = seen
    try:
        while block := member.read():
            checker.Parse(block)
        checker.Parse(b"", True)
    except _Seen:
        return
