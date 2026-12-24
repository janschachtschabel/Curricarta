"""An approximate index held against the exact search by vectors (plan M3b I1, V5), on the measure's own
database (app/db/measure_candidates.py ``--hnsw``): what the search would give up, and win, where the plan's
limit is passed. The service has no such index, and its query would not take one as it stands: it chooses
the vectors first (app/db/candidates.py, ``offered_m2v``). Compared is the query it would come to, for the
confirmed concepts alone: the document's own proposals are few and stay exact.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Final

import psycopg
from psycopg import sql

from app.db.candidates import Sought
from app.embedding.base import EMBEDDERS

FIRST: Final = 40
POOL: Final = 200  # what the channel gives to the fusion, and so what the walk through the index looks at
_KNOWN = EMBEDDERS["m2v"]
_OF: Final = sql.SQL(
    "model = 'm2v' AND model_version = {} AND document_id IS NULL AND vector IS NOT NULL"
).format(sql.Literal(_KNOWN.version))
_VECTOR: Final = sql.SQL("(vector::halfvec({}))").format(sql.Literal(_KNOWN.dimensions))
_NEAREST: Final = sql.SQL(
    "SELECT subject_id FROM embedding WHERE {} ORDER BY {} <=> %s::halfvec LIMIT {}"
).format(_OF, _VECTOR, sql.Literal(POOL))
_INDEX: Final = sql.SQL(
    "CREATE INDEX measure_hnsw ON embedding USING hnsw ({} halfvec_cosine_ops) WHERE {}"
).format(_VECTOR, _OF)


@dataclass(frozen=True)
class Compared:
    recall: float  # of the exact first 40, those among the first 40 by the index
    exact: Sequence[float]  # ms a search
    by_index: Sequence[float]
    build_s: float


async def compare(
    connection: psycopg.AsyncConnection, sought: Sequence[Sought], say: Callable[[str], None]
) -> Compared:
    """Search the first ``POOL`` of each text exactly, build the index and search again. The last thing done
    with the connection and the database: the index and the settings stay."""
    await connection.execute("SET jit = off")  # as the service searches
    cursor = await connection.execute(
        "SELECT vector::text FROM embedding WHERE subject_id = ANY(%s) AND model = 'm2v' ORDER BY subject_id",
        ([each.subject_id for each in sought],),
    )
    vectors = [vector for (vector,) in await cursor.fetchall()]
    exact, exact_ms = await _searched(connection, vectors)
    say("building the HNSW index")
    begun = perf_counter()
    # in one process: a container's shared memory is often too small for several
    await connection.execute("SET max_parallel_maintenance_workers = 0")
    await connection.execute("SET maintenance_work_mem = '256MB'")
    await connection.execute(_INDEX)
    build_s = perf_counter() - begun
    await connection.execute(sql.SQL("SET hnsw.ef_search = {}").format(sql.Literal(POOL)))
    # every other way needs a sort, which the planner would choose for a small table
    await connection.execute("SET enable_sort = off")
    plan = await connection.execute(sql.SQL("EXPLAIN ") + _NEAREST, (vectors[0],))
    if not any("measure_hnsw" in line for (line,) in await plan.fetchall()):
        raise RuntimeError("the search does not take the index")
    found, found_ms = await _searched(connection, vectors)
    kept = sum(len(set(one[:FIRST]) & set(two[:FIRST])) for one, two in zip(exact, found, strict=True))
    return Compared(kept / sum(len(each[:FIRST]) for each in exact), exact_ms, found_ms, build_s)


async def _searched(
    connection: psycopg.AsyncConnection, vectors: Sequence[str]
) -> tuple[list[list[object]], list[float]]:
    """What each vector is nearest to, and how long it took, in ms."""
    lists, times = [], []
    for vector in vectors:
        begun = perf_counter()
        cursor = await connection.execute(_NEAREST, (vector,), prepare=False)
        lists.append([subject for (subject,) in await cursor.fetchall()])
        times.append((perf_counter() - begun) * 1000)
    return lists, times
