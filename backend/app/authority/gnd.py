"""The subject headings (Sachbegriffe) and places (Geografika) of the GND (plan M3c B2), read from the DNB's
Turtle dumps line by line, as the DNB writes them: a record begins with its subject at a line's start, its
statements follow on lines that begin with a space, and a list goes on after a line that ends with a comma. A
parser of all Turtle would hold the whole graph. A literal over several lines is not read: its record counts
as unreadable. What stands in brackets, a node within the record, is passed over.

The GND writes a qualifier in angle brackets, "Wort <Zusatz>"; here it is in parentheses, as Wikipedia
has it and the labels are compared (app/domain/alignment.py). It writes umlauts in two signs and marks what
sorting passes by, an article mostly, with two control signs: here they are composed, and without the marks.
"""

import logging
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from app.authority.dump_lines import Count, entry_label, lines, named
from app.authority.files import Dump, DumpUnreadable
from app.db.authority import Entry
from app.domain.text import storable

log = logging.getLogger(__name__)

FILES: Final = (("sachbegriff", "subject"), ("geografikum", "place"))  # a part of the name, the kind in it

_GND: Final = b"<https://d-nb.info/gnd/"
_RECORD = re.compile(re.escape(_GND) + rb"([0-9X-]+)>(?:\s+(.*))?")
_ABOUT = re.compile(re.escape(_GND) + rb"[0-9X-]+[/#][^>]*>")
_PREFERRED: Final = b"gndo:preferredNameFor"
_VARIANT: Final = b"gndo:variantNameFor"
_QID = re.compile(rb"<https?://www\.wikidata\.org/entity/(Q[1-9][0-9]{0,15})>")
_STRING: Final = rb'"((?:[^"\\]++|\\.)*+)"(?:@[A-Za-z0-9-]+)?'
_STRINGS = re.compile(_STRING)
_LIST = re.compile(_STRING + rb"(?:\s*,\s*" + _STRING + rb")*+\s*[,;.]")
# What may hold a bracket that is no structure: a literal in three quotes or in one, an IRI
_VALUE = re.compile(rb'"""(?:[^"\\]++|\\.|""?(?!"))*+"""|"(?:[^"\\]++|\\.)*+"|<[^<>"\s]*+>')
_ESCAPED_SIGN = re.compile(rb"\\.")
_ESCAPE = re.compile(r"\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|.)")
_ESCAPED: Final = {
    "t": "\t", "b": "\b", "n": "\n", "r": "\r", "f": "\f", '"': '"', "'": "'", "\\": "\\",
}  # fmt: skip
_QUALIFIER = re.compile(r" <([^<>]+)>")
_UNSORTED: Final = {0x98: None, 0x9C: None}  # the marks around what sorting passes by

# A limit above any literal to be expected: quotes that open none pass over all up to the next such ones
LITERAL_LINES: Final = 1000


@dataclass
class _Record:
    number: str
    line: int  # where it begins
    readable: bool = True
    preferred: list[str] = field(default_factory=list)
    variants: list[str] = field(default_factory=list)
    items: set[str] = field(default_factory=set)


def read_gnd(folder: Path, dump: Dump) -> Iterator[Entry]:
    """An entry for each record; what was left out is logged at the end. ``same_as`` is the Wikidata item the
    record names, None where it names several.

    A number that comes again, after another record or in the other file, is passed over and counted: the
    first entry holds. For that the numbers are held in memory, some 85 bytes each. DumpUnreadable where a
    file is cut short, has no record or too many unreadable ones (``Count``) - it shows after
    the file's entries: whoever takes them commits when the reading has ended."""
    files = [(named(folder, dump, part), kind) for part, kind in FILES]
    seen: set[str] = set()
    linked = several = again = unreadable = 0
    for path, kind in files:
        count = Count(path.name, "records")
        for record in _records(path, count):
            count.read += 1
            if record.number in seen:
                again += 1
                continue
            try:
                label = entry_label(_label(record))
            except ValueError:
                count.miss(record.line)
                continue
            item = next(iter(record.items)) if len(record.items) == 1 else None
            seen.add(record.number)
            linked += item is not None
            several += len(record.items) > 1
            yield Entry(
                record.number, kind, label, None, None, item, False, (*record.preferred[1:], *record.variants)
            )
        count.check()
        if count.unreadable == count.read:
            raise DumpUnreadable(f"{path.name} holds no record")
        unreadable += count.unreadable
    log.info(
        "gnd read: %d entries, %d of them with a Wikidata item, %d with several and so none; "
        "left out: %d records of a number named before, %d unreadable ones",
        len(seen), linked, several, again, unreadable,
    )  # fmt: skip
    if not linked + several:
        log.warning("gnd read: no record names a Wikidata item; are the links of another form?")


