"""The dumps of authority data (plan M3c B1): which files make a release of Wikidata, GND, ESCO and KldB, each
by its size and SHA-256, and which the introductions of the German Wikipedia. Those are optional: taken only
where they are named (``unasked``). The files lie in one folder - in the development tree /data/authority/,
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
    optional: bool = False  # taken only where the call names it, or the operator's own list has it


class DumpUnreadable(Exception):
    """A dump that is not what its reader knows: cut short, of another form, or with too many bad records."""


_DEWIKI: Final = "https://dumps.wikimedia.org/dewiki/20261201"
_DNB: Final = "https://data.dnb.de/opendata"
# The commit and never "main", whose files may be others one day
_INTRODUCTIONS: Final = (
    "https://huggingface.co/datasets/JanSchachtschabel/wikipedia-de-einleitungen/resolve/"
    "2bfaf86a70985be5329fe91c9b1204b99f81d5bc/curricarta"
)
_BA: Final = (
    "https://statistik.arbeitsagentur.de/DE/Statischer-Content/Grundlagen/Klassifikationen/"
    "Klassifikation-der-Berufe/KldB2010-Fassung2020"
)

# Said wherever a pinned file is not to be had: its source keeps no edition for ever
NEXT_STEP: Final = (
    "copy the pinned file there if you kept it, or name a newer edition in a list of your own"
    " (--pins; README, Normdaten)"
)

# Wikipedia's introductions: what app.authority.intros made of the dump of 20 December 2026, published since.
# Their paths are those it writes, so that a folder it made, or a copy of one, is as pinned
_PARTS: Final = (
    (26_368_728, "1a78a4291fa50cadd7efbaa74b6e9a7f8460d7e1ca7a05d0effd976ea52714aa"),
    (26_416_919, "2b6812f8f3b1f8e721bb8fdde33352bcdb0b37c73faa07343a967ec1f5330c1f"),
    (26_456_907, "2efcb3e00edef42414c973e2825e4c993b7945f069d392340ffafb1d93bf8d8c"),
    (26_529_788, "2f249b83315a5652e70e586ce90686810b163a7d55e7ef1476a83172c28cfa18"),
    (26_415_395, "d8ecd7b30278f40c0a601fc6de892bc80a2e959601adf6ee94ab808d08368d98"),
    (26_483_768, "f7f7c1c7c3bb250162ea074d0ea9afaaac726c208484c3efaadd7db61c003728"),
    (26_491_224, "498775fb192b4cb5a695ed3b5e62cbbb3c2568f012a2fefc2357fecaf2ab4f5e"),
    (26_678_521, "5802f2bc508522404ea20c58f77f38100964f66736f9b66a7946c2228593618a"),
    (26_479_060, "25a00407bf287dd5092b3dd40f26fe929bab371d0d8ceb36ce50d07f20c80c30"),
    (26_487_867, "df489944b31e05b4ba71780326f554be0140e9500c6491095cc8d58dca67f186"),
    (26_377_919, "e6822406703390e20ae8d9fc0ab69d332760b57a69a7281e2b67d9639aa2a5a3"),
    (26_404_797, "1fe88f54f71866ad2c6d114e887c6570d9e7602386bc19d808dc59a1dd822b44"),
    (26_390_817, "9dfde7cf13bfd4f12c8897d4ec87b4e888e2a5af023e9ac1eafb04cb8859548a"),
    (26_501_421, "f35047f154b6de20cc37c4c2a598a6da5e46b87290ebf46c581a05823a85cd4d"),
    (26_337_038, "6689ab39388cd8ddcddfa7e525eebcec3d3bd73235bd86cfb0a178f0b8bd9dca"),
    (26_349_510, "da054b8eaf6741a57fef1ce6d68b3af1fdbe7e6b3a66902fdca618cf02b4bbab"),
    (26_436_651, "7520894948d5fd170fc67da223194e473de7ecbe31e8f1fb512d48421925043a"),
    (26_482_738, "b6db12bc47ec55b2200c99df8946b75581b2ac5350c725c317db79fdeecd56fd"),
    (26_439_358, "ce1217db4b7baadc9fe52b77bb8ca9d993485396ad05dbe23ca37244ec142798"),
    (26_614_785, "309cc22422ff7bfe84e8a5334c90d2705f31da43aea4ec8ab81641f1ba2df353"),
)

# The sizes and SHA-256 values of the others are those of the files as they were fetched on 24 December 2026.
# Wikimedia's MD5 and SHA-1 and the DNB's SHA-256 were the same; the Bundesagentur publishes none. An address
# ends with its edition: Wikimedia keeps a run for some eight months, the DNB and the Bundesagentur the latest
# one. ESCO's are not pinned yet (its files are copied by hand)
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
    "wikipedia": Dump(
        "wikipedia", "dewiki_content-20261220", date(2026, 12, 20),
        tuple(
            DumpFile(path, size, sha256, f"{_INTRODUCTIONS}/{path}")
            for number, (size, sha256) in enumerate(_PARTS)
            for path in [f"wikipedia/20261220/part-{number:05}.jsonl.gz"]
        ),
        optional=True,
    ),
}  # fmt: skip


def unasked(dumps: Mapping[Source, Dump]) -> set[Source]:
    """The sources a call that names none takes: every one of ``dumps`` but the optional ones."""
    return {source for source, dump in dumps.items() if not dump.optional}
