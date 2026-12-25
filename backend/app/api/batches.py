"""Batches of sources (plan M4v B4): an editor makes one, sees what reading it would cost, releases it with a
cap, takes its failed sources up again, and stops it. What happens in between is the workers' beat
(app/batches/beat.py): these routes start no job.

For editors alone (403 ``not_editor``); a batch is its starter's and the admins' to see and to stop, to any
other editor none (404 ``no_batch``). The starter's account pays and owns the documents, so the starter alone
releases a batch, and retries it, which leads to a release (403 ``not_payer``). A release is the consent to
spend: it names the cap and sends back the proposal it was shown, and holds only while that is still what is
proposed (app/db/batch_release.py). Each act holds the batch's row first, as the beat does: of two at once one
goes before, and the other is told by its code what the batch has come to. Audited with ids and counts.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.batch_answers import BatchDetail, BatchPage, batch_detail, batch_out
from app.api.batch_bodies import BatchIn, ReleaseIn
from app.api.batch_refusals import (
    no_batch,
    not_editor,
    not_made,
    not_ready,
    not_released,
    too_many_batches,
)
from app.api.deps import require_account
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.source_content import EDITORS
from app.api.source_register import MAX_OFFSET
from app.core.auth import Principal
from app.core.logging import current_request_id
from app.db.accounts import principal_of, record_audit
from app.db.batch_making import MOST_OPEN, BatchRefused, make_batch, take_place
from app.db.batch_reading import batch_of, batches_of, hold_batch_of, to_retry
from app.db.batch_release import release_batch
from app.db.batch_state import Batch, cancel_batch, retry_batch
from app.domain.batches import BATCH_ENDED, BATCH_NEXT, ItemState

NOT_EDITOR = "not_editor: batches are the editors' alone"
NO_BATCH: dict[int | str, dict[str, Any]] = {
    403: {"model": ErrorBody, "description": NOT_EDITOR},
    404: {"model": ErrorBody, "description": "no_batch: none of the caller's, nor of anybody's to an admin"},
}
PAYER: dict[int | str, dict[str, Any]] = NO_BATCH | {
    403: {
        "model": ErrorBody,
        "description": f"{NOT_EDITOR}; not_payer: who started the batch pays, and alone does this",
    }
}

router = APIRouter(prefix="/api/v1", tags=["batches"], responses=AUTH_RESPONSES)


async def _editor(who: Annotated[Principal, Depends(require_account)]) -> Principal:
    if not who.roles & EDITORS:
        raise not_editor()
    return who


Editor = Annotated[Principal, Depends(_editor)]


@router.post(
    "/batches",
    summary="Make a batch of sources, prepared until its release (editors)",
    status_code=201,
    responses={
        200: {
            "model": BatchDetail,
            "description": "The batch this request_key made before, as it is now: the request is a repeat",
        },
        403: {"model": ErrorBody, "description": NOT_EDITOR},
        409: {
            "model": ErrorBody,
            "description": f"too_many_batches: the account has {MOST_OPEN} neither done nor cancelled;"
            " key_taken: the account made a batch of other contents by this request_key",
        },
        422: {
            "model": ErrorBody,
            "description": "sector_missing: entries without a sector, and the body names none;"
            " no_way_to_fetch: entries without a file that no batch can fetch, an account's own or one"
            " without an address; unknown_source: no such entries (each with details.source_ids);"
            " unknown_sector, unknown_region: of the body",
        },
    },
)
async def make(body: BatchIn, request: Request, response: Response, who: Editor) -> BatchDetail:
    """A browser may repeat the request by itself where the answer was lost: by its key it makes one batch."""
    async with request.app.state.pool.connection() as connection, connection.transaction():
        try:
            batch_id, made = await make_batch(
                connection,
                _account(who),
                body.title,
                body.source_ids,
                request_key=body.request_key,
                sector=body.sector,
                regions=body.regions,
            )
        except BatchRefused as refused:
            raise not_made(refused) from None
        if made:
            await _audit(connection, who, "batch.create", batch_id, {"sources": len(set(body.source_ids))})
        else:
            response.status_code = 200
        return await _answer(connection, request, who, batch_id)


@router.get(
    "/batches",
    summary="The caller's batches, an admin's all, newest first",
    responses={403: {"model": ErrorBody, "description": NOT_EDITOR}},
)
async def list_batches(
    request: Request,
    who: Editor,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> BatchPage:
    async with request.app.state.pool.connection() as connection:
        rows, total = await batches_of(
            connection, _account(who), every=_every(who), limit=limit, offset=offset
        )
    return BatchPage(batches=[batch_out(row, who) for row in rows], total=total, limit=limit, offset=offset)


@router.get(
    "/batches/{batch_id}",
    summary="A batch: its counts, what it may cost and spent, and a page of its sources",
    responses=NO_BATCH,
)
async def read_batch(
    batch_id: UUID,
    request: Request,
    who: Editor,
    state: Annotated[ItemState | None, Query(description="Its sources in this state only")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> BatchDetail:
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        return await _answer(connection, request, who, batch_id, state=state, limit=limit, offset=offset)


@router.post(
    "/batches/{batch_id}/release",
    summary="Consent to what reading the batch costs, up to a cap (the account that pays)",
    responses=PAYER
    | {
        409: {
            "model": ErrorBody,
            "description": "not_ready: neither ready nor held (details.state); figures_changed: more is left"
            " to spend than was shown, or at another price (details: the proposal now);"
            " nothing_to_read: no source is left to pay for; the batch ends by itself;"
            " host_rests: the host of a source rests (details.rests_until); figures_pending: sources"
            " are still fetched, converted or reckoned; figures_missing: a source has no figures, or older"
            " ones than the others",
        },
        422: {
            "model": ErrorBody,
            "description": "cap_too_low: beyond what was spent it does not hold the smallest source"
            " (details.least_tokens)",
        },
    },
)
async def release(batch_id: UUID, body: ReleaseIn, request: Request, who: Editor) -> BatchDetail:
    async with _held(request, who, batch_id) as (connection, batch):
        _pays(batch, who)
        released, figures = await release_batch(
            connection,
            batch_id,
            _account(who),
            cap=body.cap_tokens,
            shown_rest=body.shown_rest_tokens,
            price=body.price,
            editors=EDITORS,
        )
        proposed = figures.proposed
        if not released or proposed is None:
            raise not_released(figures, body.shown_rest_tokens, body.price)
        details = {
            "cap_tokens": body.cap_tokens,
            "shown_rest_tokens": body.shown_rest_tokens,
            "rest_tokens": proposed.rest,
            "proposed_tokens": proposed.tokens,
            "expected_tokens": figures.expected,
            "unfavourable_tokens": figures.unfavourable,
            "price": proposed.price,
        }
        await _audit(connection, who, "batch.release", batch_id, details)
        return await _answer(connection, request, who, batch_id)


@router.post(
    "/batches/{batch_id}/retry",
    summary="Take the batch's failed sources up again, for a new release (the account that pays)",
    responses=PAYER
    | {
        409: {
            "model": ErrorBody,
            "description": "not_ready: neither ready, held nor done (details.state); still_reading: a"
            " source is being read; nothing_to_retry: no source failed that could go on;"
            f" too_many_batches: the batch is done, and the account has {MOST_OPEN} open ones",
        }
    },
)
async def retry(batch_id: UUID, request: Request, who: Editor) -> BatchDetail:
    """Each goes on from the last step it finished. The release ends: nothing is read before another."""
    async with _held(request, who, batch_id) as (connection, batch):
        _pays(batch, who)
        now = await principal_of(connection, _account(who))
        if now is None or not now.roles & EDITORS:
            raise not_editor()
        being_read, failed = await to_retry(connection, batch_id)
        if "preparing" not in BATCH_NEXT[batch.state]:
            raise not_ready(batch.state)
        if being_read:
            raise Refusal(409, "still_reading", "A source of the batch is being read.")
        # a retry that takes nothing up would still take the release away
        if not failed:
            raise Refusal(409, "nothing_to_retry", "No source of the batch failed that could go on.")
        if batch.state in BATCH_ENDED and not await take_place(connection, _account(who)):
            raise too_many_batches()
        await retry_batch(connection, batch_id)
        await _audit(connection, who, "batch.retry", batch_id, {"sources": failed})
        return await _answer(connection, request, who, batch_id)


@router.post(
    "/batches/{batch_id}/cancel",
    summary="Stop the batch for good (its starter, an admin); said again, it stays so",
    responses=NO_BATCH
    | {409: {"model": ErrorBody, "description": "batch_done: every source is at its end already"}},
)
async def cancel(batch_id: UUID, request: Request, who: Editor) -> BatchDetail:
    """Nothing more is begun and its jobs are asked to stop; files, conversions and documents stay. Requests
    to the model under way are answered and paid for."""
    async with _held(request, who, batch_id) as (connection, batch):
        if not await cancel_batch(connection, batch_id):
            raise Refusal(409, "batch_done", "The batch is done.")
        if batch.state != "cancelled":
            await _audit(connection, who, "batch.cancel", batch_id, {})
        return await _answer(connection, request, who, batch_id)


@asynccontextmanager
async def _held(
    request: Request, who: Principal, batch_id: UUID
) -> AsyncIterator[tuple[psycopg.AsyncConnection, Batch]]:
    """A transaction that holds the batch, where the caller may see it."""
    async with request.app.state.pool.connection() as connection, connection.transaction():
        batch = await hold_batch_of(connection, batch_id, _account(who), every=_every(who))
        if batch is None:
            raise no_batch()
        yield connection, batch


async def _answer(
    connection: psycopg.AsyncConnection, request: Request, who: Principal, batch_id: UUID, **page: Any
) -> BatchDetail:
    row = await batch_of(connection, batch_id, _account(who), every=_every(who))
    if row is None:
        raise no_batch()
    return await batch_detail(connection, who, request.app.state.settings, row, **page)


def _account(who: Principal) -> UUID:
    assert who.account_id is not None  # noqa: S101 - require_account refuses visitors
    return who.account_id


def _every(who: Principal) -> bool:
    return "admin" in who.roles


def _pays(batch: Batch, who: Principal) -> None:
    if batch.account_id != who.account_id:
        raise Refusal(
            403, "not_payer", "The account that started the batch pays for it, and alone does this."
        )


async def _audit(
    connection: psycopg.AsyncConnection, who: Principal, action: str, batch_id: UUID, details: dict[str, Any]
) -> None:
    await record_audit(
        connection, who.account_id, who.name, action, f"batch:{batch_id}", details, current_request_id()
    )
