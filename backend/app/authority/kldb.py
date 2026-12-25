"""The KldB's occupations and its key to ISCO, out of three spreadsheets of the Bundesagentur (plan M3c B3),
as entries and relations for app/db/authority.py: the codes of five digits from the systematic directory, the
names of occupations from the directory of these, as alternatives of their code, and the ISCO groups a code
leads to.

A table is found by the words of its head, not by a row's number, in every sheet that has the same: these are
one table in parts. All else around it is passed by. What no release takes is left out and counted, in a
line of the log at the end of each of the two readings; neither that nor a DumpUnreadable says what a cell
holds.
"""

import logging
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

from app.authority.files import Dump, DumpUnreadable
from app.authority.sheet import BareNumber, rows, sheet_count
from app.db.authority import Entry, Relation
from app.db.concepts import LABEL_LIMIT

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Table:
    """A file by its name, in whatever folder the list has it, and its columns, the code first: each is the
    first cell of the head, not taken yet, that begins with its word, in small letters: a sheet of contents
    has the words within its sentences."""

    file: str
    columns: tuple[str, ...]


# The one place that says how the files are laid out, under these names in the list. The systematic directory
# has the same codes twice, with long names on one sheet and short ones on the next: the long are read
SYSTEMATIC: Final = Table("systematic.xlsx", ("kldb", "langbezeichnung"))
NAMES: Final = Table("names.xlsx", ("kldb", "berufsbenennung"))
KEY: Final = Table("key-isco08.xlsx", ("kldb", "isco", "schwerpunkt"))

_KLDB = re.compile(r"[0-9]{5}")
_ISCO = re.compile(r"[0-9]{4}")


def read_kldb(folder: Path, dump: Dump) -> tuple[Iterator[Entry], Iterator[Relation]]:
    """The entries and the relations of the files ``dump`` lists, under ``folder``; each is read as it is
    asked for, whichever comes first. The names and the key, some ten thousand rows, are held meanwhile."""
    return _entries(folder, dump), _relations(folder, dump)


def _entries(folder: Path, dump: Dump) -> Iterator[Entry]:
    """One for each code; of two rows with one code the first counts."""
    amiss: Counter[str] = Counter()
    sheets: list[str] = []
    names: dict[str, dict[str, None]] = {}  # of each code, in the file's order
    for code, name in _table(_path(folder, dump, NAMES), NAMES, sheets):
        if _shortened(code, 5):
            amiss["short"] += 1
        elif _KLDB.fullmatch(code) is None:
            amiss["uncoded"] += 1
        elif not name:
            amiss["unnamed"] += 1
        else:
            names.setdefault(code, {})[name] = None
    if not names:
        raise _no_code(NAMES)
    read: set[str] = set()
    for code, label in _table(_path(folder, dump, SYSTEMATIC), SYSTEMATIC, sheets):
        if _shortened(code, 5):
            amiss["short"] += 1
        elif _KLDB.fullmatch(code) is None:
            amiss["level"] += 1
        elif code in read:
            amiss["twice"] += 1
        elif not label or len(label) > LABEL_LIMIT:
            amiss["label"] += 1
        else:
            read.add(code)
            yield Entry(
                id=code, kind="kldb", label=label, description=None, code=code, same_as=None, ambiguous=False,
                alternatives=tuple(name for name in names.get(code, ()) if name != label),
            )  # fmt: skip
    if not read:
        raise _no_code(SYSTEMATIC)
    log.info(
        "kldb read: %d entries; %d rows of other levels, %d left out for their label, %d as named before; "
        "%d names without a code, %d codes without a name, %d names of a code that is no entry; "
        "read were %s; "
        "%d numbers of fewer digits than a code, their zeros perhaps lost",
        len(read), amiss["level"], amiss["label"], amiss["twice"], amiss["uncoded"], amiss["unnamed"],
        sum(len(of_code) for code, of_code in names.items() if code not in read), ", ".join(sheets),
        amiss["short"],
    )  # fmt: skip


