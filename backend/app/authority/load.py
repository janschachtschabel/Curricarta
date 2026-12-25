"""``python -m app.authority.load <folder> [wikidata] [gnd] [esco] [kldb] [wikipedia] [--accept-fewer]
[--again] [--pins <file.json>]``: the dumps of authority data (app/authority/files.py) read from ``<folder>``
into PostgreSQL, each source's release swapped for the one before (app/db/authority.py); where none is named,
every source of the list but the optional one, Wikipedia. Run by the operator with the database and without
the net: app/authority/fetch.py has it the other way round, and nothing it found is relied on here.

One load at a time, under a session's advisory lock on its own direct connection, never a pooler's
transaction mode: the lock and the settings of the session would stay behind on one that others get next. No
timeout of its role ends it, as a release is one transaction, minutes long. Until that ends, VACUUM gives back
no row deleted meanwhile, in any table of the database: a large load belongs in a quiet hour.

A source that fails leaves the release before it active and the other sources to load. For each, in this
order:

1. where the active release is of a later day (``released_on``) than the list's, it stays: ``kept``, with a
   warning, and on with 4; no file is looked at. So a run that forgot ``--pins`` does not put the older
   release back; ``--again`` does, for the sources named;
2. its files are checked by size and SHA-256. The release that is active was made of the same ones
   and has the list's version and day: ``unchanged``, on with 4. ``--again`` loads it all the same, for the
   sources named: after a reader was mended;
3. they are read and the release is written, in ONE transaction. It is rolled back where a reader or a table
   refuses, where a file was written meanwhile, and where the release has fewer than 80 % of the entries of
   the active one (``fewer_entries``), unless ``--accept-fewer`` says that this is meant. The commit makes
   it active, with its outcome ``loaded``;
4. ANALYZE, at once: until then searches are planned by the statistics of the release before;
5. the releases no longer active go, in short transactions;
6. ``unchanged`` or ``failed`` is noted in ``authority_source``, in a transaction of its own; ``kept`` as
   ``unchanged``, for the table has no other word for a run that was none and no failure.

A source that has no dump pinned is said on stderr and never noted: no run of this version could end the
alert on it. It is a failure where it was named, and left out where none was.

A run killed before the commit leaves the release before, and nothing of the new one. Killed after it, it
leaves the new one active and whole, with old statistics (before 4), or with releases nobody reads (before
or within 5); before 6 it leaves the outcome of the attempt before. The next run finds the files
``unchanged`` and does 4 to 6.

``--pins`` names the operator's own list, whose sources take the place of the pinned ones
(app/authority/pins.py): it is read before the settings and the database, and one that is amiss is a call
amiss. A source loaded by it needs it at every later load. Without it the pinned edition is meant: it is not
loaded where it is of an earlier day (``kept``), and takes the place of the operator's where it is not.

Prints one line of JSON with counts alone: for each source its ``outcome`` (``loaded``, ``unchanged``,
``kept``, ``failed``), the ``entries`` of the release this run loaded or found (0 where it failed before), and
``dropped``, the rows of releases before. Neither it nor the log says what an entry is called: of an error of
the database, whose text quotes the row, the log has the class and the constraint. Exit code 0 when every
source is loaded, unchanged or kept, 1 when one failed or nothing could be tried (then without JSON), 2 for
a call amiss, 3 where another load holds the lock.
"""

import argparse
import asyncio
import contextlib
import hashlib
import json
import logging
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal, get_args

import psycopg

from app.authority.esco import read_esco
from app.authority.files import DUMPS, NEXT_STEP, Dump, DumpUnreadable, unasked
from app.authority.gnd import read_gnd
from app.authority.kldb import read_kldb
from app.authority.pins import PinsRefused, with_pins
from app.authority.wikidata import read_wikidata
from app.authority.wikipedia import read_wikipedia
from app.conversion.models import ModelFile, differing
from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.authority import Entry, Relation, Release, Source, active_release, drop_inactive, replace_release
from app.db.pool import CONNECTION_OPTIONS, SERVER_KEEPALIVES

log = logging.getLogger("app.authority.load")  # also when run as __main__

SOURCES: Final[tuple[Source, ...]] = get_args(Source)
BUSY: Final = 3
LOCK_KEY: Final = 0x6B6B_612D_6175_7468  # the load's own, beside the migration's (app/db/migrate.py)
ENOUGH_PERCENT: Final = 80  # of the active release's entries

Reader = Callable[[Path, Dump], tuple[Iterable[Entry], Iterable[Relation]]]
READERS: Final[dict[Source, Reader]] = {
    "wikidata": lambda folder, dump: (read_wikidata(folder, dump), ()),
    "gnd": lambda folder, dump: (read_gnd(folder, dump), ()),
    "esco": lambda folder, dump: (read_esco(folder, dump), ()),
    "kldb": read_kldb,
    "wikipedia": lambda folder, dump: (read_wikipedia(folder, dump), ()),
}

