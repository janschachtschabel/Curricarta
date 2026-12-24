"""ESCO's skills, occupations and ISCO groups, out of its German CSV files (plan M3c B3), as entries for
app/db/authority.py.

Read by the names of the columns, which are known, not proven, until the files are pinned (plan M3c K1): one
that is missing ends the reading. An entry no release takes is left out and counted, in one line of the log at
the end; neither that nor a DumpUnreadable says what an entry is called.
"""

import csv
import logging
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Final

from app.authority.files import Dump, DumpUnreadable
from app.db.authority import Entry
from app.db.concepts import LABEL_LIMIT

log = logging.getLogger(__name__)

IRI_PREFIX: Final = "http://data.europa.eu/esco/"
DESCRIPTION_LIMIT: Final = 10_000  # as the migration authority has it

# The files by their name, in whatever folder the list has them, the kind of their entries, and the column of
# an entry's code. An occupation's is its ISCO group: its own (``code``) goes on where that ends
_FILES: Final = (
    ("skills_de.csv", "skill", None),
    ("occupations_de.csv", "occupation", "iscoGroup"),
    ("ISCOGroups_de.csv", "isco", "code"),
)
_COLUMNS: Final = ("conceptUri", "preferredLabel", "altLabels", "description")
_IRI = re.compile(re.escape(IRI_PREFIX) + r"[A-Za-z0-9._~/-]{1,400}")
_CODES: Final = {"occupation": re.compile(r"[0-9]{4}"), "isco": re.compile(r"[0-9]{1,4}")}


def read_esco(folder: Path, dump: Dump) -> Iterator[Entry]:
    """The entries of the files ``dump`` lists, under ``folder``. A skill and an occupation are named by their
    IRI, an ISCO group by its code, as the KldB's key names it. Of two with one name the first counts."""
    named: set[str] = set()
    read: Counter[str] = Counter()
    amiss: Counter[str] = Counter()
    for name, kind, code_column in _FILES:
        for entry in _read(_path(folder, dump, name), kind, code_column, amiss):
            if entry.id in named:
                amiss["twice"] += 1
                continue
            named.add(entry.id)
            read[kind] += 1
            yield entry
    log.info(
        "esco read: %d skills, %d occupations, %d ISCO groups; "
        "%d left out for their label, %d as named before, %d groups without a code; "
        "%d descriptions cut, %d occupations without a group",
        read["skill"], read["occupation"], read["isco"],
        amiss["label"], amiss["twice"], amiss["isco"], amiss["description"], amiss["occupation"],
    )  # fmt: skip


def _path(folder: Path, dump: Dump, name: str) -> Path:
    for file in dump.files:
        if PurePosixPath(file.path).name == name:
            return folder / file.path
    raise DumpUnreadable(f"the dump of {dump.source} lists no file {name}")


def _read(path: Path, kind: str, code_column: str | None, amiss: Counter[str]) -> Iterator[Entry]:
    columns = _COLUMNS if code_column is None else (*_COLUMNS, code_column)
    for line, (iri, label, others, description, *codes) in _records(path, columns):
        if _IRI.fullmatch(iri) is None:
            raise DumpUnreadable(f"{path.name}, line {line}: its conceptUri is none under {IRI_PREFIX}")
        if not label or len(label) > LABEL_LIMIT or "\0" in label + others + description:
            amiss["label"] += 1
            continue
        code = codes[0] if codes and _CODES[kind].fullmatch(codes[0]) else None
        if codes and code is None:
            amiss[kind] += 1
            if kind == "isco":  # it has no name but its code
                continue
        if len(description) > DESCRIPTION_LIMIT:
            amiss["description"] += 1
            description = description[:DESCRIPTION_LIMIT].rstrip()
        alternatives = dict.fromkeys(other.strip() for other in others.split("\n"))
        yield Entry(
            id=code if kind == "isco" and code else iri, kind=kind, label=label,
            description=description or None, code=code, same_as=None, ambiguous=False,
            alternatives=tuple(other for other in alternatives if other and other != label),
        )  # fmt: skip


def _records(path: Path, columns: tuple[str, ...]) -> Iterator[tuple[int, list[str]]]:
    """The fields of ``columns`` in each record, without the space around them, and the line it ends on."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as opened:
            reader = csv.reader(opened, strict=True)  # strict: a quote left open at the end is told
            try:
                head = next(reader, [])
                places = _places(path, head, columns)
                line = 0
                for record in reader:
                    if not record:
                        continue
                    line = reader.line_num
                    if len(record) != len(head):
                        raise DumpUnreadable(
                            f"{path.name}, line {line}: {len(record)} fields, not {len(head)}"
                        )
                    yield line, [record[place].strip() for place in places]
            except csv.Error as error:  # its text names a rule, not what the line holds
                raise DumpUnreadable(f"{path.name}, line {reader.line_num}: {error}") from error
    except UnicodeDecodeError as error:
        raise DumpUnreadable(f"{path.name} is no CSV file that can be read: it is not in UTF-8") from error
    if not line:
        raise DumpUnreadable(f"{path.name} has no record under its head")


def _places(path: Path, head: list[str], columns: tuple[str, ...]) -> list[int]:
    if missing := [column for column in columns if column not in head]:
        raise DumpUnreadable(f"{path.name} has no column {', '.join(missing)}")
    if doubled := [column for column in columns if head.count(column) > 1]:
        raise DumpUnreadable(f"{path.name} has the column {', '.join(doubled)} twice")
    return [head.index(column) for column in columns]
