"""What a batch of sources may spend and spent (plan M4v B3): the cap its release named, in tokens weighed
as the account's budget counts them, less all that is booked and held under its jobs.

``left_of_cap`` is read by the reservation (app/usage/ledger.py), in its transaction and once it holds the
quota row of the account: every job of a batch is paid by the account that started it, so requests side by
side, whichever worker sends them, are counted one after the other. A job another account pays may spend
nothing of the batch: that lock would not hold it apart.
"""

from dataclasses import dataclass
from uuid import UUID

import psycopg

from app.db.runs import stage_iri
from app.llm.metering import PriceChanged
from app.pipeline.extraction import BATCH_KIND

# What the jobs of batch ``b`` spent, over its whole life, and what they hold for requests not yet answered
SPENT_OF = """(SELECT coalesce(sum(u.charged_tokens), 0) FROM batch_job o JOIN llm_usage u
    ON u.job_id = o.job_id WHERE o.batch_id = b.id)"""
RESERVED_OF = """(SELECT coalesce(sum(r.charged_tokens), 0) FROM batch_job o JOIN usage_reservation r
    ON r.job_id = o.job_id WHERE o.batch_id = b.id)"""
# Of batch ``b``: its cap - none without a release - less both
_LEFT_OF = f"""
SELECT CASE WHEN b.state IN ('running', 'held') THEN coalesce(b.cap_tokens, 0) ELSE 0 END
    - {SPENT_OF} - {RESERVED_OF}
"""
_LEFT = f"""{_LEFT_OF}, b.account_id = %(account)s,
    b.state IN ('running', 'held') AND (b.released_for = %(price)s::text) IS NOT TRUE
FROM batch_job j JOIN batch b ON b.id = j.batch_id WHERE j.job_id = %(job)s
"""
_LEFT_NOW = f"{_LEFT_OF} FROM batch b WHERE b.id = %s"
# The document, NULL where there is none, that takes the place of the one item ``i`` was to have: made of its
# conversion, no import, and read to its end by another batch or by hand. The beat skips the item for it
# (app/domain/batches.py HAS_DOCUMENT), so nothing is reckoned or proposed for it, nor held of the cap: this
# is the one condition for all of them. Who starts a batch is an editor, who reads every document
READ_INTO = f"""(SELECT d.id FROM conversion c JOIN document d ON d.conversion_id = c.id
    WHERE i.state IN ('converting', 'prepared') AND i.document_id IS NULL
        AND c.id = i.conversion_id AND c.status = 'done' AND d.mem_iri IS NULL
        AND EXISTS (SELECT FROM extraction_run r
            WHERE r.document_id = d.id AND r.stage_iri = '{stage_iri("X5")}' AND r.outcome = 'done')
    ORDER BY d.id DESC LIMIT 1)"""  # noqa: S608 - fixed parts
# Of an item ``i``, how much of its document X4 has still to read: the share of X2's units not done, all of it
# where X2 is not done. OFFSET 0 keeps it a step of its own: pulled up into the query around it, it would be
# counted once for each place that names it
OPEN_SHARE = f"""SELECT coalesce((
    SELECT count(*) FILTER (WHERE NOT EXISTS (
            SELECT FROM extraction_unit d
            WHERE d.document_id = i.document_id AND d.unit_key = p.unit ->> 'key'
        ))::numeric / nullif(count(*), 0)
    FROM (
        SELECT result FROM extraction_run
        WHERE document_id = i.document_id AND stage_iri = '{stage_iri("X2")}' AND outcome = 'done'
        ORDER BY finished_at DESC LIMIT 1
    ) x CROSS JOIN LATERAL jsonb_array_elements(x.result -> 'packages') p (unit)
    WHERE p.unit ->> 'job' = 'statements'
), 1) AS open OFFSET 0"""  # noqa: S608 - fixed parts


def rest_of(figure: str) -> str:
    """SQL: what of ``figure`` - a sum reckoned for the whole of item ``i`` - its open units, ``o.open``
    (OPEN_SHARE), still cost, whatever it spent so far: their share of it, and what a job begun anew reads
    whole before the provider's cache holds the document; never more than the whole, nothing where no unit
    is open."""
    return f"CASE WHEN o.open = 0 THEN 0 ELSE least({figure}, ceil({figure} * o.open) + i.whole_tokens) END"


