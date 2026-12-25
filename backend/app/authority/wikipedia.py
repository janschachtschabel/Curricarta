"""The introductions of the German Wikipedia's articles by their Wikidata item (plan M3d B1), read from an
extract of its search dump: packed files ``*.jsonl.gz``, a line for each article that has an item and an
introduction,

    {"id": "Q900000001", "title": "...", "text": "..."}

The operator makes it and pins it in a list of their own (app/authority/pins.py); no version of the service
pins one, so nobody loads it unasked. An entry is no target of a link: it is looked up by its item alone, to
be shown beside a link to that (app/db/authority.py, Searched).
"""

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from app.authority.dump_lines import Count, entry_label, lines
from app.authority.files import Dump, DumpUnreadable
from app.db.authority import Entry
from app.domain.introductions import introduction

log = logging.getLogger(__name__)

ENDING: Final = ".jsonl.gz"
_QID = re.compile(r"Q[1-9][0-9]{0,15}")


def read_wikipedia(folder: Path, dump: Dump) -> Iterator[Entry]:
    """An entry for each article, its introduction as ``description``; what was left out is logged at the end.

    Of an item named twice the first article counts, in the order of the list. For that the items' numbers are
    held in memory, some 100 bytes each. DumpUnreadable where a file is no extract, is cut short or has too
    many unreadable lines (``Count``), or where all of them hold no article - it shows after the entries:
    whoever takes them commits when the reading has ended."""
    for file in dump.files:  # one passed by would be missed by nobody
        if not file.path.endswith(ENDING):
            raise DumpUnreadable(f"{dump.source} {dump.version} lists {file.path}, no extract ({ENDING})")
    seen: set[int] = set()
    again = unreadable = 0
    for file in dump.files:
        path = folder / file.path
        count = Count(path.name, "lines")
        for number, line in lines(path):
            count.read += 1
            try:
                entry = _entry(line)
            except ValueError:  # no JSON and an encoding other than UTF-8 are one too
                count.miss(number)
                continue
            item = int(entry.id[1:])
            if item in seen:
                again += 1
                continue
            seen.add(item)
            yield entry
        count.check()
        unreadable += count.unreadable
    if not seen:
        raise DumpUnreadable(f"{dump.source} {dump.version} holds no article")
    log.info(
        "wikipedia read: %d entries; left out: %d of an item named before, %d unreadable lines",
        len(seen), again, unreadable,
    )  # fmt: skip


def _entry(line: bytes) -> Entry:
    """The article of a line; ValueError where it is none."""
    held = json.loads(line.decode("utf-8"))
    if not isinstance(held, dict):
        raise ValueError("no object")
    item, title, text = held.get("id"), held.get("title"), held.get("text")
    if not (isinstance(item, str) and isinstance(title, str) and isinstance(text, str)):
        raise ValueError("a field that is no text")
    said = introduction(text)
    if _QID.fullmatch(item) is None or said is None:
        raise ValueError("no item, or no introduction")
    return Entry(item, "article", entry_label(title), said, None, None, False, ())