# No timeout, though its role may have some (docs/uebergabe/konfiguration.md): the session idles while files
# are checked, its transaction while they are read. So the keepalives alone end a session whose host is gone
_SESSION: Final = {
    "statement_timeout": 0,
    "transaction_timeout": 0,
    "idle_session_timeout": 0,
    "idle_in_transaction_session_timeout": 0,
    **SERVER_KEEPALIVES,
}
_ANALYZE: Final = (
    "ANALYZE authority_release, authority_source, authority_entry, authority_label, authority_relation"
)
_NOT_PINNED: Final = "no dump is pinned in this version"
# The source's row is made by its first attempt, whatever came of it
_NOTE: Final = """
INSERT INTO authority_source (source, last_attempt_at, last_outcome) VALUES (%s, now(), %s)
ON CONFLICT (source) DO UPDATE SET last_attempt_at = EXCLUDED.last_attempt_at,
    last_outcome = EXCLUDED.last_outcome
"""


class LoadBusy(Exception):
    """Another load holds the lock."""


class Refused(Exception):
    """A dump that is not loaded, in words without anything it holds."""


@dataclass
class Loaded:
    outcome: Literal["loaded", "unchanged", "kept", "failed"] = "failed"
    entries: int = 0  # of the release this run loaded or found active
    dropped: int = 0  # rows of releases no longer active


async def load(
    connection: psycopg.AsyncConnection, folder: Path, dumps: Mapping[Source, Dump],
    wanted: Sequence[Source], *, accept_fewer: bool, again: bool,
) -> dict[Source, Loaded]:  # fmt: skip
    """What came of each of the ``wanted`` sources, as the module says, on ``connection`` in autocommit; its
    session holds the lock meanwhile. LoadBusy where another session holds it."""
    found = await (await connection.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,))).fetchone()
    if not (found and found[0]):
        raise LoadBusy
    try:
        return {
            source: await _attempted(connection, folder, source, dumps.get(source), accept_fewer, again)
            for source in wanted
        }
    finally:
        # a failed unlock must not hide what came of the load; the lock goes with the session then
        with contextlib.suppress(psycopg.Error):
            await connection.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


async def _attempted(
    connection: psycopg.AsyncConnection, folder: Path, source: Source, dump: Dump | None,
    accept_fewer: bool, again: bool,
) -> Loaded:  # fmt: skip
    done = Loaded()
    if dump is None:  # not noted: the alert on it would last until another version pins one
        log.error("%s: %s", source, _NOT_PINNED)
        return done
    try:
        await _load(connection, folder, source, dump, accept_fewer, again, done)
    except Exception as error:  # any: the next source is tried too
        done.outcome = "failed"
        log.error("%s: %s", source, _cause(error))
        try:
            await _note(connection, source, "failed")
        except psycopg.Error as second:
            log.error("%s: its failure is not noted in the database: %s", source, _cause(second))
    return done


async def _load(
    connection: psycopg.AsyncConnection, folder: Path, source: Source, dump: Dump,
    accept_fewer: bool, again: bool, done: Loaded,
) -> None:  # fmt: skip
    """``done`` is filled step by step: what a later one meets does not undo the commit."""
    before = await active_release(connection, source)
    if before and not again and dump.released_on < before.released_on:
        log.warning(
            "%s: version %s of %s is kept, the older %s of %s was not loaded; name the newer one's list "
            "(--pins), or ask for the older one (--again %s)",
            source, before.version, before.released_on, dump.version, dump.released_on, source,
        )  # fmt: skip
        done.outcome, done.entries = "kept", before.entries
    else:
        await _replace(connection, folder, source, dump, before, accept_fewer, again, done)
    log.info("%s: %s, %d entries", source, done.outcome, done.entries)
    await _analyze(connection)
    done.dropped = await drop_inactive(connection, source)
    if done.outcome != "loaded":  # that one is noted by its commit
        await _note(connection, source, "unchanged")


async def _replace(
    connection: psycopg.AsyncConnection, folder: Path, source: Source, dump: Dump, before: Release | None,
    accept_fewer: bool, again: bool, done: Loaded,
) -> None:  # fmt: skip
    """The files checked, and loaded where ``before`` was not made of the same ones."""
    written = _written(folder, dump)
    if amiss := differing(folder, [ModelFile(file.path, file.size, file.sha256) for file in dump.files]):
        raise Refused(f"not as pinned: {', '.join(amiss)}; fetch them, or {NEXT_STEP}")
    # in one order, whatever that of the list: the same files are the same release
    files_hash = hashlib.sha256("".join(sorted(file.sha256 for file in dump.files)).encode()).hexdigest()
    pinned = (files_hash, dump.version, dump.released_on)
    if before and not again and (before.files_hash, before.version, before.released_on) == pinned:
        done.outcome, done.entries = "unchanged", before.entries
    else:
        async with connection.transaction():
            made = await replace_release(
                connection, source, dump.version, dump.released_on, files_hash, *READERS[source](folder, dump)
            )
            if _written(folder, dump) != written:
                raise Refused("a file was written while it was read")
            least = 0 if accept_fewer else ENOUGH_PERCENT
            if before is not None and made.entries * 100 < before.entries * least:
                raise Refused(
                    f"fewer_entries: {made.entries} are fewer than {ENOUGH_PERCENT} % of the {before.entries}"
                    " of the active release; --accept-fewer loads them"
                )
        done.outcome, done.entries = "loaded", made.entries


