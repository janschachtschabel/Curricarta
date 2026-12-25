"""The titles of the German Wikipedia by their Wikidata item, read from its dumps (plan M3c B2). Every page
and item here is invented."""

import gzip
import logging
import re
from pathlib import Path

import psycopg
import pytest

from app.authority import dump_lines
from app.authority.files import DumpUnreadable
from app.authority.wikidata import read_wikidata
from app.db.authority import Entry, replace_release
from app.db.migrate import migrate
from tests.authority.dumps import PAGE, PROPS, dump, item, page, sql_row, wikidata

ONE = 900000001


def entry(number: int, label: str, *, ambiguous: bool = False) -> Entry:
    return Entry(f"Q{number}", "item", label, None, None, None, ambiguous, ())


@pytest.mark.parametrize("row_a_line", [False, True], ids=["rows in one line", "a row a line"])
def test_a_title_with_quotes_and_commas_is_read_whole(tmp_path: Path, row_a_line: bool) -> None:
    title = "Das_\"erfundene\"_O'Wort,_(1),(2,'x')_\\;_Übung"
    pages = [page(1, title), page(2, "Danach")]
    pinned = wikidata(tmp_path, [item(1, ONE), item(2, ONE + 1)], pages, row_a_line=row_a_line)

    assert list(read_wikidata(tmp_path, pinned)) == [
        entry(ONE, "Das \"erfundene\" O'Wort, (1),(2,'x') \\; Übung"),
        entry(ONE + 1, "Danach"),
    ]


def test_a_title_with_signs_no_line_holds_is_read(tmp_path: Path) -> None:
    pages = [page(1, b"'a\\nb\\rc\\td\\Ze'")]

    assert list(read_wikidata(tmp_path, wikidata(tmp_path, [item(1, ONE)], pages))) == [
        entry(ONE, "a\nb\rc\td\x1ae")
    ]


@pytest.mark.parametrize("marked", [False, True])
def test_a_reading_without_a_disambiguation_page_is_warned_of(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, marked: bool
) -> None:
    mark = [sql_row((1, "disambiguation", "", None))] if marked else []
    pinned = wikidata(tmp_path, [item(1, ONE), *mark], [page(1, "Geheim")])

    assert len(list(read_wikidata(tmp_path, pinned))) == 1

    assert [each.getMessage() for each in caplog.records if each.levelno == logging.WARNING] == (
        []
        if marked
        else ["wikidata read: no page is marked as a disambiguation page; is the mark's name new?"]
    )


def test_a_disambiguation_page_is_marked(tmp_path: Path) -> None:
    # the marks lie before the item and after it: their order says nothing
    mark = [sql_row((number, "disambiguation", "", None)) for number in (1, 2, 4)]
    props = [mark[0], item(1, ONE), item(2, ONE + 1), mark[1], item(3, ONE + 2), mark[2]]
    pages = [page(number, f"Wort_{number}") for number in (1, 2, 3, 4)]

    found = list(read_wikidata(tmp_path, wikidata(tmp_path, props, pages)))

    assert found == [
        entry(ONE, "Wort 1", ambiguous=True),
        entry(ONE + 1, "Wort 2", ambiguous=True),
        entry(ONE + 2, "Wort 3"),
    ]


def test_another_namespace_is_left_out(tmp_path: Path) -> None:
    pages = [page(1, "Kategorie", namespace=14), page(2, "Artikel")]
    pinned = wikidata(tmp_path, [item(1, ONE), item(2, ONE + 1)], pages)

    assert list(read_wikidata(tmp_path, pinned)) == [entry(ONE + 1, "Artikel")]


def test_a_redirect_with_its_own_item_is_an_entry(tmp_path: Path) -> None:
    pages = [page(1, "Ziel"), page(2, "Weiter", redirect=1), page(3, "Ohne", redirect=1)]
    pinned = wikidata(tmp_path, [item(1, ONE), item(2, ONE + 1)], pages)

    assert list(read_wikidata(tmp_path, pinned)) == [entry(ONE, "Ziel"), entry(ONE + 1, "Weiter")]


def test_an_item_of_two_pages_is_one_entry(tmp_path: Path) -> None:
    # a page that was moved keeps its id, the redirect left behind has a higher one
    pages = [page(1, "Neuer_Titel"), page(2, "Alter_Titel", redirect=1)]
    pinned = wikidata(tmp_path, [item(1, ONE), item(2, ONE)], pages)

    assert list(read_wikidata(tmp_path, pinned)) == [entry(ONE, "Neuer Titel")]


