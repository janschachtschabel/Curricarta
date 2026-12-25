"""``python -m app.authority.load`` (plan M3c B4): pinned dumps read into PostgreSQL and swapped for the
active release, one load at a time. The command runs whole here, against a database of its own; what a dump
names is invented."""

import gzip
import hashlib
import json
import os
import runpy
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.authority import files, load
from app.authority.files import Dump, DumpFile
from app.conversion.models import differing
from app.db import authority
from app.db.authority import Entry, Relation, Release, Source, active_release
from app.db.pool import SERVER_KEEPALIVES
from tests.authority.dumps import (
    SUBJECTS,
    dump,
    extract,
    gnd,
    item,
    page,
    preferred,
    record,
    wikidata,
    wikipedia,
)  # fmt: skip
from tests.authority.workbooks import workbook
from tests.support import kept_logging, without_settings_variables

pytestmark = pytest.mark.pg

BACKEND = Path(__file__).parents[2]
Dumps = dict[Source, Dump]


def pinned(folder: Path, listed: Dump) -> Dump:
    """``listed`` with its files as they lie in ``folder``."""
    return replace(listed, files=tuple(
        DumpFile(file.path, len(content), hashlib.sha256(content).hexdigest(), None)
        for file in listed.files
        for content in [(folder / file.path).read_bytes()]
    ))  # fmt: skip


def subjects(folder: Path, *names: str) -> Dumps:
    """A GND of these subjects, and of one place."""
    records = "".join(record(f"{number}-0", preferred(name)) for number, name in enumerate(names, 1))
    return {"gnd": pinned(folder, gnd(folder, records))}


def items(folder: Path, *titles: str) -> Dumps:
    props = [item(number, 900000000 + number) for number in range(1, len(titles) + 1)]
    pages = [page(number, title) for number, title in enumerate(titles, 1)]
    return {"wikidata": pinned(folder, wikidata(folder, props, pages))}


def articles(folder: Path, *titles: str) -> Dumps:
    lines = [extract(f"Q90000000{number}", title, f"{title}.") for number, title in enumerate(titles, 1)]
    return {"wikipedia": pinned(folder, wikipedia(folder, lines))}


@dataclass(frozen=True)
class Ended:
    code: int
    out: str
    err: str

    @property
    def counts(self) -> Any:
        (line,) = self.out.splitlines()
        return json.loads(line)


