"""The dumps of authority data (plan M3c B1): which files make a release of Wikidata, GND, ESCO and KldB, each
by its size and SHA-256. Wikipedia's introductions have none here: who wants them makes and pins the extract
themselves (app/authority/wikipedia.py). They lie in one folder - in the development tree /data/authority/,
which git and the images leave out -, put there by ``python -m app.authority.fetch`` or copied by hand;
app/authority/load.py reads them from it.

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


_DEWIKI: Final = "https://dumps.wikimedia.org/dewiki/20261201"
_DNB: Final = "https://data.dnb.de/opendata"
_BA: Final = (
    "https://statistik.arbeitsagentur.de/DE/Statischer-Content/Grundlagen/Klassifikationen/"
    "Klassifikation-der-Berufe/KldB2010-Fassung2020"
)

# Said wherever a pinned file is not to be had: its source keeps no edition for ever
NEXT_STEP: Final = (
    "copy the pinned file there if you kept it, or name a newer edition in a list of your own"
    " (--pins; README, Normdaten)"
)

# The sizes and SHA-256 values are those of the files as they were fetched on 24 December 2026. Wikimedia's
# MD5 and SHA-1 and the DNB's SHA-256 were the same; the Bundesagentur publishes none. An address ends with
# its edition: Wikimedia keeps a run for some eight months, the DNB and the Bundesagentur the latest one.
# ESCO's are not pinned yet (its files are copied by hand)
DUMPS: Final[Mapping[Source, Dump]] = {
    "wikidata": Dump(
        "wikidata", "dewiki-20261201", date(2026, 12, 1),
        (
            DumpFile(
                "wikidata/dewiki-20261201-page_props.sql.gz", 105_781_375,
                "890e1ca7680fe82d795840012b22fb4091b3c0b1c31733f39b5fe588c873bdd9",
                f"{_DEWIKI}/dewiki-20261201-page_props.sql.gz",
            ),
            DumpFile(
                "wikidata/dewiki-20261201-page.sql.gz", 324_287_114,
                "ec74c090083080a232913308e6d5a4eded87019aaaf730b859b186ca77234b46",
                f"{_DEWIKI}/dewiki-20261201-page.sql.gz",
            ),
        ),
    ),
    "gnd": Dump(
        "gnd", "20261013", date(2026, 10, 13),
        (
            DumpFile(
                "gnd/authorities-gnd-sachbegriff_lds_20261013.ttl.gz", 25_205_704,
                "c0c6f9d4e6eaacb29fe77c5363324acdef246647053a5e92c0cc5c4ea3dbff8d",
                f"{_DNB}/authorities-gnd-sachbegriff_lds_20261013.ttl.gz",
            ),
            DumpFile(
                "gnd/authorities-gnd-geografikum_lds_20261013.ttl.gz", 45_671_886,
                "27c83d822794c923191053d5cdb075f10961a12203892725cec648bc969b8098",
                f"{_DNB}/authorities-gnd-geografikum_lds_20261013.ttl.gz",
            ),
        ),
    ),
    # Its three tables have days of their own: the directory of 2020, the names as of 1 January 2026, the key
    # of August 2021. The version is that of the names, the one that changes
    "kldb": Dump(
        "kldb", "2010, Fassung 2020, Stand 01.01.2026", date(2026, 1, 1),
        (
            DumpFile(
                "kldb/systematic.xlsx", 225_172,
                "f131d44c3997eae2e4c48522dd80cab81439d86d15b619c6b4476785fa437441",
                f"{_BA}/Systematik-Verzeichnisse/Generische-Publikationen/"
                "Systematisches-Verzeichnis-KldB-2020.xlsx?__blob=publicationFile&v=1",
            ),
            DumpFile(
                "kldb/names.xlsx", 515_120,
                "de67ebaa2098afb3b64c2467d85f608719ae87adadfc8a8f5331f7e617d77b86",
                f"{_BA}/Systematik-Verzeichnisse/Generische-Publikationen/"
                "Alphabetisches-Verzeichnis-Berufsbenennungen.xlsx?__blob=publicationFile&v=1",
            ),
            DumpFile(
                "kldb/key-isco08.xlsx", 203_088,
                "84db7833e1c2541ae5ee1f7acbf9617c57446ffbaf73055ed7039e591625396c",
                f"{_BA}/Arbeitsmittel/Generische-Publikationen/"
                "Umsteigeschluessel-KLDB2020-ISCO08.xlsx?__blob=publicationFile&v=1",
            ),
        ),
    ),
}  # fmt: skip