def _label(record: _Record) -> str:
    """The record's name; ValueError where a line of it cannot be read or it has none, as every record of the
    GND has: names under a predicate this reader does not know must not pass."""
    if not (record.readable and record.preferred):
        raise ValueError("a record that cannot be read")
    return record.preferred[0]


def _records(path: Path, count: Count) -> Iterator[_Record]:
    """The records of a file, each once: its blocks may be parted by one of another subject, such as the
    block about it."""
    record: _Record | None = None
    inside = more = False  # in a block of the record; in a list that goes on
    quoted = 0  # the line a literal that goes on began in
    depth = 0  # of the brackets around a line of the record
    predicate = last = b""
    for number, line in lines(path):
        if line is None:
            if inside and record is not None:  # counted as that record
                record.readable = False
            else:
                count.read += 1
                count.miss(number)
            continue
        text = line.strip()
        if not quoted and (not text or text.startswith(b"#")):
            continue
        last = text
        if quoted:
            if number - quoted >= LITERAL_LINES:
                raise DumpUnreadable(
                    f"{path.name}: the literal of line {quoted} goes on over more than {LITERAL_LINES} lines"
                )
            quoted = 0 if _turns(text) else quoted
            continue
        quoted = number if _turns(text) else 0
        if not line[:1].isspace():
            if record is not None and depth:
                record.readable = False
            more, depth = False, 0
            inside = (subject := _RECORD.fullmatch(text)) is not None
            if subject is None:
                if text.startswith(_GND) and not _ABOUT.match(text):  # a record whose number cannot be read
                    count.read += 1
                    count.miss(number)
                continue
            if record is None or record.number != subject[1].decode():
                if record is not None:
                    yield record
                record = _Record(subject[1].decode(), number)
            text = subject[2] or b""
        if not inside or record is None:
            continue
        if quoted:
            record.readable = False
            continue
        if depth or b"[" in text:
            within, bare = depth > 0, _VALUE.sub(b"", text)
            depth += bare.count(b"[") - bare.count(b"]")
            if within:
                more = text.endswith(b",")
                continue
        if not more:
            predicate, _, text = text.partition(b" ")
        more = text.endswith(b",")
        if predicate == b"owl:sameAs":
            record.items.update(item.decode() for item in _QID.findall(text))
        elif predicate.startswith((_PREFERRED, _VARIANT)):
            names = record.preferred if predicate.startswith(_PREFERRED) else record.variants
            try:
                names.extend(_names(text))
            except ValueError:  # an encoding other than UTF-8 is one too
                record.readable = False
    if quoted or depth or not last.endswith(b"."):
        raise DumpUnreadable(f"{path.name} ends within a statement")
    if record is not None:
        yield record


def _turns(text: bytes) -> bool:
    """Whether a literal in three quotes begins on this line, or ends on it, and goes on beyond.
    An escaped sign leaves one in its place, or the quotes beside it would become neighbours."""
    return b'"""' in text and _ESCAPED_SIGN.sub(b"_", text).count(b'"""') % 2 == 1


def _names(text: bytes) -> list[str]:
    """The strings of a list, or of its part on one line; ValueError where it is none."""
    if _LIST.fullmatch(text.strip()) is None:
        raise ValueError("not a list of strings")
    return [_QUALIFIER.sub(r" (\1)", _unescaped(each.decode("utf-8"))) for each in _STRINGS.findall(text)]


def _unescaped(text: str) -> str:
    """What a Turtle string says, composed and without the marks of sorting; ValueError for an escape Turtle
    has not, or a sign the store takes not."""

    def one(found: re.Match[str]) -> str:
        code = found[1]
        if len(code) > 1:
            return chr(int(code[1:], 16))
        if code not in _ESCAPED:
            raise ValueError("no escape of Turtle")
        return _ESCAPED[code]

    text = unicodedata.normalize("NFC", _ESCAPE.sub(one, text).translate(_UNSORTED))
    storable(text)
    return text