@pytest.fixture
def command(
    database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Iterator[Callable[..., Ended]]:
    def run(dumps: Dumps, *arguments: str, url: str = database_url) -> Ended:
        monkeypatch.setenv("DATABASE_URL", url)
        code = load.main([str(tmp_path), *arguments], dumps=dumps)
        said = capsys.readouterr()
        return Ended(code, said.out, said.err)

    with without_settings_variables(), kept_logging():
        yield run


@pytest.fixture
def db(database_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database_url, autocommit=True) as opened:
        yield opened


def names(db: psycopg.Connection) -> list[str]:
    """The entries that are read, by name."""
    found = db.execute(
        "SELECT e.label FROM authority_source s"
        " JOIN authority_entry e ON e.release_id = s.active_release_id ORDER BY e.label"
    )
    return [row[0] for row in found]


def outcomes(db: psycopg.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT source, last_outcome FROM authority_source").fetchall())


def releases(db: psycopg.Connection) -> int:
    found = db.execute("SELECT count(*) FROM authority_release").fetchone()
    assert found is not None
    return int(found[0])


def cut(db: psycopg.Connection) -> None:
    """End the load's session."""
    db.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
        " WHERE datname = current_database() AND pid <> pg_backend_pid()"
    )


def reading(monkeypatch: pytest.MonkeyPatch, meanwhile: Callable[[], None], source: Source = "gnd") -> None:
    """``meanwhile`` is done once the source's entries are read, before its release is whole."""
    reader = load.READERS[source]

    def read(folder: Path, dump: Dump) -> tuple[Iterable[Entry], Iterable[Relation]]:
        entries, relations = reader(folder, dump)

        def then() -> Iterator[Entry]:
            yield from entries
            meanwhile()

        return then(), relations

    monkeypatch.setitem(load.READERS, source, read)


def test_each_source_is_loaded_from_its_files(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    head = "conceptUri,preferredLabel,altLabels,description"
    iri = "http://data.europa.eu/esco"
    for name, text in (
        ("skills_de.csv", f"{head}\n{iri}/skill/1,Glimmern,,\n"),
        ("occupations_de.csv", f"{head},iscoGroup\n{iri}/occupation/1,Glimmerin,,,9998\n"),
        ("ISCOGroups_de.csv", f"{head},code\n{iri}/isco/C9998,Glimmerberufe,,,9998\n"),
    ):
        (tmp_path / name).write_text(text, encoding="utf-8")
    workbook(tmp_path / "systematic.xlsx", [["KldB", "Langbezeichnung"], ["99998", "Glimmerkunde"]])
    workbook(tmp_path / "names.xlsx", [["Berufsbenennung", "KldB"], ["Glimmerer/in", "99998"]])
    workbook(tmp_path / "key-isco08.xlsx", [["KldB", "ISCO", "Schwerpunkt"], ["99998", "9998", 1]])
    dumps = subjects(tmp_path, "Glimmer") | items(tmp_path, "Glimmerstein") | {
        "esco": pinned(tmp_path, dump("esco", "skills_de.csv", "occupations_de.csv", "ISCOGroups_de.csv")),
        "kldb": pinned(tmp_path, dump("kldb", "systematic.xlsx", "names.xlsx", "key-isco08.xlsx")),
        "wikipedia": articles(tmp_path, "Glimmern")["wikipedia"],
    }  # fmt: skip

    ended = command(dumps)

    assert ended.code == 0, ended.err
    assert ended.counts == {
        "wikidata": {"outcome": "loaded", "entries": 1, "dropped": 0},
        "gnd": {"outcome": "loaded", "entries": 2, "dropped": 0},
        "esco": {"outcome": "loaded", "entries": 3, "dropped": 0},
        "kldb": {"outcome": "loaded", "entries": 1, "dropped": 0},
        "wikipedia": {"outcome": "loaded", "entries": 1, "dropped": 0},
    }
    assert outcomes(db) == dict.fromkeys(("wikidata", "gnd", "esco", "kldb", "wikipedia"), "loaded")
    assert db.execute("SELECT from_id, to_id, rank FROM authority_relation").fetchall() == [
        ("99998", "9998", 1)
    ]


def test_a_release_of_introductions_leaves_the_others_alone(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    items_before = items(tmp_path, "Glimmern", "Schimmern")
    assert command(items_before).code == 0
    held = "SELECT release_id, id, label FROM authority_entry WHERE kind = 'item' ORDER BY id"
    labels = "SELECT source, label FROM authority_label ORDER BY label"
    before = db.execute(held).fetchall(), db.execute(labels).fetchall()

    # of the same items: a release's ids are its own
    assert command(articles(tmp_path, "Glimmern"), "wikipedia").counts["wikipedia"]["outcome"] == "loaded"
    ended = command(articles(tmp_path, "Glimmern (Licht)"), "wikipedia")

    assert ended.counts == {"wikipedia": {"outcome": "loaded", "entries": 1, "dropped": 1}}
    assert (db.execute(held).fetchall(), db.execute(labels).fetchall()) == before
    assert outcomes(db) == {"wikidata": "loaded", "wikipedia": "loaded"}
    assert releases(db) == 2
    # nor do the others touch it, whose loads name no list of it
    assert command(items_before).counts["wikidata"]["outcome"] == "unchanged"
    assert names(db) == ["Glimmern", "Glimmern (Licht)", "Schimmern"]


def test_a_new_release_takes_the_place_of_the_one_before(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    assert command(subjects(tmp_path, "Alt")).code == 0

    ended = command(subjects(tmp_path, "Neu", "Neuer"))

    assert ended.code == 0
    # two entries went, and the label of each
    assert ended.counts == {"gnd": {"outcome": "loaded", "entries": 3, "dropped": 4}}
    assert names(db) == ["Erfundenort", "Neu", "Neuer"]
    assert releases(db) == 1
    assert "gnd: loaded, 3 entries" in ended.err


def test_a_load_broken_off_leaves_the_release_before(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(authority, "BATCH", 1)  # what was read before the fault is written
    assert command(subjects(tmp_path, "Alt")).code == 0
    listed = subjects(tmp_path, "Neu", "Neuer")["gnd"]
    text = gzip.decompress((tmp_path / SUBJECTS).read_bytes())
    (tmp_path / SUBJECTS).write_bytes(gzip.compress(text[:-60]))  # cut short as it was made, and pinned so

    ended = command({"gnd": pinned(tmp_path, listed)})

    assert ended.code == 1
    assert ended.counts == {"gnd": {"outcome": "failed", "entries": 0, "dropped": 0}}
    assert f"gnd: {SUBJECTS} ends within a statement" in ended.err
    assert names(db) == ["Alt", "Erfundenort"]
    assert (releases(db), outcomes(db)) == (1, {"gnd": "failed"})


def test_two_loads_at_once_make_one(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dumps = subjects(tmp_path, "Wort")
    codes: list[int] = []

    def second() -> None:  # in a thread: a loop runs here
        other = threading.Thread(target=lambda: codes.append(load.main([str(tmp_path)], dumps=dumps)))
        other.start()
        other.join(30)

    reading(monkeypatch, second)

    ended = command(dumps)

    assert (ended.code, codes) == (0, [load.BUSY]) == (0, [3])
    assert len(ended.out.splitlines()) == 1  # the first one's
    assert "another load" in ended.err
    assert (releases(db), outcomes(db)) == (1, {"gnd": "loaded"})
    assert command(dumps).code == 0  # the lock is free again


def test_the_same_files_load_nothing(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dumps = subjects(tmp_path, "Wort")
    assert command(dumps).code == 0
    before = db.execute("SELECT id, loaded_at FROM authority_release").fetchall()
    first = db.execute("SELECT last_attempt_at FROM authority_source").fetchone()
    monkeypatch.delitem(load.READERS, "gnd")  # not read

    # whatever their order in the list
    ended = command({"gnd": replace(dumps["gnd"], files=dumps["gnd"].files[::-1])})

    assert ended.code == 0, ended.err
    assert ended.counts == {"gnd": {"outcome": "unchanged", "entries": 2, "dropped": 0}}
    assert db.execute("SELECT id, loaded_at FROM authority_release").fetchall() == before
    assert outcomes(db) == {"gnd": "unchanged"}
    last = db.execute("SELECT last_attempt_at FROM authority_source").fetchone()
    assert first is not None and last is not None and last[0] > first[0]


@pytest.mark.parametrize("corrected", [{"version": "2"}, {"released_on": date(2026, 1, 3)}])
def test_a_corrected_version_or_day_is_loaded_from_the_same_files(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, corrected: dict[str, Any]
) -> None:
    listed = subjects(tmp_path, "Wort")["gnd"]
    assert command({"gnd": listed}).code == 0
    mended = replace(listed, **corrected)

    ended = command({"gnd": mended})

    assert ended.counts == {"gnd": {"outcome": "loaded", "entries": 2, "dropped": 4}}
    assert db.execute("SELECT version, released_on FROM authority_release").fetchall() == [
        (mended.version, mended.released_on)
    ]


def test_an_unchanged_source_is_loaded_again_where_it_is_asked_for(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    dumps = items(tmp_path, "Titel") | subjects(tmp_path, "Wort")
    assert command(dumps).code == 0

    ended = command(dumps, "gnd", "--again")

    assert ended.code == 0, ended.err
    assert ended.counts == {"gnd": {"outcome": "loaded", "entries": 2, "dropped": 4}}
    assert (releases(db), names(db)) == (2, ["Erfundenort", "Titel", "Wort"])


def test_a_newer_release_stays_unless_the_older_is_asked_for(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    # a release of the operator's own list, then a run that forgot the list
    built_in = subjects(tmp_path, "Alt")
    (tmp_path / "new").mkdir()
    newer = subjects(tmp_path / "new", "Neu")["gnd"]
    moved = tuple(replace(file, path=f"new/{file.path}") for file in newer.files)
    listed = replace(newer, version="own-2", released_on=date(2029, 1, 2), files=moved)
    assert command({"gnd": listed}).code == 0

    ended = command(built_in)

    assert ended.code == 0, ended.err
    assert ended.counts == {"gnd": {"outcome": "kept", "entries": 2, "dropped": 0}}
    (warning,) = [line for line in ended.err.splitlines() if " is kept, " in line]
    assert "WARNING" in warning
    assert all(
        said in warning for said in ("own-2", f"older {built_in['gnd'].version} ", "--pins", "--again")
    )
    assert names(db) == ["Erfundenort", "Neu"]
    # no failure, and the table has no word of its own for it
    assert outcomes(db) == {"gnd": "unchanged"}

    for file in built_in["gnd"].files:  # nothing is read of the older one: its files may be gone
        (tmp_path / file.path).rename(tmp_path / f"{file.path}.away")
    assert command(built_in).counts["gnd"]["outcome"] == "kept"
    for file in built_in["gnd"].files:
        (tmp_path / f"{file.path}.away").rename(tmp_path / file.path)

    assert command(built_in, "gnd", "--again").counts["gnd"]["outcome"] == "loaded"
    assert names(db) == ["Alt", "Erfundenort"]


def test_a_much_smaller_release_is_refused(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    before = [f"Wort {number}" for number in range(9)]  # ten entries with the place
    assert command(subjects(tmp_path, *before)).code == 0

    ended = command(subjects(tmp_path, *before[:6]))  # seven

    assert ended.code == 1
    assert ended.counts["gnd"]["outcome"] == "failed"
    assert "gnd: fewer_entries: 7 " in ended.err and "--accept-fewer" in ended.err
    assert len(names(db)) == 10
    assert (releases(db), outcomes(db)) == (1, {"gnd": "failed"})

    assert command(subjects(tmp_path, *before[:7])).code == 0  # eight are 80 %
    assert command(subjects(tmp_path, "Wort"), "--accept-fewer", "gnd").code == 0
    assert len(names(db)) == 2


@pytest.mark.parametrize("fault", ["other bytes", "absent"])
def test_one_source_failing_lets_the_others_load(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, fault: str
) -> None:
    dumps = items(tmp_path, "Titel") | subjects(tmp_path, "Wort")
    amiss = tmp_path / dumps["wikidata"].files[0].path
    if fault == "absent":
        amiss.unlink()
    else:
        amiss.write_bytes(bytes(amiss.stat().st_size))

    ended = command(dumps)

    assert ended.code == 1
    assert {source: each["outcome"] for source, each in ended.counts.items()} == {
        "wikidata": "failed", "gnd": "loaded"
    }  # fmt: skip
    assert outcomes(db) == {"wikidata": "failed", "gnd": "loaded"}
    assert names(db) == ["Erfundenort", "Wort"]
    assert amiss.name in ended.err


@pytest.mark.parametrize("rewritten", ["other bytes", "the same bytes"])
def test_a_file_written_while_it_was_read_is_not_loaded(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    rewritten: str,
) -> None:  # fmt: skip
    dumps = subjects(tmp_path, "Wort")
    content = (tmp_path / SUBJECTS).read_bytes()

    def write() -> None:
        # the same bytes too: while they were written, a part of them alone was there to read
        time.sleep(0.05)
        (tmp_path / SUBJECTS).write_bytes(content if rewritten == "the same bytes" else content[::-1])

    reading(monkeypatch, write)

    ended = command(dumps)

    assert ended.code == 1
    assert "gnd: a file was written while it was read" in ended.err
    assert (releases(db), outcomes(db)) == (0, {"gnd": "failed"})


def test_a_source_without_a_pinned_dump_is_not_told_as_done(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    ended = command(subjects(tmp_path, "Wort"), "gnd", "kldb")

    assert ended.code == 1
    assert {source: each["outcome"] for source, each in ended.counts.items()} == {
        "gnd": "loaded", "kldb": "failed"
    }  # fmt: skip
    assert "kldb: no dump is pinned" in ended.err
    # not noted: the alert on it could end with another version of the service alone
    assert outcomes(db) == {"gnd": "loaded"}

    ended = command(subjects(tmp_path, "Wort"))  # none named: it is said, and no failure
    assert (ended.code, list(ended.counts)) == (0, ["gnd"])
    assert "kldb: no dump is pinned" in ended.err

    ended = command({})
    assert (ended.code, ended.out) == (1, "")
    assert "no dump is pinned" in ended.err


def test_an_optional_source_is_loaded_only_where_it_is_named(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    introductions = articles(tmp_path, "Glimmer")["wikipedia"]
    dumps = subjects(tmp_path, "Folge") | {"wikipedia": replace(introductions, optional=True)}

    ended = command(dumps)  # as after an update, by those who never asked for it

    assert (ended.code, list(ended.counts)) == (0, ["gnd"])
    assert outcomes(db) == {"gnd": "loaded"}
    assert "wikipedia: optional, it was left out" in ended.err
    assert "wikipedia: no dump is pinned" not in ended.err

    ended = command(dumps, "wikipedia")

    assert (ended.code, list(ended.counts)) == (0, ["wikipedia"])
    assert outcomes(db) == {"gnd": "loaded", "wikipedia": "loaded"}


def test_a_list_of_the_operator_s_own_is_loaded(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    built_in = subjects(tmp_path, "Alt") | items(tmp_path, "Glimmerstein")
    ended = command(built_in)
    assert (ended.code, names(db)) == (0, ["Alt", "Erfundenort", "Glimmerstein"])
    (tmp_path / "new").mkdir()
    newer = subjects(tmp_path / "new", "Neu")["gnd"]
    pins = tmp_path / "pins.json"
    listed = [{"path": f"new/{each.path}", "size": each.size, "sha256": each.sha256} for each in newer.files]
    pinned_new = {"version": "2", "released_on": "2026-02-03", "files": listed}
    pins.write_text(json.dumps({"gnd": pinned_new}), encoding="utf-8")

    ended = command(built_in, "--pins", str(pins))

    assert ended.code == 0, ended.err
    assert {source: each["outcome"] for source, each in ended.counts.items()} == {
        "wikidata": "unchanged", "gnd": "loaded"
    }  # fmt: skip
    assert names(db) == ["Erfundenort", "Glimmerstein", "Neu"]
    found = db.execute(
        "SELECT r.version, r.released_on FROM authority_source s"
        " JOIN authority_release r ON r.id = s.active_release_id WHERE s.source = 'gnd'"
    ).fetchone()
    assert found == ("2", date(2026, 2, 3))


def analyzed(db: psycopg.Connection) -> bool:
    """Whether the planner knows how many labels there are: a table never analyzed has -1."""
    found = db.execute("SELECT reltuples FROM pg_class WHERE relname = 'authority_label'").fetchone()
    assert found is not None
    return bool(found[0] > 0)


@pytest.mark.parametrize("step", ["_analyze", "drop_inactive"])
def test_what_a_run_broken_off_after_its_commit_left_is_done_by_the_next(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:  # fmt: skip
    assert command(subjects(tmp_path, "Alt")).code == 0
    db.execute("UPDATE pg_class SET reltuples = -1 WHERE relname = 'authority_label'")
    dumps = subjects(tmp_path, "Neu")
    seen: list[bool] = []

    async def broken(*_: object) -> int:
        seen.append(analyzed(db))
        raise OSError("broken off")

    with monkeypatch.context() as patched:
        patched.setattr(load, step, broken)
        ended = command(dumps)

    assert ended.code == 1
    assert seen == [step == "drop_inactive"]  # the statistics come first: the release is read already
    assert names(db) == ["Erfundenort", "Neu"]
    assert releases(db) == 2
    assert "gnd: loaded, 2 entries" in ended.err

    ended = command(dumps)

    assert ended.counts == {"gnd": {"outcome": "unchanged", "entries": 2, "dropped": 4}}
    assert (releases(db), analyzed(db), outcomes(db)) == (1, True, {"gnd": "unchanged"})


def test_an_outcome_that_cannot_be_written_hides_no_failure(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path
) -> None:
    db.execute("ALTER TABLE authority_source ADD CONSTRAINT never_failed CHECK (last_outcome <> 'failed')")
    dumps = items(tmp_path, "Titel") | subjects(tmp_path, "Wort")
    (tmp_path / dumps["wikidata"].files[0].path).write_bytes(b"")

    ended = command(dumps)

    assert ended.code == 1
    first, second = [line for line in ended.err.splitlines() if "ERROR" in line]
    assert "wikidata: not as pinned" in first
    assert "copy the pinned file there if you kept it" in first and "--pins" in first
    assert "never_failed" in second
    assert outcomes(db) == {"gnd": "loaded"}


def test_a_load_outlasts_the_timeouts_of_its_role(
    command: Callable[..., Ended], database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # as ALTER ROLE ... SET gives them to a session behind a pooler (docs/uebergabe/konfiguration.md)
    short = ("idle_in_transaction_session_timeout", "transaction_timeout", "idle_session_timeout",
             "statement_timeout")  # fmt: skip
    url = make_conninfo(database_url, options=" ".join(f"-c {name}=300" for name in short))
    reading(monkeypatch, lambda: time.sleep(0.6))

    def slowly(*arguments: Any) -> list[str]:  # large files, no transaction open
        time.sleep(0.6)
        return differing(*arguments)

    monkeypatch.setattr("app.authority.load.differing", slowly)

    ended = command(subjects(tmp_path, "Wort"), url=url)

    assert ended.code == 0, ended.err


def test_the_server_notices_a_load_whose_host_is_gone(
    command: Callable[..., Ended], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept: dict[str, int] = {}

    async def asking(connection: psycopg.AsyncConnection, source: Source) -> Release | None:
        for name in SERVER_KEEPALIVES:
            found = await (await connection.execute("SELECT current_setting(%s)", (name,))).fetchone()
            assert found is not None
            kept[name] = int(found[0])
        return await active_release(connection, source)

    monkeypatch.setattr("app.authority.load.active_release", asking)

    assert command(subjects(tmp_path, "Wort")).code == 0
    assert kept == SERVER_KEEPALIVES


def test_a_load_cut_off_from_the_database_is_made_up_by_the_next(
    command: Callable[..., Ended], db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert command(subjects(tmp_path, "Alt")).code == 0
    dumps = subjects(tmp_path, "Neu")
    with monkeypatch.context() as patched:
        reading(patched, lambda: cut(db))
        assert command(dumps).code == 1

    assert (releases(db), names(db)) == (1, ["Alt", "Erfundenort"])

    ended = command(dumps)  # the lock went with the session

    assert ended.code == 0, ended.err
    assert (releases(db), names(db)) == (1, ["Erfundenort", "Neu"])


def test_a_load_asks_no_net(
    command: Callable[..., Ended], database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = {"127.0.0.1", "::1", "localhost", conninfo_to_dict(database_url).get("host")}
    connect, resolve = socket.socket.connect, socket.getaddrinfo

    def locked(opened: socket.socket, address: Any) -> None:
        assert address[0] in own, "a socket to another host"
        connect(opened, address)

    def known(host: Any, *arguments: Any, **options: Any) -> Any:
        assert host in own, "the address of another host"
        return resolve(host, *arguments, **options)

    monkeypatch.setattr(socket.socket, "connect", locked)
    monkeypatch.setattr(socket.socket, "connect_ex", locked)
    monkeypatch.setattr(socket, "getaddrinfo", known)
    dumps = {
        source: replace(each, files=tuple(replace(f, url="https://dumps.example.org/x") for f in each.files))
        for source, each in subjects(tmp_path, "Wort").items()
    }

    assert command(dumps).code == 0
    (tmp_path / SUBJECTS).unlink()  # nor for a file that is missing
    ended = command(dumps)
    assert ended.code == 1
    assert "FileNotFoundError" in ended.err


def test_the_command_has_no_client_of_the_net() -> None:
    ended = subprocess.run(
        [sys.executable, "-c", "import sys, app.authority.load; sys.exit('httpx2' in sys.modules)"],
        cwd=BACKEND,
        check=False,
    )

    assert ended.returncode == 0


WORD = "Geheimwort"


@pytest.mark.parametrize("fault", ["none", "a row refused", "the reader's", "the connection cut", "both"])
def test_the_output_names_no_entry(
    command: Callable[..., Ended], db: psycopg.Connection, database_url: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:  # fmt: skip
    dumps = subjects(tmp_path, WORD, f"{WORD} zwei")

    def fail() -> None:
        raise ValueError(WORD)

    def both() -> None:  # the rollback fails too, of which psycopg warns
        cut(db)
        fail()

    if fault == "a row refused":  # its message quotes the row
        db.execute(f"ALTER TABLE authority_entry ADD CONSTRAINT not_this CHECK (label <> '{WORD}')".encode())
    elif fault != "none":
        reading(
            monkeypatch, {"the reader's": fail, "the connection cut": lambda: cut(db), "both": both}[fault]
        )
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    ended = command(dumps)

    assert ended.code == (0 if fault == "none" else 1)
    said = ended.out + ended.err
    assert WORD not in said
    assert "Traceback" not in said
    access = conninfo_to_dict(database_url)
    assert str(access["dbname"]) not in said
    assert not access.get("password") or str(access["password"]) not in said
    told = {"a row refused": "not_this", "the reader's": "ValueError", "none": "loaded"}
    assert told.get(fault, "gnd: ") in ended.err


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["folder", "lexicon"],
        ["gnd"],
        ["folder", "--accept-few"],
        ["folder", "--accept"],
        ["folder", "--again"],
    ],
)
def test_a_call_amiss_ends_with_2(arguments: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as ended:
        load.main(arguments, dumps={})

    assert ended.value.code == 2
    assert (
        "usage: python -m app.authority.load <folder> [wikidata] [gnd] [esco] [kldb] [wikipedia]"
        " [--accept-fewer] [--again] [--pins <file.json>]\n" in capsys.readouterr().err
    )


def test_the_module_runs_as_the_operators_run_it(
    command: Callable[..., Ended], database_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setattr(files, "DUMPS", subjects(tmp_path, "Wort"))
    monkeypatch.setattr(sys, "argv", ["load", str(tmp_path)])
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("LOG_FORMAT", "json")
    monkeypatch.delitem(sys.modules, "app.authority.load")  # else runpy warns of the module it finds

    with pytest.raises(SystemExit) as ended:
        runpy.run_module("app.authority.load", run_name="__main__")

    said = capsys.readouterr()
    assert ended.value.code == 0
    assert json.loads(said.out) == {"gnd": {"outcome": "loaded", "entries": 2, "dropped": 0}}
    assert "app.authority.load" in {json.loads(line)["logger"] for line in said.err.splitlines()}


def test_a_database_away_ends_with_1_in_one_log_line(command: Callable[..., Ended], tmp_path: Path) -> None:
    wrong = "away-invented"  # an invented password: no server listens
    url = make_conninfo("postgresql://curricarta@127.0.0.1:1/curricarta", password=wrong)

    ended = command(subjects(tmp_path, "Wort"), url=url)

    assert (ended.code, ended.out) == (1, "")
    (line,) = ended.err.splitlines()
    assert "the load stopped: " in line
    assert wrong not in ended.err
    assert os.environ["DATABASE_URL"] not in ended.err
