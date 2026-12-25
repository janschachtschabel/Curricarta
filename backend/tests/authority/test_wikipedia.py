"""The introductions of the German Wikipedia (plan M3d B1), read from the extract of its search dump. Every
article here is invented."""

import gzip
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from app.authority import dump_lines
from app.authority.files import DUMPS, DumpUnreadable
from app.authority.wikipedia import ENDING, read_wikipedia
from app.db.authority import Entry
from app.domain.introductions import INTRODUCTION_SIGNS
from tests.authority.dumps import dump, extract, wikipedia


def article(item: str, title: str, text: str) -> Entry:
    return Entry(item, "article", title, text, None, None, False, ())


def test_an_article_is_its_item_its_title_and_its_introduction(tmp_path: Path) -> None:
    first = [extract("Q900000001", "Glimmern (Physik)", "Glimmern ist erfunden.")]
    second = [
        extract("Q900000002", "Schimmern", " Schimmern\nauch. "),
        extract("Q900000003", "Ä", "Ein Laut."),
    ]

    assert list(read_wikipedia(tmp_path, wikipedia(tmp_path, first, second))) == [
        article("Q900000001", "Glimmern (Physik)", "Glimmern ist erfunden."),
        article("Q900000002", "Schimmern", "Schimmern auch."),
        article("Q900000003", "Ä", "Ein Laut."),
    ]


def test_a_text_is_shortened_here(tmp_path: Path) -> None:
    # the extract holds up to 5000 signs of it
    [read] = read_wikipedia(tmp_path, wikipedia(tmp_path, [extract("Q900000001", "Wort", "wort " * 1000)]))

    assert read.description is not None
    assert len(read.description) <= INTRODUCTION_SIGNS
    assert read.description.endswith("wort …")


def test_an_item_named_twice_is_kept_once_and_counted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    first = [extract("Q900000001", "Eins", "Das erste."), extract("Q900000001", "Zwei", "Das zweite.")]
    second = [extract("Q900000001", "Drei", "Das dritte."), extract("Q900000002", "Vier", "Das vierte.")]

    with caplog.at_level(logging.INFO, "app.authority.wikipedia"):
        found = list(read_wikipedia(tmp_path, wikipedia(tmp_path, first, second)))

    assert found == [
        article("Q900000001", "Eins", "Das erste."),
        article("Q900000002", "Vier", "Das vierte."),
    ]
    assert (
        "2 entries; left out: 2 of an item named before, 0 left without an introduction, 0 unreadable lines"
        in caplog.text
    )
    assert "Eins" not in caplog.text


def test_notes_of_templates_are_no_introduction_and_make_no_line_unreadable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    note = "Vorlage:Infobox Glanz/Wartung/Alte Parameter "
    uncertain = [extract(f"Q90000{n:04}", "Wort", f"{note}Hier steht etwas.") for n in range(100, 150)]
    lines = [
        extract("Q900000001", "Glimm (Ort)", f"{note}Der Glimm [] ist erfunden."),
        *uncertain,
        # another article of an item left out may have one
        extract("Q900000100", "Schein", "Schein ist erfunden."),
    ]

    with caplog.at_level(logging.INFO, "app.authority.wikipedia"):
        found = list(read_wikipedia(tmp_path, wikipedia(tmp_path, lines)))

    assert found == [
        article("Q900000001", "Glimm (Ort)", "Der Glimm ist erfunden."),
        article("Q900000100", "Schein", "Schein ist erfunden."),
    ]
    assert "0 of an item named before, 50 left without an introduction, 0 unreadable lines" in caplog.text