def test_what_was_left_out_is_counted_without_a_title(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    broken = page(5, b"'Geheim\xff'")
    pages = [page(1, "Geheim"), page(2, "Geheim_2"), page(3, "Geheim_3", namespace=4), page(4, "Geheim_4")]
    mark = sql_row((1, "disambiguation", "", None))
    pinned = wikidata(tmp_path, [mark, item(1, ONE), item(2, ONE), item(5, ONE + 1)], [*pages, broken])

    with caplog.at_level(logging.INFO, "app.authority.wikidata"):
        assert len(list(read_wikidata(tmp_path, pinned))) == 1

    assert [message.getMessage() for message in caplog.records] == [
        "wikidata read: 1 entries, 1 of them disambiguation pages; left out: 1 pages of other namespaces, "
        "1 without an item, 1 of an item named before, 1 unreadable rows"
    ]


BROKEN = {
    "no string's end": b"(1,0,'Wort,0,'20260102030405')",
    "a column short": b"(1,0,'Wort',0)",
    "no number": b"('x',0,'Wort',0,'20260102030405')",
    "no namespace": b"(1,NULL,'Wort',0,'20260102030405')",
    "no title": page(1, None),
    "a blank title": page(1, "_"),
    "a title too long": page(1, "x" * 501),
    "a NUL": page(1, b"'Wort\\0'"),
    "no UTF-8": page(1, b"'Wort\xff'"),
}


@pytest.mark.parametrize("row", BROKEN.values(), ids=BROKEN.keys())
@pytest.mark.parametrize("row_a_line", [False, True], ids=["one line", "a row a line"])
def test_an_unreadable_row_is_passed_over(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, row: bytes, row_a_line: bool
) -> None:
    pinned = wikidata(
        tmp_path,
        [item(1, ONE), item(2, ONE + 1)],
        [row, page(2, "Danach"), page(3, "Ohne")],
        row_a_line=row_a_line,
    )

    with caplog.at_level(logging.INFO, "app.authority.wikidata"):
        assert list(read_wikidata(tmp_path, pinned)) == [entry(ONE + 1, "Danach")]

    assert "1 unreadable rows" in caplog.text


@pytest.mark.parametrize(("bad", "good", "refused"), [(10, 1, False), (11, 1, True), (11, 10_989, False)])
def test_more_than_one_unreadable_row_in_a_thousand_refuse_the_dump(
    tmp_path: Path, bad: int, good: int, refused: bool
) -> None:
    pages = [b"(0,0,'Geheim',0)"] * bad + [page(number, f"Wort_{number}") for number in range(1, good + 1)]
    entries = read_wikidata(tmp_path, wikidata(tmp_path, [item(1, ONE)], pages, row_a_line=True))

    assert next(entries) == entry(ONE, "Wort 1")
    if refused:
        with pytest.raises(DumpUnreadable) as told:
            list(entries)
        first = 13  # after the table's definition
        assert str(told.value) == f"{PAGE}: 11 of 12 rows are unreadable, the first in line {first}"
    else:
        assert list(entries) == []


def test_an_unreadable_item_counts(tmp_path: Path) -> None:
    props = [item(1, ONE), *[sql_row((2, "wikibase_item", "P5", None))] * 11]
    pinned = wikidata(tmp_path, props, [page(1, "Wort")])

    with pytest.raises(DumpUnreadable, match=f"{PROPS}: 11 of 12 rows are unreadable"):
        next(read_wikidata(tmp_path, pinned))


@pytest.mark.parametrize("name", [PROPS, PAGE])
def test_a_dump_cut_short_is_refused(tmp_path: Path, name: str) -> None:
    pinned = wikidata(tmp_path, [item(1, ONE)], [page(1, "Wort")])
    whole = (tmp_path / name).read_bytes()
    (tmp_path / name).write_bytes(whole[:-12])

    with pytest.raises(DumpUnreadable, match=f"{name} cannot be unpacked"):
        list(read_wikidata(tmp_path, pinned))


@pytest.mark.parametrize("name", [PROPS, PAGE])
def test_a_statement_without_its_end_is_refused(tmp_path: Path, name: str) -> None:
    # packed anew after it was cut, the file unpacks without a complaint
    pinned = wikidata(
        tmp_path, [item(1, ONE), item(2, ONE + 1)], [page(1, "Wort"), page(2, "Wort_2")], row_a_line=True
    )
    text = gzip.decompress((tmp_path / name).read_bytes())
    (tmp_path / name).write_bytes(gzip.compress(text[: text.index(b"(2,")]))

    with pytest.raises(DumpUnreadable, match=f"{name} ends within a statement"):
        list(read_wikidata(tmp_path, pinned))


@pytest.mark.parametrize(
    ("name", "old", "new", "told"),
    [
        (PAGE, b"`page`", b"`other`", "holds no table `page`"),
        (PAGE, b"`page_title`", b"`page_name`", "no column page_title"),
        (PAGE, b"CREATE TABLE", b"CREATE VIEW", "rows of `page` before its columns"),
        (PAGE, b"INSERT INTO", b"REPLACE INTO", "no page of an item"),
        (PROPS, b"wikibase_item", b"other_item", "no item of a page"),
    ],
)
def test_a_dump_of_another_form_is_refused(
    tmp_path: Path, name: str, old: bytes, new: bytes, told: str
) -> None:
    pinned = wikidata(tmp_path, [item(1, ONE)], [page(1, "Wort")])
    text = gzip.decompress((tmp_path / name).read_bytes())
    (tmp_path / name).write_bytes(gzip.compress(text.replace(old, new)))

    with pytest.raises(DumpUnreadable, match=told) as error:
        list(read_wikidata(tmp_path, pinned))
    assert name in str(error.value)


@pytest.mark.parametrize("content", [b"<html>no dump</html>", gzip.compress(b"")[:10] + b"\xff" * 50])
def test_what_is_no_gzip_file_is_refused(tmp_path: Path, content: bytes) -> None:
    pinned = wikidata(tmp_path, [item(1, ONE)], [page(1, "Wort")])
    (tmp_path / PROPS).write_bytes(content)

    with pytest.raises(DumpUnreadable, match=f"{PROPS} cannot be unpacked"):
        list(read_wikidata(tmp_path, pinned))


def test_a_list_without_one_of_the_tables_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DumpUnreadable, match="page_props"):
        list(read_wikidata(tmp_path, dump("wikidata", PAGE)))


