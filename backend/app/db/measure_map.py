"""``python -m app.db.measure_map <database> --statements <n> [--searches <n>] [--seed <n>]``: how long the
queries of the map take - the table of what is held, the lists behind it, the search in the wording, the
editors' list of what is to be frozen - among curricula of so many statements (plan M4 A6).

For a new database of its own, migrated and with the vocabulary loaded, on a server for tests: it writes
invented curricula into it (app/db/measure_map_data.py), some minutes for 100,000 statements; the first batch
tells how long the rest takes. It refuses a database that is not the one named, or that holds a document, a
concept, an account or an entry of the register. It takes nothing away again: drop the database afterwards,
also after a run that broke off.

It prints p50 and p95 in ms of each query, asked ``--searches`` times over one connection and as often over
eight at a time, each connection having asked it once before; what the tables of the map take on disk; and how
many sections a search reads. That is to be the same for a word that is everywhere and for one nobody wrote:
the time would else tell a reader that a word stands where they may not read (app/db/wording_search.py).

Exit code 1 for a database it does not take, or where the search read more for one word than for the other,
the times then printed already; 2 for a call amiss."""

import argparse
import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from functools import partial
from time import perf_counter
from typing import Any, Final
from uuid import UUID

import psycopg

from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.coverage import Cell, holdings
from app.db.document_page import PageFilters, documents_page
from app.db.measure_candidates import percentile, tell, whole_number
from app.db.measure_data import NotEmpty, check_empty
from app.db.measure_map_data import STATEMENTS, Filled, fill
from app.db.pool import CONNECTION_OPTIONS
from app.db.register_known import known_addresses, known_cells, read_register
from app.db.settling import settling_page
from app.db.source_queries import Reader
from app.db.wording_search import SearchFilters, search_wording
from app.domain.grades import SCHOOL_SECTOR
from app.domain.standing import Listed

log = logging.getLogger("app.db.measure_map")  # also when run as __main__

AT_ONCE: Final = (1, 8)  # connections
FOLLOWED: Final = 50  # drafts the editors' page asks for by their ids while their checks run
_TABLES: Final = ("section_words", "document_measure", "specification_facet")
_INDEXES: Final = ("node_rejected", "anchor_unchecked")

_NOBODY: Final = UUID(int=1)  # an account that has no document of its own

type Ask = Callable[[psycopg.AsyncConnection, Filled], Awaitable[object]]


class ReadsByTheWord(Exception):
    """A search reads as many sections as the word asked for lets it."""


@dataclass(frozen=True)
class Query:
    name: str
    ask: Ask


async def _table(
    connection: psycopg.AsyncConnection, filled: Filled, *, register: bool = False, **asked: Any
) -> None:
    """As GET /coverage counts what is held here, or all of its answer: with what the ``register`` knows,
    which the rules tell in this process, one asking after the other."""
    cell = Cell(sector="school", **asked)
    async with connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        await holdings(connection, cell, SCHOOL_SECTOR)
        if not register:
            return
        entries = await read_register(connection, SCHOOL_SECTOR)
    await asyncio.to_thread(lambda: known_cells(cell, known_addresses(entries)))


async def _list(connection: psycopg.AsyncConnection, filled: Filled, cell: Cell | None) -> None:
    await documents_page(
        connection, _asking(_NOBODY, edits=False), PageFilters(cell=cell), limit=50, offset=0
    )


async def _search(
    connection: psycopg.AsyncConnection, filled: Filled, *, word: str, by_editor: bool
) -> None:  # fmt: skip
    asking = _asking(filled.editor if by_editor else _NOBODY, edits=by_editor)
    await search_wording(connection, asking, getattr(filled, word), SearchFilters(), limit=20, offset=0)


async def _settling(
    connection: psycopg.AsyncConnection, filled: Filled, state: Listed | None, *, proposals: bool,
    followed: bool = False,
) -> None:  # fmt: skip
    await settling_page(
        connection, _asking(filled.editor, edits=True), region=None, sector=None, state=state, limit=50,
        offset=0, proposals=proposals, documents=set(filled.drafts[:FOLLOWED]) if followed else None,
    )  # fmt: skip


def _asking(account: UUID, *, edits: bool) -> Reader:
    """Who asks of the invented curricula, on a service that tells what the rights allow."""
    return Reader(account, sees_all=edits, verbatim="full", opened=True)


QUERIES: Final = (
    Query("table, what is held", _table),
    Query("table of a stage and a school", partial(_table, stage="lower_secondary", school_form="gymnasium")),
    Query("table, with the register", partial(_table, register=True)),
    Query("list behind a cell", partial(_list, cell=Cell("school", "DE-NW", "deutsch"))),
    Query("list of all", partial(_list, cell=None)),
    Query("search, a frequent word", partial(_search, word="frequent", by_editor=False)),
    Query("search, an unknown word", partial(_search, word="unknown", by_editor=False)),
    Query("search, with own drafts", partial(_search, word="frequent", by_editor=True)),
    Query("settling, with proposals", partial(_settling, state="gaps", proposals=True)),
    Query("settling, without", partial(_settling, state="ready", proposals=False)),
    Query("settling, some followed", partial(_settling, state=None, proposals=False, followed=True)),
)