@pytest.mark.parametrize(
    "line",
    [
        b"no json\n", b"[]\n", b'{"id": "Q900000001", "title": "Wort"}\n', b"\xff\n", b"\n",
        extract("900000001", "Wort", "Text."), extract("Q0", "Wort", "Text."),
        extract("Q900000001\n", "Wort", "Text."), extract(900000001, "Wort", "Text."),
        extract("Q900000001", " ", "Text."), extract("Q900000001", "a" * 501, "Text."),
        extract("Q900000001", "Wo\x00rt", "Text."), extract("Q900000001", None, "Text."),
        extract("Q900000001", "\u202eWort", "Text."), extract("Q900000001", "Wort\n", "Text."),
        extract("Q900000001", "\u200b", "Text."), b"[" * 200_000 + b"\n", b" " * 2000 + b"\n",
        extract("Q900000001", "Wort", " "), extract("Q900000001", "Wort", ["Text."]),
    ],
    ids=["no-json", "a-list", "no-text", "no-utf-8", "blank", "no-item", "item-zero", "item-and-more",
         "item-a-number", "title-blank", "title-long", "title-nul", "title-none",
         "title-turned", "title-broken", "title-unseen", "nested", "line-long", "text-blank", "text-list"],
)  # fmt: skip
def test_a_line_that_cannot_be_read_is_counted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch, line: bytes
) -> None:
    if not line.strip():
        monkeypatch.setattr(dump_lines, "LINE_LIMIT", 1000)
    listed = wikipedia(tmp_path, [line, extract("Q900000001", "Danach", "Lesbar.")])

    with caplog.at_level(logging.INFO, "app.authority.wikipedia"):
        found = list(read_wikipedia(tmp_path, listed))

    assert found == [article("Q900000001", "Danach", "Lesbar.")]
    assert "0 of an item named before, 0 left without an introduction, 1 unreadable lines" in caplog.text


def test_an_extract_of_unreadable_lines_is_refused(tmp_path: Path) -> None:
    good = [extract(f"Q90000{number:04}", "Wort", "Text.") for number in range(1, 100)]

    with pytest.raises(DumpUnreadable, match=r"part-00000.jsonl.gz: 11 of 110 lines are unreadable"):
        list(read_wikipedia(tmp_path, wikipedia(tmp_path, [*good, *[b"{}\n"] * 11])))


def test_an_extract_cut_short_is_refused(tmp_path: Path) -> None:
    listed = wikipedia(tmp_path, [extract("Q900000001", "Wort", "Text.")])
    path = tmp_path / listed.files[0].path
    path.write_bytes(path.read_bytes()[:-9])

    with pytest.raises(DumpUnreadable, match="cannot be unpacked"):
        list(read_wikipedia(tmp_path, listed))


def test_an_extract_without_an_article_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DumpUnreadable, match="wikipedia 1 holds no article"):
        list(read_wikipedia(tmp_path, wikipedia(tmp_path, [])))


def test_a_file_that_is_no_extract_is_refused_before_any_is_read(tmp_path: Path) -> None:
    # the search dump itself, listed beside its extract
    wikipedia(tmp_path, [extract("Q900000001", "Wort", "Text.")])
    listed = dump("wikipedia", "wikipedia/part-00000.jsonl.gz", "wikipedia/dewiki_content.json.bz2")

    with pytest.raises(DumpUnreadable, match=r"dewiki_content.json.bz2, no extract \(\.jsonl\.gz\)"):
        next(read_wikipedia(tmp_path, listed))


def test_the_reader_takes_every_file_pinned_and_nobody_loads_them_unasked() -> None:
    # to name the source is their switch (plan M3d V4)
    assert DUMPS["wikipedia"].optional
    assert all(each.path.endswith(ENDING) for each in DUMPS["wikipedia"].files)


def test_the_extract_is_of_plain_lines(tmp_path: Path) -> None:
    # the form app.authority.intros writes
    listed = wikipedia(tmp_path, [extract("Q900000001", "Wort", "Text.")])
    held: Any = json.loads(gzip.decompress((tmp_path / listed.files[0].path).read_bytes()))

    assert held == {"id": "Q900000001", "title": "Wort", "text": "Text."}