def test_the_columns_are_found_by_name(tmp_path: Path) -> None:
    pinned = wikidata(tmp_path, [item(1, ONE)], [sql_row((0, 1, "Wort", 0, "x"))])
    text = gzip.decompress((tmp_path / PAGE).read_bytes())
    text = text.replace(b"`page_id`", b"`x`").replace(b"`page_namespace`", b"`page_id`")
    (tmp_path / PAGE).write_bytes(gzip.compress(text.replace(b"  `x`", b"  `page_namespace`")))

    assert list(read_wikidata(tmp_path, pinned)) == [entry(ONE, "Wort")]


@pytest.mark.pg
@pytest.mark.anyio
async def test_the_tables_take_what_is_read(tmp_path: Path, database_url: str) -> None:
    migrate(database_url)
    pages = [page(1, "Wort_(Erfindung)"), page(2, "(-)"), page(3, "x" * 500)]
    pinned = wikidata(tmp_path, [item(1, ONE), item(2, ONE + 1), item(3, ONE + 2)], pages)

    async with await psycopg.AsyncConnection.connect(database_url) as connection:
        made = await replace_release(
            connection, "wikidata", pinned.version, pinned.released_on, "0" * 64,
            read_wikidata(tmp_path, pinned), [],
        )  # fmt: skip

    assert made.entries == 3


def test_a_line_past_the_limit_refuses_the_dump(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # a statement in one line may hold any number of rows: nobody could say how much is lost with it
    monkeypatch.setattr(dump_lines, "LINE_LIMIT", 1000)
    props = [item(1, 900000001), item(2, 900000002), item(3, 900000003)]
    pages = [page(1, "Eins"), sql_row((2, 0, "Zwei", 0, "9" * 1000)), page(3, "Drei")]
    pinned = wikidata(tmp_path, props, pages, row_a_line=True)

    with pytest.raises(DumpUnreadable, match=rf"^{re.escape(PAGE)}: line [0-9]+ is past the limit$"):
        list(read_wikidata(tmp_path, pinned))
