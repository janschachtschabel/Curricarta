"""The files pinned for each source (plan M3c K1): their readers find them, and each address is that of an
edition."""

from pathlib import Path

from app.authority.dump_lines import named
from app.authority.files import DUMPS
from app.authority.gnd import FILES
from app.authority.kldb import KEY, NAMES, SYSTEMATIC
from app.db.authority import Source

FOUND_BY: dict[Source, tuple[str, ...]] = {
    "wikidata": ("-page_props.", "-page."),
    "gnd": tuple(part for part, _ in FILES),
    "kldb": tuple(table.file for table in (SYSTEMATIC, NAMES, KEY)),
}


def test_each_reader_finds_its_files_in_the_list(tmp_path: Path) -> None:
    for source, parts in FOUND_BY.items():
        dump = DUMPS[source]

        assert dump.source == source
        assert [named(tmp_path, dump, part) for part in parts] == [
            tmp_path / each.path for each in dump.files
        ]


def test_an_address_leads_to_the_edition_of_its_dump() -> None:
    # the DNB has a name without a day beside it, Wikimedia a folder "latest": their bytes change
    files = {source: DUMPS[source] for source in FOUND_BY}

    assert all((each.url or "").startswith("https://") for dump in files.values() for each in dump.files)
    for source in ("wikidata", "gnd"):
        dump = files[source]  # by the day the source made it
        assert all(f"{dump.released_on:%Y%m%d}" in (each.url or "") for each in dump.files)
