"""``python -m app.db.measure_candidates --concepts <n> [--others <n>] [--searches <n>] [--seed <n>]
[--hnsw]``: how long the search for candidates (app/db/candidates.py) takes among so many concepts (plan M3b
I1).

For a new database of its own, migrated and with the vocabulary loaded, on a server for tests: it writes
invented concepts, a document's texts and other documents' vectors into it (app/db/measure_data.py), and
refuses one that holds a document, a concept or an account. It takes nothing away again: drop the database
afterwards, also after a run that broke off.

It prints p50 and p95 in ms, with the number of searches, of each variant for one text and for ``BATCH`` at
once, as the link stage asks. ``text`` and ``m2v`` are the search's two channels alone; what ``text_m2v_moz``
takes longer than ``text_m2v`` is the second model's. ``found`` counts the texts whose concept is among the 40
offered: each says one concept's label as the end of a compound, among all the labels that end so by accident.
The words are invented, so it tells variants and sizes apart, not how good the search is
(app/quality/retrieval_report.py does).

With ``--hnsw`` it builds an approximate index in that database and holds it against the exact search
(app/db/measure_index.py). Exit code 1 for a database it does not take, 2 for a call amiss."""

import argparse
import asyncio
import logging
import math
import sys
from collections.abc import Callable, Sequence
from time import perf_counter
from typing import Final, get_args

import psycopg

from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.candidates import Variant, candidates_for
from app.db.measure_data import Filled, NotEmpty, check_empty, fill
from app.db.measure_index import compare
from app.db.measure_words import Words, invented
from app.db.pool import CONNECTION_OPTIONS
from app.embedding.base import EMBEDDERS

log = logging.getLogger("app.db.measure_candidates")  # also when run as __main__

BATCH: Final = 10  # texts a question of the link stage holds (plan M3b V9)
SEARCHES_A_BATCH: Final = 5  # timed searches of one text for each of a batch, which takes longer
VERSIONS: Final = {name: known.version for name, known in EMBEDDERS.items()}


def percentile(times: Sequence[float], share: float) -> float:
    """The time that ``share`` of ``times`` do not exceed."""
    return sorted(times)[math.ceil(share * len(times)) - 1]


async def measure(connection: psycopg.AsyncConnection, args: argparse.Namespace) -> list[str]:
    """The lines of the report; NotEmpty for a database that is not the measure's own."""
    await check_empty(connection)
    begun = perf_counter()
    batches = -(-args.searches // SEARCHES_A_BATCH)
    log.info("writing %d concepts and %d vectors a model of other documents", args.concepts, args.others)
    words = invented(args.concepts, max(args.searches, batches * BATCH), args.seed)
    filled = await fill(connection, words, args.others, args.seed)
    log.info("written in %.0f s; searching", perf_counter() - begun)
    lines = await _about(connection, args)
    lines.append("{:<14}{:>6}{:>10}{:>10}{:>10}{:>10}".format(
        "variant", "texts", "searches", "p50 ms", "p95 ms", "found"
    ))  # fmt: skip
    for variant in get_args(Variant):
        alone, found = await _timed(connection, words, filled, variant, args.searches, 1)
        lines.append(_row(variant, 1, alone) + f"{f'{found}/{args.searches}':>10}")
        together, _ = await _timed(connection, words, filled, variant, batches, BATCH)
        lines.append(_row(variant, BATCH, together))
        log.info("%s searched", variant)
    if args.hnsw:
        made = await compare(connection, filled.sought[: args.searches], log.info)
        lines += [
            "", "m2v, the first 200 of the confirmed concepts, the distance alone:",
            _row("exact", 1, made.exact), _row("hnsw", 1, made.by_index),
            f"recall at 40: {made.recall:.3f} ({args.searches} searches), built in {made.build_s:.1f} s",
        ]  # fmt: skip
    return lines


async def _about(connection: psycopg.AsyncConnection, args: argparse.Namespace) -> list[str]:
    cursor = await connection.execute(
        "SELECT current_setting('server_version'), current_setting('shared_buffers'),"
        " pg_size_pretty(pg_database_size(current_database()))"
    )
    server, buffers, size = await cursor.fetchone() or ("", "", "")
    return [
        f"concepts: {args.concepts}, other documents' vectors a model: {args.others}, seed: {args.seed}",
        f"PostgreSQL {server}, shared_buffers {buffers}, database {size}",
        "",
    ]


async def _timed(
    connection: psycopg.AsyncConnection,
    words: Words,
    filled: Filled,
    variant: Variant,
    searches: int,
    size: int,
) -> tuple[list[float], int]:
    """How long each of ``searches`` took of ``size`` texts, in ms, after one that is not counted; and of how
    many texts the concept was found."""
    times: list[float] = []
    found = 0
    for turn in range(-1, searches):
        start = max(turn, 0) * size
        begun = perf_counter()
        lists = await candidates_for(
            connection, filled.sought[start : start + size], document_id=filled.document_id,
            versions=VERSIONS, variant=variant,
        )  # fmt: skip
        if turn < 0:
            continue
        times.append((perf_counter() - begun) * 1000)
        for asked, candidates in zip(words.asked[start : start + size], lists, strict=True):
            found += filled.concepts[asked.concept] in {each.concept_id for each in candidates}
    return times, found


def _row(name: str, texts: int, times: Sequence[float]) -> str:
    middle, late = percentile(times, 0.5), percentile(times, 0.95)
    return f"{name:<14}{texts:>6}{len(times):>10}{middle:>10.1f}{late:>10.1f}"


def _count(least: int, most: int) -> Callable[[str], int]:
    def check(value: str) -> int:
        if not value.isdecimal() or not least <= int(value) <= most:
            raise argparse.ArgumentTypeError(f"a number from {least} to {most}")
        return int(value)

    return check


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.db.measure_candidates", description="How long the search for candidates takes."
    )
    parser.add_argument("--concepts", required=True, type=_count(300, 500_000))
    parser.add_argument("--others", type=_count(0, 2_000_000), help="default: twice the concepts")
    parser.add_argument("--searches", default=50, type=_count(1, 10_000), help="of one text, a variant")
    parser.add_argument("--seed", default=1, type=_count(0, 2**32))
    parser.add_argument("--hnsw", action="store_true", help="compare an approximate index")
    return parser


async def _measured(settings: Settings, args: argparse.Namespace) -> list[str]:
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(
        url, autocommit=True, **CONNECTION_OPTIONS
    ) as connection:
        return await measure(connection, args)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(sys.argv[1:] if argv is None else list(argv))  # a call amiss exits with 2
    if args.others is None:
        args.others = 2 * args.concepts
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    try:
        lines = asyncio.run(_measured(settings, args), loop_factory=asyncio.SelectorEventLoop)
    except NotEmpty as refused:
        log.error("%s", refused)
        return 1
    print("\n".join(lines))
    log.info("done; drop this database: it holds nothing but the measure's inventions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