async def measure(url: str, args: argparse.Namespace) -> None:
    """Fill the database, ask it and print; NotEmpty for one that is not the measure's own."""
    async with await psycopg.AsyncConnection.connect(
        url, autocommit=True, **CONNECTION_OPTIONS
    ) as connection:
        await check_empty(connection, args.database)
        begun = perf_counter()
        filled = await fill(connection, args.statements, args.seed)
        await connection.execute("VACUUM ANALYZE")  # else the server's own comes amid the measure
        log.info("written in %.0f s; asking", perf_counter() - begun)
        await _tell_about(connection, args, filled)
        for query in QUERIES:
            for count in AT_ONCE:
                tell(_row(query.name, count, await _timed(url, query, filled, count, args.searches)))
        read = {word: await _sections_read(connection, word) for word in (filled.frequent, filled.unknown)}
    if len(set(read.values())) > 1:
        told = ", ".join(f"{word}: {count}" for word, count in read.items())
        raise ReadsByTheWord(f"the search reads more or fewer sections by the word: {told}")
    tell("", f"a search reads {read[filled.unknown]} sections, whatever the word")


async def _tell_about(
    connection: psycopg.AsyncConnection, args: argparse.Namespace, filled: Filled
) -> None:  # fmt: skip
    cursor = await connection.execute(
        "SELECT current_setting('server_version'), current_setting('shared_buffers'),"
        " pg_size_pretty(pg_database_size(current_database())), (SELECT count(*) FROM section_words)"
    )
    server, buffers, size, sections = await cursor.fetchone() or ("", "", "", 0)
    cursor = await connection.execute(
        "SELECT name, pg_total_relation_size(name::regclass) / 1048576.0 FROM unnest(%s::text[]) name",
        ([*_TABLES, *_INDEXES],),
    )
    sizes = {name: float(taken) for name, taken in await cursor.fetchall()}
    others = ", ".join(f"{name} {taken:.1f} MB" for name, taken in sizes.items() if name != "section_words")
    tell(
        f"curricula: {filled.documents}, statements: {filled.documents * STATEMENTS}, seed: {args.seed}",
        f"PostgreSQL {server}, shared_buffers {buffers}, database {size}",
        f"section_words: {sections:,} rows, {sizes['section_words']:.0f} MB",
        others,
        f"written for the map: {filled.renewed} curricula in {filled.renewed_s:.1f} s",
        "",
        f"{'query':<34}{'connections':>12}{'times':>8}{'p50 ms':>10}{'p95 ms':>10}",
    )


def _row(name: str, connections: int, times: Sequence[float]) -> str:
    middle, late = percentile(times, 0.5), percentile(times, 0.95)
    return f"{name:<34}{connections:>12}{len(times):>8}{middle:>10.1f}{late:>10.1f}"


async def _timed(url: str, query: Query, filled: Filled, connections: int, searches: int) -> list[float]:
    """How long each asking took, in ms, over so many connections at a time, ``searches`` together or a few
    more; each asks once before, which is not counted."""
    async with AsyncExitStack() as opened:
        each = [
            await opened.enter_async_context(
                await psycopg.AsyncConnection.connect(url, autocommit=True, **CONNECTION_OPTIONS)
            )
            for _ in range(connections)
        ]
        await asyncio.gather(*(query.ask(connection, filled) for connection in each))

        async def asked(connection: psycopg.AsyncConnection) -> list[float]:
            times = []
            for _ in range(-(-searches // connections)):
                begun = perf_counter()
                await query.ask(connection, filled)
                times.append((perf_counter() - begun) * 1000)
            return times

        return [time for times in await asyncio.gather(*map(asked, each)) for time in times]


class _Noted(psycopg.AsyncConnection[Any]):
    """A connection that has the server tell of each query of the sections' words how it went about it."""

    read: list[int]

    async def execute(self, query: Any, params: Any = None, **options: Any) -> Any:
        if "section_words" in str(query):
            told = await super().execute("EXPLAIN (ANALYZE, FORMAT JSON) " + query, params)
            row = await told.fetchone()
            assert row is not None  # noqa: S101 - EXPLAIN answers
            self.read.append(_rows_read(row[0][0]["Plan"]))
        return await super().execute(query, params, **options)


async def _sections_read(connection: psycopg.AsyncConnection, word: str) -> int:
    """Of how many sections the search for the word looked at the words, before it chose what to show."""
    async with await _Noted.connect(
        connection.info.dsn, password=connection.info.password, autocommit=True, **CONNECTION_OPTIONS
    ) as noted:
        noted.read = []
        await search_wording(noted, _asking(_NOBODY, edits=False), word, SearchFilters(), limit=20, offset=0)
        return noted.read[0]


def _rows_read(plan: dict[str, Any], once: int = 0) -> int:
    """The rows of section_words the plan read, whether they fitted or not. PostgreSQL 17 rounds a node's rows
    to whole ones for each loop, here for each document: so what fitted is told by ``once``, the rows of the
    nearest node above that ran a single time, which joins the documents to their sections."""
    if plan["Actual Loops"] == 1:
        once = plan["Actual Rows"]
    rows = 0
    if plan.get("Relation Name") == "section_words":
        dropped = plan.get("Rows Removed by Filter", 0) + plan.get("Rows Removed by Index Recheck", 0)
        rows = once + dropped * plan["Actual Loops"]
    return rows + sum(_rows_read(below, once) for below in plan.get("Plans", []))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.db.measure_map", description="How long the queries of the map take."
    )
    parser.add_argument("database", help="its name, as DATABASE_URL has it")
    parser.add_argument("--statements", required=True, type=whole_number(STATEMENTS, 5_000_000))
    parser.add_argument("--searches", default=200, type=whole_number(1, 10_000), help="of a query")
    parser.add_argument("--seed", default=1, type=whole_number(0, 2**32))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(sys.argv[1:] if argv is None else list(argv))  # a call amiss exits with 2
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    try:
        asyncio.run(
            measure(settings.database_url.get_secret_value(), args), loop_factory=asyncio.SelectorEventLoop
        )
    except (NotEmpty, ReadsByTheWord) as refused:
        log.error("%s", refused)
        return 1
    log.info("done; drop this database: it holds nothing but the measure's inventions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
