"""The release of a batch of sources: the consent of the account that pays to spend, up to a cap, at the
price and by the figures it was shown (plan M4v B4). And what it is shown (``figures_of``).

Whether the release holds is decided in the statement that writes it: the figures, the price, the state and
the account's role are read there, with the batch's row held before (app/db/batch_state.py held_batch), so
that nothing another transaction wrote meanwhile is passed over. The same statement says what stood in its
way. Figures and price come from the worker that reckoned them; nothing is reckoned here.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.batch_budget import (
    OPEN_SHARE,
    PROPOSED,
    READ_INTO,
    RESERVED_OF,
    ROOM,
    SPENT_OF,
    Proposed,
    rest_of,
)
from app.db.batch_by_model import count_anew
from app.domain.batches import BATCH_NEXT, ENDED, BatchState

# Why no cap is proposed: nothing is left to pay for; a host rests, until when is said; a source is fetched,
# converted or reckoned; one prepared has no figures, or not for the same settings as the others: the beat
# has them reckoned anew
WaitsFor = Literal["nothing_to_read", "host_rests", "figures_pending", "figures_missing"]
RELEASABLE: Final[tuple[BatchState, ...]] = tuple(
    state for state, following in BATCH_NEXT.items() if "running" in following
)
_NOT_ENDED = "i.state <> ALL(%(ended)s)"
# Neither at its end nor to be skipped: what the consent is asked for
_OPEN = f"{_NOT_ENDED} AND {READ_INTO} IS NULL"
_WITHOUT = """num_nulls(i.expected_tokens, i.unfavourable_tokens, i.room_tokens, i.whole_tokens, i.price,
    i.reckoned_for) > 0"""
# ``least_rest``: of the open source that takes the least, what the beat wants left before it begins it
# (app/db/batch_steps.py)
_FACTS = f"""
SELECT b.state, b.cap_tokens, {SPENT_OF}::bigint AS spent, {RESERVED_OF}::bigint AS reserved,
    p.tokens::bigint AS proposed, p.rest::bigint AS rest, p.price, r.*,
    (SELECT count(*) FROM batch_item i WHERE i.batch_id = b.id AND {_NOT_ENDED} AND {READ_INTO} IS NOT NULL)
        AS read_since,
    EXISTS (SELECT FROM account a JOIN role_grant g ON g.account_id = a.id
        WHERE a.id = b.account_id AND a.disabled_at IS NULL AND g.role = ANY(%(roles)s)) AS allowed
FROM batch b CROSS JOIN LATERAL (
    SELECT count(*) AS open, count(*) FILTER (WHERE {_WITHOUT}) AS without,
        count(*) FILTER (WHERE {_WITHOUT} AND i.state NOT IN ('prepared', 'extracting')) AS pending,
        coalesce(sum({rest_of("i.expected_tokens")}), 0)::bigint AS expected,
        coalesce(sum({rest_of("i.unfavourable_tokens")}), 0)::bigint AS unfavourable,
        min({rest_of("i.expected_tokens")} + {ROOM})::bigint AS least_rest,
        max(i.wait_until) FILTER (WHERE i.state = 'waiting' AND s.file_id IS NULL AND i.wait_until > now())
            AS rests_until
    FROM batch_item i LEFT JOIN source s ON s.id = i.source_id CROSS JOIN LATERAL ({OPEN_SHARE}) o
    WHERE i.batch_id = b.id AND {_OPEN}
) r LEFT JOIN LATERAL ({PROPOSED}) p ON true
WHERE b.id = %(batch)s
"""  # noqa: S608 - fixed parts
# The cap proposed always holds, though what a dead worker's job still reserves is not in it
_LEAST = "least(f.proposed, f.spent + f.reserved + f.least_rest)"
# What was consented to is what is still to be spent, and its price: the cap proposed counts what was spent as
# well, and rises by a booking before the unit it paid for counts as read
_RELEASE = f"""
WITH facts AS MATERIALIZED ({_FACTS}), written AS (
    UPDATE batch b SET state = 'running', held_code = NULL, cap_tokens = %(cap)s, released_for = f.price,
        released_by = b.account_id
    FROM facts f
    WHERE b.id = %(batch)s AND b.account_id = %(me)s AND f.allowed AND b.state = ANY(%(releasable)s)
        AND f.rest <= %(shown)s::bigint AND f.price = %(price)s AND %(cap)s >= {_LEAST}
    RETURNING b.id
)
SELECT f.*, EXISTS (SELECT FROM written) AS released FROM facts f
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Figures:
    """What a batch spent and is reckoned to spend yet, in tokens weighed by their price."""

    state: BatchState
    cap: int | None
    spent: int  # over its whole life, as the cap counts
    reserved: int  # for requests not yet answered
    expected: int  # of what is still to be read; of the sources with figures alone
    unfavourable: int
    without: int  # open sources without figures
    read_since: int  # sources somebody else read meanwhile: skipped by the beat, and in no other figure
    proposed: Proposed | None
    waits_for: WaitsFor | None  # why nothing is proposed
    rests_until: datetime | None  # when the last host at rest may be asked again
    least_cap: int | None  # under it the beat begins no source
    allowed: bool  # the account that pays is still an editor's


