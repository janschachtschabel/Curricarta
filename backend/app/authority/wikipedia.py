"""The introductions of the German Wikipedia's articles by their Wikidata item (plan M3d B1), read from an
extract of its search dump: packed files ``*.jsonl.gz``, a line for each article that has an item and an
introduction,

    {"id": "Q900000001", "title": "...", "text": "..."}

The text is the article's opening on one line (app/domain/introductions.py, cleaned), up to 5000 signs of it
and not shortened to an introduction: that is done here alone. So a better rule for it needs the same files
loaded again (``--again``), and no new extract. What templates left in it goes here too
(app/domain/own_words.py).

One day's extract is published and pinned (app/authority/files.py), as an optional source: nobody loads it
unasked. Of another day the operator makes one and pins it in a list of their own (app/authority/pins.py). An
entry is no target of a link: it is looked up by its item alone, to be shown beside a link to that
(app/db/authority.py, Searched).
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
from app.domain.introductions import cleaned, introduction
from app.domain.own_words import own_words

log = logging.getLogger(__name__)

ENDING: Final = ".jsonl.gz"
QID = re.compile(r"Q[1-9][0-9]{0,15}")


def read_wikipedia(folder: Path, dump: Dump) -> Iterator[Entry]:
    """An entry for each article, its text shortened to the introduction as ``description``; what was left out
    is logged at the end.

    Of an item named twice the first article counts, in the order of the list. For that the items' numbers are
    held in memory, some 100 bytes each. DumpUnreadable where a file is no extract, is cut short or has too
    many unreadable lines (``Count``), or where all of them hold no article - it shows after the entries:
    whoever takes them commits when the reading has ended."""
    for file in dump.files:  # one passed by would be missed by nobody
        if not file.path.endswith(ENDING):
            raise DumpUnreadable(f"{dump.source} {dump.version} lists {file.path}, no extract ({ENDING})")
    seen: set[int] = set()
    again = unreadable = noted = 0
    for file in dump.files:
        path = folder / file.path
        count = Count(path.name, "lines")
        for number, line in lines(path):
            count.read += 1
            try:
                entry = _entry(line)
            except (ValueError, RecursionError):  # also no JSON, another encoding, one nested too deep
                count.miss(number)
                continue
            if entry is None:
                noted += 1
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
        "wikipedia read: %d entries; left out: %d of an item named before, %d left without an introduction, "
        "%d unreadable lines",
        len(seen), again, noted, unreadable,
    )  # fmt: skip


def _entry(line: bytes | None) -> Entry | None:
    """The article of a line; None where nothing certain is left of its introduction, ValueError where it
    is none."""
    if line is None:
        raise ValueError("a line past the limit")
    held = json.loads(line.decode("utf-8"))
    if not isinstance(held, dict):
        raise ValueError("no object")
    item, title, text = held.get("id"), held.get("title"), held.get("text")
    if not (isinstance(item, str) and isinstance(title, str) and isinstance(text, str)):
        raise ValueError("a field that is no text")
    if QID.fullmatch(item) is None or not cleaned(text):
        raise ValueError("no item, or no introduction")
    if cleaned(title) != title:  # refused, not mended: the address is made of it
        raise ValueError("a title with signs nobody sees")
    label = entry_label(title)
    own = own_words(cleaned(text), title)
    said = None if own is None else introduction(own)
    return None if said is None else Entry(item, "article", label, said, None, None, False, ())
