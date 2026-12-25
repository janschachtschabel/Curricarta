"""Releases of authority data (app/db/authority.py; plan M3c A1): written beside the active one and swapped
whole, the ones before taken away in batches. Every entry is invented."""

import asyncio
import logging
import weakref
from collections.abc import AsyncIterator, Iterator
from datetime import date
from typing import Any

import psycopg
import pytest

from app.db import authority
from app.db.authority import Entry, Relation, Release, Source, active_release, drop_inactive, replace_release
from app.db.migrate import migrate

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

DAY, HASH = date(2026, 12, 1), "0" * 64


@pytest.fixture
async def connection(database_url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    migrate(database_url)
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as opened:
        yield opened


def entry(id: str, label: str, *alternatives: str, **changes: Any) -> Entry:
    values = {
        "kind": "item", "description": None, "code": None, "same_as": None, "ambiguous": False,
    } | changes  # fmt: skip
    return Entry(id=id, label=label, alternatives=alternatives, **values)


async def replaced(
    connection: psycopg.AsyncConnection, *entries: Entry, version: str = "1", source: Source = "wikidata"
) -> Release:
    return await replace_release(connection, source, version, DAY, HASH, entries, ())


async def rows(connection: psycopg.AsyncConnection, query: str) -> list[tuple[Any, ...]]:
    return await (await connection.execute(query.encode())).fetchall()


async def counts(connection: psycopg.AsyncConnection) -> list[tuple[Any, ...]]:
    """Each release's version with its entries, labels and relations."""
    return await rows(connection, (
        "SELECT version, (SELECT count(*) FROM authority_entry WHERE release_id = r.id),"
        " (SELECT count(*) FROM authority_label WHERE release_id = r.id),"
        " (SELECT count(*) FROM authority_relation WHERE release_id = r.id)"
        " FROM authority_release r ORDER BY version"
    ))  # fmt: skip


async def test_a_release_is_kept_as_it_was_read(connection: psycopg.AsyncConnection) -> None:
    assert await active_release(connection, "kldb") is None
    entries = [
        entry("99999", "Erfundene Berufe (ohne Leitung)", "Erfinder/in", "die Erfindung", kind="kldb",
              description="Wer erfindet.", code="99999"),
        entry("99998", "Erfundene Gruppe", kind="kldb", same_as="Q900000001", ambiguous=True),
    ]  # fmt: skip

    made = await replace_release(
        connection, "kldb", "2020", DAY, HASH, iter(entries), iter([Relation("99999", "9999", 1)])
    )

    assert (made.source, made.version, made.released_on, made.files_hash, made.entries) == (
        "kldb", "2020", DAY, HASH, 2
    )  # fmt: skip
    assert await active_release(connection, "kldb") == made
    assert await active_release(connection, "esco") is None
    assert await rows(connection, (
        "SELECT id, kind, label, description, code, same_as, ambiguous FROM authority_entry ORDER BY id"
    )) == [
        ("99998", "kldb", "Erfundene Gruppe", None, None, "Q900000001", True),
        ("99999", "kldb", "Erfundene Berufe (ohne Leitung)", "Wer erfindet.", "99999", None, False),
    ]  # fmt: skip
    assert await rows(connection, (
        "SELECT entry_id, source, label, label_key, base_key, role FROM authority_label"
        " ORDER BY entry_id, role DESC, label COLLATE \"C\""
    )) == [
        ("99998", "kldb", "Erfundene Gruppe", "erfundene gruppe", "erfundene gruppe", "pref"),
        ("99999", "kldb", "Erfundene Berufe (ohne Leitung)", "erfundene berufe (ohne leitung)",
         "erfundene berufe", "pref"),
        ("99999", "kldb", "Erfinder/in", "erfinder/in", "erfinder/in", "alt"),
        ("99999", "kldb", "die Erfindung", "erfindung", "erfindung", "alt"),
    ]  # fmt: skip
    assert await rows(connection, "SELECT from_id, to_id, rank FROM authority_relation") == [
        ("99999", "9999", 1)
    ]
    assert await rows(connection, (
        "SELECT source, last_outcome, last_attempt_at IS NOT NULL FROM authority_source"
    )) == [("kldb", "loaded", True)]  # fmt: skip


async def test_a_reader_sees_one_release_whole(
    database_url: str, connection: psycopg.AsyncConnection
) -> None:
    await replaced(connection, entry("Q900000001", "Alt"), entry("Q900000002", "Alt zwei"))
    seen: list[list[tuple[Any, ...]]] = []
    with psycopg.connect(database_url, autocommit=True) as reader:

        def look() -> None:
            seen.append(reader.execute(
                "SELECT r.version, r.entries, e.label FROM authority_source s"
                " JOIN authority_release r ON r.id = s.active_release_id"
                " JOIN authority_entry e ON e.release_id = r.id ORDER BY e.id"
            ).fetchall())  # fmt: skip

        def relations() -> Iterator[Relation]:
            look()  # its entries are written, nothing is committed
            yield Relation("Q900000001", "Q900000003", 1)
            look()

        new = [entry("Q900000001", "Neu"), entry("Q900000003", "Neu drei")]
        await replace_release(connection, "wikidata", "2", DAY, HASH, iter(new), relations())
        look()

    before = [("1", 2, "Alt"), ("1", 2, "Alt zwei")]
    assert seen == [before, before, [("2", 2, "Neu"), ("2", 2, "Neu drei")]]


@pytest.mark.parametrize("fault", ["the reader breaks off", "an entry comes twice", "a relation comes twice"])
async def test_a_replacement_that_fails_changes_nothing(
    connection: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    monkeypatch.setattr(authority, "BATCH", 1)  # what fails comes after what is written
    before = await replaced(connection, entry("Q900000001", "Alt"))
    state = await rows(connection, "SELECT * FROM authority_source")

    def entries() -> Iterator[Entry]:
        yield entry("Q900000001", "Neu")
        yield entry("Q900000002", "Neu zwei")
        if fault == "the reader breaks off":
            raise OSError("cut short")
        if fault == "an entry comes twice":
            yield entry("Q900000001", "Neu")

    twice = [Relation("a", "b", 1)] * (2 if fault == "a relation comes twice" else 1)
    with pytest.raises((OSError, psycopg.errors.UniqueViolation)):
        await replace_release(connection, "wikidata", "2", DAY, HASH, entries(), twice)

    assert await active_release(connection, "wikidata") == before
    assert await rows(connection, "SELECT * FROM authority_source") == state
    assert await counts(connection) == [("1", 1, 1, 0)]


async def test_a_caller_may_still_refuse_what_was_written(connection: psycopg.AsyncConnection) -> None:
    # the loader does, where the release has far fewer entries than the one before
    before = await replaced(connection, entry("Q900000001", "Alt"))

    async with connection.transaction(force_rollback=True):
        assert (await replaced(connection, version="2")).entries == 0

    assert await active_release(connection, "wikidata") == before


async def test_entries_are_read_as_they_are_written(
    connection: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(authority, "BATCH", 10)
    alive: weakref.WeakSet[Entry] = weakref.WeakSet()
    most = 0

    def entries() -> Iterator[Entry]:
        nonlocal most
        for number in range(100):
            made = entry(f"Q9{number:08}", f"Eintrag {number}")
            alive.add(made)
            most = max(most, len(alive))
            yield made

    made = await replace_release(connection, "wikidata", "1", DAY, HASH, entries(), ())

    assert made.entries == 100
    assert most <= 21  # a batch, the one before it and the entry just read


async def test_inactive_releases_go_in_batches_and_the_active_stays(
    connection: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    for version in ("0a", "0b"):
        await replaced(connection, entry("1", "Andere"), version=version, source="gnd")
    other = await active_release(connection, "gnd")
    for version in ("1", "2", "3"):
        await replace_release(
            connection, "wikidata", version, DAY, HASH,
            (entry(f"Q90000000{number}", f"Eintrag {number}", "Name") for number in range(3)),
            [Relation("Q900000000", "Q900000001", 1)],
        )  # fmt: skip
    active = await active_release(connection, "wikidata")
    sizes: list[int] = []
    execute = psycopg.AsyncConnection.execute

    async def counted(self: Any, query: Any, *args: Any, **kwargs: Any) -> Any:
        cursor = await execute(self, query, *args, **kwargs)
        if "DELETE" in str(query):
            sizes.append(cursor.rowcount)
        return cursor

    with monkeypatch.context() as patched:
        patched.setattr(psycopg.AsyncConnection, "execute", counted)
        dropped = await drop_inactive(connection, "wikidata", batch=4)

    assert dropped == 2 * (3 + 6 + 1)
    assert max(sizes) == 4
    assert await counts(connection) == [("0a", 1, 1, 0), ("0b", 1, 1, 0), ("3", 3, 6, 1)]
    assert await active_release(connection, "wikidata") == active
    assert await active_release(connection, "gnd") == other
    assert await drop_inactive(connection, "wikidata") == 0


async def test_a_drop_broken_off_is_taken_up_by_the_next(
    connection: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    for version in ("1", "2"):
        await replaced(connection, entry("Q900000001", "Eins", "Zwei", "Drei"), version=version)
    transaction = psycopg.AsyncConnection.transaction
    begun = 0

    def broken(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal begun
        begun += 1
        if begun == 3:
            raise OSError("stopped")
        return transaction(self, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(psycopg.AsyncConnection, "transaction", broken)
        with pytest.raises(OSError, match="stopped"):
            await drop_inactive(connection, "wikidata", batch=1)

    assert await counts(connection) == [("1", 1, 1, 0), ("2", 1, 3, 0)]  # each batch for itself
    assert await drop_inactive(connection, "wikidata") == 2
    assert await counts(connection) == [("2", 1, 3, 0)]


async def test_a_release_another_session_drops_is_passed_by(
    database_url: str, connection: psycopg.AsyncConnection
) -> None:
    # taken up beside the other, it would lose its row while rows of it are left
    for version in ("1", "2"):
        await replaced(connection, entry("Q900000001", "Eins"), version=version)
    async with (
        await psycopg.AsyncConnection.connect(database_url, autocommit=True) as other,
        other.transaction(),
    ):
        assert await drop_inactive(other, "wikidata") == 2
        assert await asyncio.wait_for(drop_inactive(connection, "wikidata"), 20) == 0

    assert await counts(connection) == [("2", 1, 1, 0)]


async def test_two_replacements_and_two_drops_at_once_leave_one_release_whole(
    database_url: str, connection: psycopg.AsyncConnection
) -> None:
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as other:
        both = [entry(f"Q9{number:08}", f"Eintrag {number}") for number in range(50)]
        made = await asyncio.wait_for(asyncio.gather(
            replaced(connection, *both, version="1"), replaced(other, *both, version="2")
        ), 60)  # fmt: skip
        active = await active_release(connection, "wikidata")
        assert active in made

        dropped = await asyncio.wait_for(asyncio.gather(
            drop_inactive(connection, "wikidata", batch=7), drop_inactive(other, "wikidata", batch=7)
        ), 60)  # fmt: skip

    assert sum(dropped) == 100
    assert active is not None
    assert await counts(connection) == [(active.version, 50, 50, 0)]


async def test_a_label_past_the_key_s_bytes_is_counted_out(
    connection: psycopg.AsyncConnection, caplog: pytest.LogCaptureFixture
) -> None:
    # folded, this letter is two of five bytes
    fits, past = "\N{GREEK SMALL LETTER ALPHA WITH PERISPOMENI AND YPOGEGRAMMENI}" * 400, "a" * 501
    caplog.set_level(logging.INFO, logger="app.db.authority")

    await replaced(connection, entry("Q900000001", fits, fits + "a", past, "?!"))

    assert await rows(connection, "SELECT label, octet_length(label_key) FROM authority_label") == [
        (fits, 2000)
    ]
    assert "3 labels left out" in caplog.text
    assert fits not in caplog.text and "?!" not in caplog.text


@pytest.mark.parametrize("sign", ["\0", "\ud800"], ids=["nul", "surrogate"])
async def test_a_name_the_database_cannot_keep_is_counted_out(
    connection: psycopg.AsyncConnection, caplog: pytest.LogCaptureFixture, sign: str
) -> None:
    caplog.set_level(logging.INFO, logger="app.db.authority")

    await replaced(connection, entry("Q900000001", "Eins", f"Zwei{sign}", "Drei"))

    assert await rows(connection, "SELECT label FROM authority_label ORDER BY label") == [
        ("Drei",),
        ("Eins",),
    ]
    assert "1 labels left out" in caplog.text


async def test_the_log_says_whether_a_release_is_committed(
    connection: psycopg.AsyncConnection, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.db.authority")
    async with connection.transaction(force_rollback=True):
        await replaced(connection, entry("Q900000001", "Eins"))
    await replaced(connection, entry("Q900000001", "Eins"))

    open_, done = (record.getMessage() for record in caplog.records)
    assert "not yet committed" in open_
    assert "committed" in done and "not yet" not in done


async def test_a_load_clears_the_failure_before_it(connection: psycopg.AsyncConnection) -> None:
    await replaced(connection, entry("Q900000001", "Alt"))
    await connection.execute(
        "UPDATE authority_source SET last_outcome = 'failed', last_attempt_at = '2026-01-01T00:00Z'"
    )

    made = await replaced(connection, entry("Q900000001", "Neu"), version="2")

    assert await rows(connection, (
        "SELECT active_release_id, last_outcome, last_attempt_at FROM authority_source"
    )) == [(made.id, "loaded", made.loaded_at)]  # fmt: skip


async def test_an_entry_no_key_names_stays_with_its_other_names(connection: psycopg.AsyncConnection) -> None:
    await replaced(connection, entry("Q900000001", "!!!", "Ausrufezeichen"))

    assert await rows(connection, "SELECT label FROM authority_entry") == [("!!!",)]
    assert await rows(connection, "SELECT label, role FROM authority_label") == [("Ausrufezeichen", "alt")]


async def test_articles_are_loaded_without_labels(
    connection: psycopg.AsyncConnection, caplog: pytest.LogCaptureFixture
) -> None:
    # they are read by their item alone, never searched
    article = entry("Q900000001", "Glimmern", kind="article", description="Glimmern ist erfunden.")

    with caplog.at_level(logging.INFO, "app.db.authority"):
        made = await replaced(connection, article, source="wikipedia")

    assert await active_release(connection, "wikipedia") == made
    assert await rows(connection, "SELECT id, kind, label, description FROM authority_entry") == [
        ("Q900000001", "article", "Glimmern", "Glimmern ist erfunden.")
    ]
    assert await counts(connection) == [("1", 1, 0, 0)]
    assert "1 entries, 0 labels, 0 labels left out" in caplog.text