async def figures_of(
    connection: psycopg.AsyncConnection, batch_id: UUID, *, editors: Collection[str]
) -> Figures:
    """The figures of a batch there is."""
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(_FACTS, _values(batch_id, editors))
    found = await cursor.fetchone()
    assert found is not None  # noqa: S101 - its callers found the batch
    return _figures(found)


async def release_batch(
    connection: psycopg.AsyncConnection,
    batch_id: UUID,
    account_id: UUID,
    *,
    cap: int,
    shown_rest: int,
    price: str,
    editors: Collection[str],
) -> tuple[bool, Figures]:
    """Release the batch in the name of ``account_id``, which must be the one that pays, up to ``cap`` tokens
    over its whole life, where no more is left to spend than the ``shown_rest``, at the same ``price``.
    Whether it was, and the figures it was decided by. The caller's transaction holds the batch's row."""
    values = _values(batch_id, editors) | {
        "me": account_id,
        "cap": cap,
        "shown": shown_rest,
        "price": price,
        "releasable": list(RELEASABLE),
    }
    cursor = connection.cursor(row_factory=dict_row)
    await cursor.execute(_RELEASE, values)
    found = await cursor.fetchone()
    assert found is not None  # noqa: S101 - its callers hold the batch
    if found["released"]:
        await count_anew(connection, batch_id)
    return found["released"], _figures(found)


def _values(batch_id: UUID, editors: Collection[str]) -> dict[str, Any]:
    return {"batch": batch_id, "ended": list(ENDED), "roles": list(editors)}


def _figures(row: dict[str, Any]) -> Figures:
    proposed = None if row["proposed"] is None else Proposed(row["proposed"], row["rest"], row["price"])
    least = None
    if proposed is not None and row["least_rest"] is not None:
        least = min(proposed.tokens, row["spent"] + row["reserved"] + row["least_rest"])
    return Figures(
        state=row["state"],
        cap=row["cap_tokens"],
        spent=row["spent"],
        reserved=row["reserved"],
        expected=row["expected"],
        unfavourable=row["unfavourable"],
        without=row["without"],
        read_since=row["read_since"],
        proposed=proposed,
        waits_for=None if proposed else _waits_for(row),
        rests_until=row["rests_until"],
        least_cap=least,
        allowed=row["allowed"],
    )


def _waits_for(row: dict[str, Any]) -> WaitsFor:
    if not row["open"]:
        return "nothing_to_read"
    if row["rests_until"] is not None:
        return "host_rests"
    return "figures_pending" if row["pending"] else "figures_missing"
