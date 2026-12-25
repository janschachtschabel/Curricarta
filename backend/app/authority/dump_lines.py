"""What the readers of the packed dumps share (plan M3c B2; app/authority/wikidata.py, gnd.py): the file of a
dump by a part of its name, its lines, and the count of what in it cannot be read.

What they say of a file is its name, a line and a count: never what stands there.
"""

import gzip
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

from app.authority.files import Dump, DumpUnreadable
from app.db.concepts import LABEL_LIMIT
from app.domain.text import storable

# As many unreadable ones a file may have whatever its size: one in a thousand from 10,000 on, and in a small
# file more than a single bad one
FLOOR: Final = 10
# Of a line, in bytes, its end among them: packed a thousand to one, a small file could take all memory. Far
# above any line expected, a statement of Wikimedia's dumps among them
LINE_LIMIT: Final = 32 << 20
_PIECE: Final = 1 << 20


@dataclass
class Count:
    """How many rows or records (``what``) a file has, and how many of them cannot be read."""

    file: str
    what: str
    read: int = 0
    unreadable: int = 0
    first: int = 0  # the line of the first unreadable one

    def miss(self, line: int) -> None:
        self.unreadable += 1
        self.first = self.first or line

    def check(self) -> None:
        """DumpUnreadable where more than ``FLOOR`` and more than one in a thousand cannot be read. Asked at
        the file's end: some bad ones at its head are no share of it yet."""
        if self.unreadable > FLOOR and self.unreadable * 1000 > self.read:
            raise DumpUnreadable(
                f"{self.file}: {self.unreadable} of {self.read} {self.what} are unreadable, "
                f"the first in line {self.first}"
            )


def named(folder: Path, dump: Dump, part: str) -> Path:
    """The one file of ``dump`` that has ``part`` in its name: a dump's day may stand in it too."""
    found = [file.path for file in dump.files if part in PurePosixPath(file.path).name]
    if len(found) != 1:
        raise DumpUnreadable(f"{dump.source} {dump.version} lists {len(found)} files named {part}, not one")
    return folder / found[0]


def lines(path: Path) -> Iterator[tuple[int, bytes | None]]:
    """The lines of a packed file with their numbers, as they are unpacked. None for one past LINE_LIMIT,
    which is passed over in pieces and never held: the reader says what is lost with it."""
    number = 0
    try:
        with gzip.open(path) as unpacked:
            while line := unpacked.readline(LINE_LIMIT + 1):
                number += 1
                if len(line) <= LINE_LIMIT:
                    yield number, line
                    continue
                while line and not line.endswith(b"\n"):
                    line = unpacked.readline(_PIECE)
                yield number, None
    except (EOFError, gzip.BadGzipFile, zlib.error) as error:
        raise DumpUnreadable(f"{path.name} cannot be unpacked after line {number}") from error


def entry_label(label: str) -> str:
    """``label`` as it is, or ValueError where the table of the entries would refuse it, and the release with
    it (app/db/authority.py)."""
    if not label.strip() or len(label) > LABEL_LIMIT:
        raise ValueError(f"an entry's label has 1 to {LABEL_LIMIT} signs")
    storable(label)
    return label