def _written(folder: Path, dump: Dump) -> list[tuple[int, ...]]:
    """What the system tells of the last writing of each file; OSError where one is absent. Compared before
    the check and after the reading, it shows a file written in between, also one that has its bytes again:
    a second check of the hash would not, and would read all files once more."""
    found = [(folder / file.path).stat() for file in dump.files]
    return [(each.st_ino, each.st_size, each.st_mtime_ns, each.st_ctime_ns) for each in found]


async def _analyze(connection: psycopg.AsyncConnection) -> None:
    await connection.execute(_ANALYZE)


async def _note(connection: psycopg.AsyncConnection, source: Source, outcome: str) -> None:
    async with connection.transaction():
        await connection.execute(_NOTE, (source, outcome))


def _cause(error: Exception) -> str:
    """What went wrong, in one line and without any data. The words of this module and of the readers have
    none; of any other error its class, with the constraint or the file it names."""
    if isinstance(error, Refused | DumpUnreadable):
        return str(error)
    named = None
    if isinstance(error, psycopg.Error):
        named = error.diag.constraint_name
    elif isinstance(error, OSError) and isinstance(error.filename, str):
        named = Path(error.filename).name
    return type(error).__name__ + (f" ({named})" if named else "")


async def _run(
    settings: Settings, folder: Path, dumps: Mapping[Source, Dump], wanted: Sequence[Source],
    *, accept_fewer: bool, again: bool,
) -> dict[Source, Loaded]:  # fmt: skip
    url = settings.database_url.get_secret_value()
    options = {**CONNECTION_OPTIONS, "application_name": "curricarta-authority"}
    async with await psycopg.AsyncConnection.connect(url, autocommit=True, **options) as connection:
        for name, value in _SESSION.items():
            await connection.execute("SELECT set_config(%s, %s, false)", (name, str(value)))
        return await load(connection, folder, dumps, wanted, accept_fewer=accept_fewer, again=again)


def main(argv: Sequence[str] | None = None, *, dumps: Mapping[Source, Dump] = DUMPS) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.authority.load",
        usage=(
            f"%(prog)s <folder> {' '.join(f'[{source}]' for source in SOURCES)}"
            " [--accept-fewer] [--again] [--pins <file.json>]"
        ),
        allow_abbrev=False,
    )
    parser.add_argument("folder")
    parser.add_argument("sources", nargs="*")
    parser.add_argument(
        "--accept-fewer", action="store_true",
        help=f"load a release with fewer than {ENOUGH_PERCENT} %% of the entries of the active one",
    )  # fmt: skip
    parser.add_argument(
        "--again",
        action="store_true",
        help="load the sources named though their files are unchanged, or older than the active release",
    )
    parser.add_argument("--pins", help="a list of files whose sources take the place of the pinned ones")
    args = parser.parse_intermixed_args(sys.argv[1:] if argv is None else list(argv))
    if args.folder in SOURCES:
        parser.error("the folder is missing")
    if unknown := set(args.sources) - set(SOURCES):
        parser.error(f"no source: {', '.join(sorted(unknown))}")
    if args.again and not args.sources:
        parser.error("--again needs the sources to load again")
    if args.pins is not None:
        try:
            dumps = with_pins(dumps, Path(args.pins), datetime.now(UTC).date())
        except PinsRefused as refused:
            parser.error(f"--pins: {refused}")
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    wanted = [source for source in SOURCES if source in (args.sources or unasked(dumps))]
    if not wanted:
        log.error(_NOT_PINNED)
        return 1
    try:
        done = asyncio.run(
            _run(
                settings, Path(args.folder), dumps, wanted, accept_fewer=args.accept_fewer, again=args.again
            ),
            loop_factory=asyncio.SelectorEventLoop,
        )
    except LoadBusy:
        log.warning("another load holds the lock: nothing loaded")
        return BUSY
    except Exception as error:  # any failure ends the command in one line, never a traceback
        log.error("the load stopped: %s", _cause(error))
        return 1
    if not args.sources:
        for source in SOURCES:
            if source not in dumps:
                log.warning("%s: %s, it was left out", source, _NOT_PINNED)
            elif source not in wanted:
                log.info("%s: optional, it was left out; name it to load it", source)
    sys.stdout.write(json.dumps({source: asdict(each) for source, each in done.items()}) + "\n")
    sys.stdout.flush()
    return 1 if any(each.outcome == "failed" for each in done.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