def _relations(folder: Path, dump: Dump) -> Iterator[Relation]:
    """From each code to its groups: the main one first, the others as they come in the file."""
    amiss: Counter[str] = Counter()
    sheets: list[str] = []
    groups: dict[str, dict[str, bool]] = {}  # of each code, whether it is the main one
    for kldb, isco, main in _table(_path(folder, dump, KEY), KEY, sheets):
        if _shortened(kldb, 5) or _shortened(isco, 4):
            amiss["short"] += 1
            continue
        if _KLDB.fullmatch(kldb) is None or _ISCO.fullmatch(isco) is None:
            amiss["uncoded"] += 1
            continue
        of_code = groups.setdefault(kldb, {})
        amiss["twice"] += isco in of_code
        of_code[isco] = of_code.get(isco, False) or main == "1"
    if not groups:
        raise _no_code(KEY)
    for kldb, of_code in groups.items():
        amiss["mains"] += len(of_code) > 1 and sum(of_code.values()) != 1
        for rank, isco in enumerate(sorted(of_code, key=of_code.__getitem__, reverse=True), start=1):
            yield Relation(kldb, isco, rank)
    log.info(
        "the key of kldb to isco read: %d relations; %d rows left out without both codes, %d as named "
        "before; %d codes of several groups without one main group; "
        "read were %s; "
        "%d numbers of fewer digits than a code, their zeros perhaps lost",
        sum(map(len, groups.values())), amiss["uncoded"], amiss["twice"], amiss["mains"], ", ".join(sheets),
        amiss["short"],
    )  # fmt: skip


def _path(folder: Path, dump: Dump, table: Table) -> Path:
    for file in dump.files:
        if PurePosixPath(file.path).name == table.file:
            return folder / file.path
    raise DumpUnreadable(f"the dump of {dump.source} lists no file {table.file}")


def _shortened(cell: str, digits: int) -> bool:
    """Whether the cell is a number that may be a code without its leading zeros: counted, never guessed."""
    return isinstance(cell, BareNumber) and len(cell) < digits


def _no_code(table: Table) -> DumpUnreadable:
    return DumpUnreadable(f"{table.file} has no code of five digits, with what belongs to it, under its head")


def _table(path: Path, table: Table, sheets: list[str]) -> Iterator[tuple[str, ...]]:
    """The cells of the table's columns in each row under its head, of every sheet that has one; a row empty
    in all of them is passed by. The head is the last row that can be it before the first code of five digits:
    a title may have its words too. A sheet with another head is another table, and ends the reading;
    one without any is passed by. ``sheets`` is told how many were read of how many, as a new edition may
    have a part of the table under another head."""
    first: tuple[str, ...] | None = None  # the head of the first sheet that has one
    count, read = sheet_count(path), 0
    for sheet in range(count):
        head: tuple[str, ...] = ()
        places: list[int] = []
        before: list[tuple[str, ...]] = []  # under the head, until the first code
        coded = False
        for row in rows(path, sheet=sheet):
            if not coded and (found := _places(row, table)) is not None:
                head, places, before = tuple(cell.casefold() for cell in row), found, []
                continue
            cells = tuple(row[place] if place < len(row) else "" for place in places)
            if not any(cells):
                continue
            if not coded and _KLDB.fullmatch(cells[0]) is None:
                before.append(cells)
                continue
            if not coded:
                first, coded = _same_head(path, sheet, first, head), True
                yield from before
            yield cells
        read += bool(head)
        if head and not coded:
            first = _same_head(path, sheet, first, head)
            yield from before
    if first is None:
        wanted = ", ".join(table.columns)
        raise DumpUnreadable(f"{path.name} has no row that heads its columns: {wanted}")
    sheets.append(f"{read} of {count} sheets of {path.name}")


def _same_head(
    path: Path, sheet: int, first: tuple[str, ...] | None, head: tuple[str, ...]
) -> tuple[str, ...]:
    if first is not None and head != first:
        raise DumpUnreadable(
            f"{path.name}, sheet {sheet + 1}: its head is not that of the table's first sheet"
        )
    return head


def _places(row: tuple[str, ...], table: Table) -> list[int] | None:
    """Where the table's columns are, if ``row`` is its head."""
    places: list[int] = []
    for word in table.columns:
        for place, cell in enumerate(row):
            if place not in places and cell.casefold().startswith(word):
                places.append(place)
                break
        else:
            return None
    return places
