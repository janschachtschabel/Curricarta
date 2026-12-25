"""The titles of the German Wikipedia by their Wikidata item (plan M3c B2), read from two tables of its dump:
``page_props`` has the item of a page and the mark of a disambiguation page, ``page`` the title.

Every page of the article namespace that has an item is an entry. A redirect too: Wikidata leads some items to
one on purpose, and its number is not that of the page it goes on to. Of an item two pages name, the page of
the lower id counts, the first in the dump: one that was moved keeps its id, the redirect it leaves has a new
one.

A title without an item is no entry, and nobody sees it later: some 2 million redirects, and a few thousand
articles and disambiguation pages. A second meaning of a word that stands under such a title alone is unknown
here.

The dump is read as MariaDB writes it, one tuple a line or all of a statement in one; none of it is run.
"""

import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from app.authority.dump_lines import Count, entry_label, lines, named
from app.authority.files import Dump, DumpUnreadable
from app.db.authority import Entry

log = logging.getLogger(__name__)

# A value as it stands in the dump: a string with its quotes, or what has none (a number, NULL). In bytes:
# page_props has values that are no text
_VALUE: Final = rb"(?:'(?:[^'\\]++|\\.)*+'|[^',()]++)"
_VALUES = re.compile(_VALUE, re.DOTALL)
_ROW = re.compile(rb"\s*\((" + _VALUE + rb"(?:," + _VALUE + rb")*+)\)\s*[,;]", re.DOTALL)
_COLUMN = re.compile(rb"\s+`(\w+)`")
_ESCAPE = re.compile(rb"\\(.)", re.DOTALL)
# any other sign after a backslash is itself
_ESCAPED: Final = {b"0": b"\0", b"n": b"\n", b"r": b"\r", b"t": b"\t", b"Z": b"\x1a"}

_ITEM: Final = b"'wikibase_item'"
_DISAMBIGUATION: Final = b"'disambiguation'"
_QID = re.compile(rb"'Q([1-9][0-9]{0,15})'")
_ARTICLES: Final = b"0"


def read_wikidata(folder: Path, dump: Dump) -> Iterator[Entry]:
    """An entry for each item of an article's page; what was left out is logged at the end.

    Held in memory is a number for each page that has an item: some 100 bytes, up to 210 while the map grows.
    DumpUnreadable where a file is cut short, is no such table or has too many unreadable rows (``Count``) -
    of ``page`` this shows after its entries: whoever takes them commits when the reading has ended."""
    props, page = named(folder, dump, "-page_props."), named(folder, dump, "-page.")
    of_props, of_pages = Count(props.name, "rows"), Count(page.name, "rows")
    items = _items(props, of_props)
    entries = disambiguations = elsewhere = without = again = 0
    for line, (page_id, namespace, title) in _rows(
        page, b"page", (b"page_id", b"page_namespace", b"page_title"), of_pages
    ):
        if not (page_id.isdigit() and namespace.isdigit()):
            of_pages.miss(line)
            continue
        if namespace != _ARTICLES:
            elsewhere += 1
            continue
        item, ambiguous = divmod(items.get(int(page_id), 0), 2)
        if not item:
            without += 1
            continue
        if -item in items:
            again += 1
            continue
        try:
            label = entry_label(_text(title).replace("_", " "))
        except ValueError:  # an encoding other than UTF-8 is one too
            of_pages.miss(line)
            continue
        # The map tells the items that had their page as well, below zero: a page is asked for once, so its
        # place is free, and no second set grows beside the map
        del items[int(page_id)]
        items[-item] = 0
        entries += 1
        disambiguations += ambiguous
        yield Entry(f"Q{item}", "item", label, None, None, None, bool(ambiguous), ())
    of_pages.check()
    if not entries:
        raise DumpUnreadable(f"{page.name} has no page of an item of {props.name}")
    log.info(
        "wikidata read: %d entries, %d of them disambiguation pages; left out: %d pages of other namespaces, "
        "%d without an item, %d of an item named before, %d unreadable rows",
        entries, disambiguations, elsewhere, without, again, of_props.unreadable + of_pages.unreadable,
    )  # fmt: skip
    if not disambiguations:  # titles of several meanings would pass for ones of a single meaning
        log.warning("wikidata read: no page is marked as a disambiguation page; is the mark's name new?")


def _items(path: Path, count: Count) -> dict[int, int]:
    """Of each page the number of its item, doubled, and one more for a disambiguation page: a page's two rows
    come in any order."""
    items: dict[int, int] = {}
    columns = (b"pp_page", b"pp_propname", b"pp_value")
    for line, (page_id, name, value) in _rows(path, b"page_props", columns, count):
        if name == _DISAMBIGUATION:
            known = 1
        elif name != _ITEM:
            continue
        else:
            known = int(qid[1]) * 2 if (qid := _QID.fullmatch(value)) else 0
        if not (known and page_id.isdigit()):
            count.miss(line)
            continue
        items[int(page_id)] = items.get(int(page_id), 0) | known
    count.check()
    if not any(known > 1 for known in items.values()):
        raise DumpUnreadable(f"{path.name} names no item of a page")
    return items


def _rows(
    path: Path, table: bytes, wanted: tuple[bytes, ...], count: Count
) -> Iterator[tuple[int, tuple[bytes, ...]]]:
    """The ``wanted`` values of each row of ``table``, as they stand in the dump, with the row's line. Their
    places are those of the columns in the table's definition."""
    create, insert = b"CREATE TABLE `%s` (" % table, b"INSERT INTO `%s` VALUES" % table
    columns: list[bytes] = []
    places: list[int] = []
    creating = inserting = False
    for number, line in lines(path):
        if line is None:  # a statement of any number of rows: nobody could say how much is lost with it
            raise DumpUnreadable(f"{path.name}: line {number} is past the limit")
        elif creating:
            if column := _COLUMN.match(line):
                columns.append(column[1])
            elif line.startswith(b")"):
                creating = False
                if missing := b", ".join(name for name in wanted if name not in columns):
                    raise DumpUnreadable(f"{path.name}: `{table.decode()}` has no column {missing.decode()}")
                places = [columns.index(name) for name in wanted]
        elif (begins := line.startswith(insert)) or inserting:
            if not places:
                raise DumpUnreadable(f"{path.name} has rows of `{table.decode()}` before its columns")
            line = line.strip()
            inserting = not line.endswith(b";")
            for row in _tuples(line, len(insert) if begins else 0):
                count.read += 1
                values = _VALUES.findall(row)
                if len(values) == len(columns):
                    yield number, tuple(values[place] for place in places)
                else:
                    count.miss(number)
        elif line.startswith(create):
            creating = True
    if not places:
        raise DumpUnreadable(f"{path.name} holds no table `{table.decode()}`")
    if inserting:
        raise DumpUnreadable(f"{path.name} ends within a statement")


def _tuples(line: bytes, at: int) -> Iterator[bytes]:
    """What stands between the parentheses of each tuple of ``line`` from ``at`` on; nothing (b"") for one
    that cannot be read: the next begins after what looks like its end."""
    while at < len(line):
        if row := _ROW.match(line, at):
            yield row[1]
            at = row.end()
        else:
            yield b""
            end = line.find(b"),(", at)
            at = len(line) if end < 0 else end + 2


def _text(value: bytes) -> str:
    """The text of a string of the dump; ValueError where the value is none."""
    if not value.startswith(b"'"):
        raise ValueError("not a string")
    return _ESCAPE.sub(lambda found: _ESCAPED.get(found[1], found[1]), value[1:-1]).decode("utf-8")
