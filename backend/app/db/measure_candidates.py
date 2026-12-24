"""``python -m app.db.measure_candidates <database> --concepts <n> [--proposals <n>] [--others <n>]
[--searches <n>] [--seed <n>] [--hnsw]``: how long the search for candidates (app/db/candidates.py) takes
among so many concepts (plan M3b I1).

For a new database of its own, migrated and with the vocabulary loaded, on a server for tests: it writes
invented concepts, a document's texts and other documents' proposals and vectors into it
(app/db/measure_data.py). It refuses a database that is not the one named, or that holds a document, a concept
or an account. It takes nothing away again: drop the database afterwards, also after a run that broke off.

It prints p50 and p95 in ms, with the number of searches, of each variant: for one text of a few, of about 30
and of about 100 words, as statements are searched whole, and for ``BATCH`` texts at once, as the link stage
asks, short ones and mixed. ``text`` and ``m2v`` are the search's two channels alone; what ``text_m2v_moz``
takes longer than ``text_m2v`` is the second model's. ``found`` counts the texts whose concept is among the 40
offered: each says one concept's label as the end of a compound, among all the labels that end so by accident.
A longer text speaks of many concepts besides, so there ``found`` says little. The words are
invented, so it tells variants and sizes apart, not how good the search is (app/quality/retrieval_report.py
does).

With ``--hnsw`` it then builds an approximate index in that database and holds it against the exact search
(app/db/measure_index.py). Exit code 1 for a database it does not take or an index that failed, the times then
printed already; 2 for a call amiss."""

import argparse
import asyncio
import logging
import math
import sys
from collections.abc import Callable, Sequence
from time import perf_counter
from typing import Final, get_args
from uuid import UUID

import psycopg

from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.candidates import Variant, candidates_for
from app.db.measure_data import Filled, NotEmpty, Target, check_empty, fill
from app.db.measure_index import FIRST, POOL, IndexFailed, compare
from app.db.measure_words import KINDS, invented
from app.db.pool import CONNECTION_OPTIONS
from app.embedding.base import EMBEDDERS

log = logging.getLogger("app.db.measure_candidates")  # also when run as __main__

BATCH: Final = 10  # texts a question of the link stage holds (plan M3b V9)
MIXED: Final = {"short": 6, "30": 3, "100": 1}  # the texts of a mixed batch, by their kind
SEARCHES_A_BATCH: Final = 5  # timed searches of one text for each of a batch, which takes longer
VERSIONS: Final = {name: known.version for name, known in EMBEDDERS.items()}


def percentile(times: Sequence[float], share: float) -> float:
    """The time that ``share`` of ``times`` do not exceed."""
    return sorted(times)[math.ceil(share * len(times)) - 1]


