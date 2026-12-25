"""A batch of sources as the API answers it (plan M4v B4): its state, what it spent and may spend, what is
reckoned of it, and its sources a page at a time. Titles are told to the editors alone, who alone ask."""

from datetime import datetime
from typing import Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, Field

from app.api.document_access import reader
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.core.settings import Settings
from app.db.batch_budget import Proposed
from app.db.batch_reading import begun_before, items_shown
from app.db.batch_release import RELEASABLE, Figures, WaitsFor, figures_of
from app.domain.batches import BatchState, HeldCode, ItemState
from app.usage.ledger import usage_of


class SpendingOut(BaseModel):
    """What the batch may spend and spent, in tokens weighed by their price. The cap counts over the batch's
    whole life, what it spent before its release and before a retry among it. No request is sent that would
    not fit what is left, reserved at the most it is reckoned to cost; only what a provider bills beyond its
    reservation, for the requests under way then, can take the batch past its cap."""

    cap_tokens: int | None = Field(description="Of the last release, over the batch's whole life; null: none")
    spent_tokens: int = Field(description="By the batch so far, before its last release too")
    reserved_tokens: int = Field(description="Held for requests not yet answered; counts as spent meanwhile")
    left_tokens: int | None = Field(description="Cap less spent and reserved; null: nothing is released")


class EstimateOut(BaseModel):
    """What is still to be read is reckoned to cost beside what was spent: expected, and unfavourable."""

    expected_tokens: int
    unfavourable_tokens: int
    sources_without: int = Field(description="Open sources not reckoned yet: neither sum holds them")
    sources_read_since: int = Field(
        description="Sources whose conversion another batch or somebody by hand has read since: skipped"
        " later, nothing is paid for them, and no figure here nor the proposal holds them"
    )
    sources_begun_before: int = Field(description="Those noted as begun_before, on whatever page")


class ProposalOut(BaseModel):
    """The cap under which each source is read to its end in the unfavourable case. A release sends
    ``rest_tokens`` and ``price`` back: it holds while no more is left to spend, at the same price."""

    tokens: int = Field(description="The cap, what is spent already in it")
    rest_tokens: int = Field(description="What is still to be spent: the cap less what is spent")
    price: str = Field(description="Provider, model and weights the figures were reckoned for")


class WaitsForOut(BaseModel):
    """Why no cap is proposed."""

    code: WaitsFor
    rests_until: datetime | None = Field(description="host_rests: when the last such host may be asked")


class BatchOut(BaseModel):
    id: UUID
    title: str
    account_id: UUID = Field(description="Who started it, pays for it and owns its documents")
    mine: bool
    state: BatchState
    held_code: HeldCode | None
    created_at: datetime
    counts: dict[ItemState, int] = Field(description="Its sources by state, each state named")
    spending: SpendingOut


class BatchPage(BaseModel):
    batches: list[BatchOut]
    total: int
    limit: int
    offset: int


class BatchItemOut(BaseModel):
    position: int
    state: ItemState
    code: str | None = Field(description="Why it failed, was skipped or waits; or what its figures are less")
    wait_until: datetime | None
    source_id: UUID | None = Field(description="Null once the entry is deleted")
    source_title: str | None
    document_id: UUID | None = Field(
        description="Its document; of one skipped as read already (has_document) the one there is"
    )
    job_id: UUID | None = Field(description="Of its open step, for the account that pays and the admins")
    sector: str
    regions: list[str]
    expected_tokens: int | None
    unfavourable_tokens: int | None
    changed_at: datetime
    note: Literal["begun_before", "being_read"] | None = Field(
        description="begun_before: another document of the same conversion is read in part; this source gets"
        " one of its own, and what was read is paid for again. being_read: another is being read just now;"
        " this source waits for it, and is skipped once it is read to its end"
    )
    begun_document_id: UUID | None = Field(description="That document, where the caller may read it")


class BatchDetail(BatchOut):
    estimate: EstimateOut
    proposal: ProposalOut | None = Field(description="In a batch ready or held, once all is reckoned")
    waits_for: WaitsForOut | None = Field(description="Why there is none, in one that could be released")
    account_tokens_left: int | None = Field(description="Of the paying account's budget; null: no limit")
    items: list[BatchItemOut]
    total: int = Field(description="The sources in the state asked for, or all")
    limit: int
    offset: int


def batch_out(row: dict[str, object], who: Principal) -> BatchOut:
    return BatchOut.model_validate(_fields(row, who))


async def batch_detail(
    connection: psycopg.AsyncConnection,
    who: Principal,
    settings: Settings,
    row: dict[str, object],
    *,
    state: ItemState | None = None,
    limit: int = 50,
    offset: int = 0,
) -> BatchDetail:
    """The batch ``row`` (app/db/batch_reading.py) with its figures and a page of its sources."""
    batch_id, payer = UUID(str(row["id"])), UUID(str(row["account_id"]))
    figures = await figures_of(connection, batch_id, editors=EDITORS)
    asking = reader(who, settings)
    items, total = await items_shown(connection, asking, batch_id, state=state, limit=limit, offset=offset)
    offered = figures.state in RELEASABLE
    waiting = figures.waits_for if offered or figures.state == "preparing" else None
    proposed = figures.proposed if offered else None
    return BatchDetail.model_validate(
        {
            **_fields(row, who),
            "estimate": {
                "expected_tokens": figures.expected,
                "unfavourable_tokens": figures.unfavourable,
                "sources_without": figures.without,
                "sources_read_since": figures.read_since,
                "sources_begun_before": await begun_before(connection, asking, batch_id),
            },
            "proposal": proposed and proposal_of(proposed),
            "waits_for": waiting and {"code": waiting, "rests_until": rests_until(figures)},
            "account_tokens_left": (await usage_of(connection, payer)).tokens_left,
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


def proposal_of(proposed: Proposed) -> dict[str, object]:
    return {"tokens": proposed.tokens, "rest_tokens": proposed.rest, "price": proposed.price}


def rests_until(figures: Figures) -> datetime | None:
    return figures.rests_until if figures.waits_for == "host_rests" else None


def _fields(row: dict[str, object], who: Principal) -> dict[str, object]:
    cap, spent, reserved = (row[name] for name in ("cap_tokens", "spent", "reserved"))
    left = None
    if row["state"] in ("running", "held"):
        assert isinstance(cap, int) and isinstance(spent, int) and isinstance(reserved, int)  # noqa: S101 - CHECK
        left = max(0, cap - spent - reserved)
    keep = ("id", "title", "account_id", "state", "held_code", "created_at", "counts")
    return {
        **{name: row[name] for name in keep},
        "mine": row["account_id"] == who.account_id,
        "spending": {
            "cap_tokens": cap,
            "spent_tokens": spent,
            "reserved_tokens": reserved,
            "left_tokens": left,
        },
    }
