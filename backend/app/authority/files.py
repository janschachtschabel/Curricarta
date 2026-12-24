"""The dumps of authority data (plan M3c B1): which files make a release of Wikidata, GND, ESCO and KldB, each
by its size and SHA-256. They lie in one folder - in the development tree /data/authority/, which git and the
images leave out -, put there by ``python -m app.authority.fetch`` or copied by hand; app/authority/load.py
reads them from it.

A new version of a source is a commit that changes its entry here.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath, PureWindowsPath
from typing import Final

from app.db.authority import Source


@dataclass(frozen=True)
class DumpFile:
    path: str  # under the folder, with / between its parts
    size: int
    sha256: str  # in small letters
    url: str | None  # None: copied by hand alone

    def __post_init__(self) -> None:
        # as either system reads it: a backslash or a drive is a sign of a name on one, a way out on the other
        posix, windows = PurePosixPath(self.path), PureWindowsPath(self.path)
        if not posix.parts or ".." in windows.parts or posix.is_absolute() or windows.anchor:
            raise ValueError(f"{self.path!r} is no path of a file inside the folder")


@dataclass(frozen=True)
class Dump:
    source: Source
    version: str
    released_on: date  # the day the source made it
    files: tuple[DumpFile, ...]


class DumpUnreadable(Exception):
    """A dump that is not what its reader knows: cut short, of another form, or with too many bad records."""


# Empty until the files are pinned as they were fetched (plan M3c K1): no checksum is made up
DUMPS: Final[Mapping[Source, Dump]] = {}


class DumpUnreadable(Exception):
    """A dump that is not what its reader knows: cut short, of another form, or with too many bad records."""