async def measure(connection: psycopg.AsyncConnection, args: argparse.Namespace) -> None:
    """Fill the database, search it and print; NotEmpty for one that is not the measure's own."""
    await check_empty(connection, args.database)
    begun = perf_counter()
    batches = -(-args.searches // SEARCHES_A_BATCH)
    log.info("writing the concepts, and what other documents hold")
    words = invented(args.concepts, args.proposals, max(args.searches, batches * BATCH), args.seed)
    filled = await fill(connection, words, args.others, args.seed)
    log.info("written in %.0f s; searching", perf_counter() - begun)
    await _tell_about(connection, args)
    asked = filled.asked
    sizes: list[tuple[str, list[Sequence[Target]]]] = [
        (kind, [[text] for text in asked[kind][: args.searches]]) for kind in KINDS
    ]
    sizes += [
        ("short", [asked["short"][turn * BATCH :][:BATCH] for turn in range(batches)]),
        ("mixed", [
            [text for kind, count in MIXED.items() for text in asked[kind][turn * count :][:count]]
            for turn in range(batches)
        ]),
    ]  # fmt: skip
    for variant in get_args(Variant):
        for kind, searches in sizes:
            times, found = await _timed(connection, filled.document_id, variant, searches)
            texts = sum(map(len, searches))
            _tell(_row(variant, len(searches[0]), kind, times) + f"{f'{found}/{texts}':>10}")
    if args.hnsw:
        await _hold_against_index(connection, filled, args.searches)


async def _hold_against_index(connection: psycopg.AsyncConnection, filled: Filled, searches: int) -> None:
    sought = [text.sought for text in filled.asked["short"][:searches]]
    made = await compare(connection, filled.document_id, sought, log.info)
    _tell(
        "", f"HNSW beside the exact search, m2v, the first {POOL} of the confirmed concepts:",
        _row("exact", 1, "short", made.exact), _row("hnsw", 1, "short", made.by_index),
        f"kept of the exact first {FIRST}: {made.first:.3f}, of the {POOL} handed on: {made.pool:.3f},"
        f" of the {FIRST} offered by text_m2v_moz: {made.offered:.3f} ({len(sought)} searches)",
        f"built in {made.build_s:.1f} s",
    )  # fmt: skip


async def _tell_about(connection: psycopg.AsyncConnection, args: argparse.Namespace) -> None:
    cursor = await connection.execute(
        "SELECT current_setting('server_version'), current_setting('shared_buffers'),"
        " pg_size_pretty(pg_database_size(current_database()))"
    )
    server, buffers, size = await cursor.fetchone() or ("", "", "")
    _tell(
        f"concepts: {args.concepts}, seed: {args.seed}",
        f"other documents' proposals: {args.proposals}, vectors of their texts a model: {args.others}",
        f"PostgreSQL {server}, shared_buffers {buffers}, database {size}",
        "",
        f"{'variant':<14}{'texts':>6}{'words':>7}{'searches':>10}{'p50 ms':>10}{'p95 ms':>10}{'found':>10}",
    )


def _tell(*lines: str) -> None:
    """Print at once: what breaks off later loses nothing."""
    print("\n".join(lines), flush=True)


async def _timed(
    connection: psycopg.AsyncConnection, document_id: UUID, variant: Variant,
    searches: Sequence[Sequence[Target]],
) -> tuple[list[float], int]:  # fmt: skip
    """How long each of ``searches`` took, in ms, after one that is not counted; and of how many texts the
    concept was found."""
    times: list[float] = []
    found = 0
    for turn, texts in enumerate([searches[0], *searches]):
        sought = [text.sought for text in texts]
        begun = perf_counter()
        lists = await candidates_for(
            connection, sought, document_id=document_id, versions=VERSIONS, variant=variant
        )
        if turn == 0:
            continue
        times.append((perf_counter() - begun) * 1000)
        for text, candidates in zip(texts, lists, strict=True):
            found += text.concept_id in {each.concept_id for each in candidates}
    return times, found


def _row(name: str, texts: int, words: str, times: Sequence[float]) -> str:
    middle, late = percentile(times, 0.5), percentile(times, 0.95)
    return f"{name:<14}{texts:>6}{words:>7}{len(times):>10}{middle:>10.1f}{late:>10.1f}"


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
    parser.add_argument("database", help="its name, as DATABASE_URL has it")
    parser.add_argument("--concepts", required=True, type=_count(300, 500_000))
    parser.add_argument("--proposals", type=_count(0, 2_000_000), help="default: twice the concepts")
    parser.add_argument("--others", type=_count(0, 2_000_000), help="default: twice the concepts")
    parser.add_argument("--searches", default=20, type=_count(1, 10_000), help="of one text, a variant")
    parser.add_argument("--seed", default=1, type=_count(0, 2**32))
    parser.add_argument("--hnsw", action="store_true", help="compare an approximate index")
    return parser


async def _measured(settings: Settings, args: argparse.Namespace) -> None:
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(
        url, autocommit=True, **CONNECTION_OPTIONS
    ) as connection:
        await measure(connection, args)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(sys.argv[1:] if argv is None else list(argv))  # a call amiss exits with 2
    for name in ("proposals", "others"):
        if getattr(args, name) is None:
            setattr(args, name, 2 * args.concepts)
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    try:
        asyncio.run(_measured(settings, args), loop_factory=asyncio.SelectorEventLoop)
    except (NotEmpty, IndexFailed) as refused:
        log.error("%s", refused)
        return 1
    log.info("done; drop this database: it holds nothing but the measure's inventions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
