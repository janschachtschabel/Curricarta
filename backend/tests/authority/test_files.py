"""The files pinned for each source (plan M3c K1): their readers find them, and each address is that of an
edition."""

import hashlib
from datetime import date
from pathlib import Path
from typing import get_args

from app.authority.dump_lines import named
from app.authority.files import DUMPS, unasked
from app.authority.gnd import FILES
from app.authority.kldb import KEY, NAMES, SYSTEMATIC
from app.authority.wikipedia import ENDING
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


def test_the_introductions_are_pinned_at_one_commit_of_their_dataset() -> None:
    # "main" would be other bytes one day. The paths are those app.authority.intros writes and lists: a folder
    # it made, or one copied by hand, is taken as it is
    dump = DUMPS["wikipedia"]
    commit = "2bfaf86a70985be5329fe91c9b1204b99f81d5bc"
    folder = f"https://huggingface.co/datasets/JanSchachtschabel/wikipedia-de-einleitungen/resolve/{commit}"

    assert (dump.source, dump.version) == ("wikipedia", "dewiki_content-20261220")
    assert dump.released_on == date(2026, 12, 20)
    assert [each.path for each in dump.files] == [
        f"wikipedia/20261220/part-{number:05}{ENDING}" for number in range(20)
    ]
    assert [each.url for each in dump.files] == [f"{folder}/curricarta/{each.path}" for each in dump.files]


def test_the_introductions_have_the_sizes_and_sums_of_the_list_they_were_published_with() -> None:
    files = DUMPS["wikipedia"].files

    assert (files[0].size, files[0].sha256) == (
        26_368_728, "1a78a4291fa50cadd7efbaa74b6e9a7f8460d7e1ca7a05d0effd976ea52714aa"
    )  # fmt: skip
    assert sum(each.size for each in files) == 529_143_211
    # over every line "<sha256> <size> <path>": one digit amiss in any of the twenty shows
    lines = "".join(f"{each.sha256} {each.size} {each.path}\n" for each in files)
    checked = hashlib.sha256(lines.encode()).hexdigest()
    assert checked == "4c8c1fc6f6685c6aa4764726067faf5c60e77fcfbcf17d6d9f899123fadd7f70"


def test_a_call_that_names_no_source_takes_every_one_but_the_introductions() -> None:
    # half a gigabyte fetched and one more in the database: nobody gets them by an update
    assert unasked(DUMPS) == {"wikidata", "gnd", "kldb"}
    assert [source for source, dump in DUMPS.items() if dump.optional] == ["wikipedia"]
    assert set(DUMPS) <= set(get_args(Source))
