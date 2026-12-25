"""An approximate index held against the exact search by vectors (plan M3b I1, V5), on the measure's own
database (app/db/measure_candidates.py ``--hnsw``): what the search would give up, and win, where the plan's
limit is passed. The service has no such index, and its query would not take one as it stands: it compares
every vector the document may see (app/db/candidates.py, ``by_moz``). Compared is the query it would come to,
for the confirmed concepts alone: the document's own proposals are few and stay exact. What is offered in the
end is put together here from the channels (``offered_by``), as the service has no place to hand it another
list.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Final
from uuid import UUID

import psycopg
from psycopg import sql

from app.db.candidates import RRF_K, Sought, concept_candidates
from app.embedding.base import MOZ

FIRST: Final = 40
POOL: Final = 200  # what the channel gives to the fusion, and so what the walk through the index looks at
_OF: Final = sql.SQL(
    "model = 'moz' AND model_version = {} AND document_id IS NULL AND vector IS NOT NULL"
).format(sql.Literal(MOZ.version))
_VECTOR: Final = sql.SQL("(vector::halfvec({}))").format(sql.Literal(MOZ.dimensions))
_NEAREST: Final = sql.SQL(
    "SELECT subject_id, {vector} <=> %s::halfvec AS gap FROM embedding WHERE {of} ORDER BY gap LIMIT {pool}"
).format(vector=_VECTOR, of=_OF, pool=sql.Literal(POOL))
_INDEX: Final = sql.SQL(
    "CREATE INDEX measure_hnsw ON embedding USING hnsw ({} halfvec_cosine_ops) WHERE {}"
).format(_VECTOR, _OF)


class IndexFailed(Exception):
    """There is nothing to compare with."""


@dataclass(frozen=True)
class Compared:
    first: float  # the share of the exact first 40 that the index gives as the first 40
    pool: float  # of the 200 the channel hands on
    offered: float  # of the 40 offered in the end, words with it
    exact: Sequence[float]  # ms a search
    by_index: Sequence[float]
    build_s: float


async def compare(
    connection: psycopg.AsyncConnection, document_id: UUID, sought: Sequence[Sought],
    say: Callable[[str], None],
) -> Compared:  # fmt: skip
    """Search the first ``POOL`` of each text exactly, build the index and search again. The last thing
    done with the connection and the database: the index and the settings stay."""
    await connection.execute("SET jit = off")  # as the service searches
    exact, exact_ms = await _searched(connection, sought)
    say("building the HNSW index")
    begun = perf_counter()
    # in one process: a container's shared memory is often too small for several
    await connection.execute("SET max_parallel_maintenance_workers = 0")
    await connection.execute("SET maintenance_work_mem = '256MB'")
    try:
        await connection.execute(_INDEX)
    except psycopg.Error as error:
        raise IndexFailed(f"the index was not built: {type(error).__name__}") from error
    build_s = perf_counter() - begun
    offered = [await offered_by(connection, document_id, *each) for each in zip(sought, exact, strict=True)]
    await connection.execute(sql.SQL("SET hnsw.ef_search = {}").format(sql.Literal(POOL)))
    # every other way needs a sort, which the planner would choose for a small table
    await connection.execute("SET enable_sort = off")
    vector = await _vector(connection, sought[0])
    plan = await connection.execute(sql.SQL("EXPLAIN ") + _NEAREST, (vector,))
    if not any("measure_hnsw" in line for (line,) in await plan.fetchall()):
        raise IndexFailed("the search does not take the index")
    found, found_ms = await _searched(connection, sought)
    await connection.execute("RESET enable_sort")
    anew = [await offered_by(connection, document_id, *each) for each in zip(sought, found, strict=True)]
    return Compared(
        _kept(exact, found, FIRST), _kept(exact, found, POOL), _kept(offered, anew, FIRST),
        exact_ms, found_ms, build_s,
    )  # fmt: skip


def _kept(exact: Sequence[Sequence[UUID]], found: Sequence[Sequence[UUID]], first: int) -> float:
    kept = sum(len(set(one[:first]) & set(two[:first])) for one, two in zip(exact, found, strict=True))
    return kept / sum(len(each[:first]) for each in exact)


async def offered_by(
    connection: psycopg.AsyncConnection, document_id: UUID, sought: Sought, by_vector: Sequence[UUID]
) -> list[UUID]:
    """What ``text_moz`` would offer, were ``by_vector`` what its moz channel found: ranked together with the
    words' channel, as app/db/candidates.py does in one query."""
    by_words = await concept_candidates(
        connection, sought, document_id=document_id, version=None, variant="text", limit=POOL, pool=POOL
    )
    scores: dict[UUID, float] = {}
    for channel in ([each.concept_id for each in by_words], by_vector):
        for rank, concept in enumerate(channel, 1):
            scores[concept] = scores.get(concept, 0.0) + 1 / (RRF_K + rank)
    return sorted(scores, key=lambda concept: (-scores[concept], concept))[:FIRST]


async def nearest(connection: psycopg.AsyncConnection, vector: str) -> list[UUID]:
    """The first ``POOL`` confirmed concepts by the distance to ``vector``, then by the id."""
    cursor = await connection.execute(_NEAREST, (vector,), prepare=False)
    return [concept for _, concept in sorted((gap, concept) for concept, gap in await cursor.fetchall())]


async def _searched(
    connection: psycopg.AsyncConnection, sought: Sequence[Sought]
) -> tuple[list[list[UUID]], list[float]]:
    """What each text is nearest to, and how long it took, in ms."""
    lists, times = [], []
    for each in sought:
        vector = await _vector(connection, each)
        begun = perf_counter()
        lists.append(await nearest(connection, vector))
        times.append((perf_counter() - begun) * 1000)
    return lists, times


async def _vector(connection: psycopg.AsyncConnection, sought: Sought) -> str:
    cursor = await connection.execute(
        "SELECT vector::text FROM embedding WHERE subject_id = %s AND model = 'moz'", (sought.subject_id,)
    )
    (vector,) = await cursor.fetchone() or ("",)
    return str(vector)