# SQL: what the requests of item ``i`` asked at once hold beside: nothing where none is asked any more, its
# units all read and only the check left
ROOM = "CASE WHEN o.open = 0 THEN 0 ELSE i.room_tokens END"
_REST = f"""(sum({rest_of("i.unfavourable_tokens")}) FILTER (WHERE e.open)
        + max({ROOM}) FILTER (WHERE e.open))"""
# ``rest``: what the open units of each source cost at the unfavourable figure, and beside them the most room
# one of them holds; ``tokens``: that and what each spent. No row where nothing is left to pay for, or a
# figure is missing or was reckoned for something else than another
PROPOSED = f"""
SELECT sum(s.spent) + {_REST} AS tokens, {_REST} AS rest, min(i.price) FILTER (WHERE e.open) AS price
FROM batch_item i CROSS JOIN LATERAL (
    SELECT coalesce(sum(u.charged_tokens), 0) AS spent
    FROM batch_job o JOIN llm_usage u ON u.job_id = o.job_id
    WHERE o.batch_id = i.batch_id AND o.position = i.position
) s CROSS JOIN LATERAL ({OPEN_SHARE}) o CROSS JOIN LATERAL (
    SELECT i.state NOT IN ('done', 'failed', 'skipped') AND {READ_INTO} IS NULL AS open OFFSET 0
) e
WHERE i.batch_id = %(batch)s
HAVING count(DISTINCT i.reckoned_for) FILTER (WHERE e.open) = 1
    AND bool_and(NOT e.open OR num_nulls(i.unfavourable_tokens, i.room_tokens, i.whole_tokens, i.price,
        i.reckoned_for) = 0)
"""  # noqa: S608 - fixed parts
_IS_BATCH_S = "SELECT kind = %s FROM job WHERE id = %s"


@dataclass(frozen=True)
class Proposed:
    """What a release writes at the batch: ``cap_tokens``, and ``released_for``."""

    tokens: int
    rest: int  # of them, what is still to be spent
    price: str


async def left_of_cap(
    connection: psycopg.AsyncConnection, job_id: UUID, account_id: UUID, price: str | None
) -> int | None:
    """What the batch the job works for may still spend, never below nothing; None where it is of no batch.
    PriceChanged where it was released for another ``price`` (app/llm/client.py price_of) than the asking
    worker's, so that a job handed back is not read on by a model nobody released.
    Nothing without a release - no cap, or a batch cancelled or prepared anew -, and nothing for a batch's
    own kind of job no batch knows: its row went with the batch."""
    cursor = await connection.execute(_LEFT, {"job": job_id, "account": account_id, "price": price})
    found = await cursor.fetchone()
    if found is not None:
        left, own, changed = found
        if changed:
            raise PriceChanged("the batch was released for another price")
        return max(0, int(left)) if own else 0
    cursor = await connection.execute(_IS_BATCH_S, (BATCH_KIND, job_id))
    kind = await cursor.fetchone()
    return 0 if kind is not None and kind[0] else None


async def left_of_batch(connection: psycopg.AsyncConnection, batch_id: UUID) -> int:
    """What the batch may still spend; what the foresight of its beat reckons by (app/db/batch_steps.py)."""
    cursor = await connection.execute(_LEFT_NOW, (batch_id,))
    found = await cursor.fetchone()
    return 0 if found is None else max(0, int(found[0]))


async def proposed_cap(connection: psycopg.AsyncConnection, batch_id: UUID) -> Proposed | None:
    """The cap under which each source of the batch is read to its end though it costs what was reckoned as
    unfavourable, with what the batch spent so far - a cap counts over its whole life -, and the price it is
    reckoned at, as the worker wrote it: a release takes both from here and reckons neither. None while a
    source not at its end is without its figures or they were not all reckoned for the same, and where no
    source is left to read."""
    cursor = await connection.execute(PROPOSED, {"batch": batch_id})
    found = await cursor.fetchone()
    return None if found is None else Proposed(int(found[0]), int(found[1]), found[2])
