"""What reading a source will cost, reckoned from its conversion before there is a document (plan M4v B3):
the estimate a batch is released by. Nothing is asked, nothing written.

X1's requests are counted as the stage asks them (app/pipeline/x1_reckoned.py), of a document that is stored
nowhere: its questions read the sector and the regions alone. X4's units are guessed from the skeleton
(``guessed_units``), of which X2 cut half to all in the acceptance, so rather too many. The prefix is the
document as X4's requests send it, without what X1 and X3 add to it, before the cache breakpoint where the
model takes one (app/llm/calls.py cached_up_to). Of these ``figures`` makes the requests of X3 and X4, and
charges them as the watch after X2 does (app/pipeline/reckoned.py): the first asked at once read the prefix
whole. ``room`` is what the requests asked at once hold beyond their charge, which the watch asks for beside:
a batch released with its unfavourable sum and that room is not stopped by it.

What it does not know: how long the answers are (the measured mean is taken), whether the provider keeps the
prefix in its cache (it is taken to, where a breakpoint is sent), how many answers are asked for again, and
how a document that fits no window whole is cut (``reads_in_windows``: each unit is reckoned at the largest
prefix a window holds, and so many windows as would hold each section and its two neighbours). The cap of the
batch holds whatever comes (app/db/batch_budget.py).
"""

import asyncio
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg_pool import AsyncConnectionPool
from pydantic_ai.models import Model

from app.conversion.base import Block
from app.core.ids import new_id
from app.db.conversions import all_blocks, printed_pages
from app.db.documents import Document, DocumentError, unknown_regions
from app.db.sources import sector_by_notation
from app.llm.budget import count_tokens
from app.llm.calls import cached_up_to
from app.llm.client import context_tokens, cost_weights, price_of
from app.llm.metering import MARGIN, Weights
from app.llm.settings import LLMSettings
from app.pipeline.ground import ground_of
from app.pipeline.prefix import prefix_budget, render_blocks
from app.pipeline.prompts import x1_outline, x1_profile, x4
from app.pipeline.reckoned import (
    EXPECTED_ANSWER_TOKENS,
    Request,
    expected_charge,
    request_of,
    room_for,
    stage_agent,
)
from app.pipeline.unit_question import statement_lists
from app.pipeline.x1_reckoned import Prompts, counting_model, guessed_units, x1_prompts, x1_reads

# The unfavourable case: answers twice as long, X1 and X3 half as much again
_LONGER_ANSWERS = 2
_MORE_BEFORE = 1.5
# A window holds a section with the one before and the one after (app/pipeline/prefix.py)
_WINDOWS_OVER_A_SECTION = 3
# What a unit's request holds besides the document and its instructions, not known yet: X1's profile, in the
# prefix, and the words of the task; some 70 to 240 tokens as tried
_PROFILE_TOKENS = 200
_TASK_TOKENS = 200
# Raised with whatever changes the figures and no setting tells: prompts, schemas, this module's formula. The
# sources reckoned before are then reckoned anew
RECKONING = 1


@dataclass(frozen=True)
class Ahead:
    units: int  # X4's, as the skeleton would be cut
    prefix_tokens: int  # as each of them reads it, counted plainly
    expected: int  # tokens weighed as the budget counts them
    unfavourable: int
    room: int  # what the requests asked at once hold beyond that, for their time
    whole: int  # of either sum: what X4 begun anew reads of its prefix before the cache holds it
    reads_in_windows: bool = False  # the document fits no request whole


def reckoned_for(llm: LLMSettings, at_once: int, release: int | None) -> str:
    """What a reckoning holds for: the price, the cap of an answer, the model's window, the units asked
    ``at_once`` (EXTRACT_CONCURRENCY), the way it is reckoned, and the vocabularies' release. The worker
    writes it beside the figures, and its beat compares it; whoever else asks reads it there."""
    parts = (
        llm.llm_max_output_tokens,
        context_tokens(llm),
        at_once,
        EXPECTED_ANSWER_TOKENS,
        RECKONING,
        release,
    )
    return "|".join((price_of(llm), *(str(part) for part in parts)))


async def reckon_ahead(
    pool: AsyncConnectionPool,
    ontology_dir: Path,
    llm: LLMSettings,
    conversion_id: UUID,
    sector: str,
    regions: Sequence[str],
    *,
    at_once: int,
) -> Ahead:
    """The reckoning of a document of this conversion in this sector and these regions, by their notations,
    its units asked ``at_once``: EXTRACT_CONCURRENCY, though a small pool of the worker leaves fewer
    (app/pipeline/side_by_side.py), which cost no more. DocumentError where none could be made. No connection
    is held over the counting."""
    async with pool.connection() as connection:
        document = await _unsaved(connection, conversion_id, sector, regions)
        blocks = await all_blocks(connection, conversion_id)
        printed = await printed_pages(connection, conversion_id)
        ground = await ground_of(connection, document)
        lists = await statement_lists(connection, ground.sector)
    reads = await asyncio.to_thread(x1_reads, blocks, ground, None)
    async with pool.connection() as connection:
        prompts = await x1_prompts(connection, document, blocks, printed, reads)
        units = await guessed_units(connection, blocks, reads.skeleton)
    async with counting_model(llm) as model:
        counted = await asyncio.to_thread(
            _counted, model, ontology_dir, prompts, blocks, printed, x4.prefix_lists("", lists.text)
        )
    return figures(
        counted.x1,
        units,
        counted.reading,
        counted.text_tokens,
        beside=counted.beside,
        budget=prefix_budget(context_tokens(llm), llm.llm_max_output_tokens),
        weights=cost_weights(llm),
        at_once=at_once,
    )


def figures(
    x1: Sequence[Request],
    units: int,
    reading: Request,
    text_tokens: int,
    *,
    beside: int,
    budget: int,
    weights: Weights,
    at_once: int,
) -> Ahead:
    """What the stages are expected to charge, in the unfavourable case too, and the room they need beside,
    weighed by ``weights``: X1 as counted; X3 and each of ``units`` as ``reading`` - a request of the prefix,
    whose text counts ``text_tokens``, with ``beside`` tokens of instructions and schema -, a unit with its
    share of the text, which stands for its task and the lexicon's lines over it. A prefix holds ``budget``
    tokens at the most: a longer text is read in windows."""
    windows = 1
    prefix_tokens = min(text_tokens, budget)
    if prefix_tokens < text_tokens:
        windows = min(max(units, 1), math.ceil(_WINDOWS_OVER_A_SECTION * text_tokens / prefix_tokens))
        in_window = math.ceil((reading.input_tokens - beside) * prefix_tokens / text_tokens)
        shared = min(reading.shared_tokens, prefix_tokens)
        reading = replace(reading, input_tokens=in_window + beside, shared_tokens=shared)
    share = math.ceil(text_tokens / units * MARGIN) if units else 0
    frame = replace(reading, purpose="x3.frame")
    asked = [
        replace(reading, input_tokens=reading.input_tokens + share, window=str(unit * windows // units))
        for unit in range(units)
    ]

    def charge(
        requests: Sequence[Request], answer_tokens: int = EXPECTED_ANSWER_TOKENS, first: int = at_once
    ) -> int:
        return expected_charge(requests, weights, uncached_first=first, answer_tokens=answer_tokens)

    before = charge([*x1, frame])
    room = max(
        room_for([*x1, frame], weights, at_once=1, units=1),  # one after the other
        room_for(asked, weights, at_once=at_once, units=units),
    )
    return Ahead(
        units,
        prefix_tokens,
        expected=before + charge(asked),
        unfavourable=math.ceil(before * _MORE_BEFORE)
        + charge(asked, EXPECTED_ANSWER_TOKENS * _LONGER_ANSWERS),
        room=room,
        whole=charge(asked) - charge(asked, first=0),
        reads_in_windows=prefix_tokens < text_tokens,
    )


@dataclass(frozen=True)
class _Counted:
    x1: list[Request]
    text_tokens: int  # the document as X4's prefix writes it, counted plainly
    reading: Request  # a request of X4 with that prefix, and no text of a unit
    beside: int  # its instructions and schema


def _counted(
    model: Model,
    ontology_dir: Path,
    prompts: Prompts,
    blocks: Sequence[Block],
    printed: Sequence[str | None],
    lists: str,
) -> _Counted:
    """CPU work: the tokenizer over the whole document."""
    stages = {
        "x1.profile": stage_agent(model, ontology_dir, x1_profile),
        "x1.outline": stage_agent(model, ontology_dir, x1_outline),
    }
    units = stage_agent(model, ontology_dir, x4)
    text = render_blocks(blocks, printed) + lists
    read = request_of("x4.unit", cached_up_to(text, "", model), units)
    beside = math.ceil((_PROFILE_TOKENS + _TASK_TOKENS) * MARGIN)
    shared = read.shared_tokens + _PROFILE_TOKENS if read.shared_tokens else 0
    return _Counted(
        [request_of(purpose, prompt, stages[purpose]) for purpose, prompt in prompts],
        count_tokens(text),
        replace(read, input_tokens=read.input_tokens + beside, shared_tokens=shared),
        request_of("x4.unit", "", units).input_tokens,
    )


async def _unsaved(
    connection: psycopg.AsyncConnection, conversion_id: UUID, sector: str, regions: Sequence[str]
) -> Document:
    sector_iri = await sector_by_notation(connection, sector)
    if sector_iri is None:
        raise DocumentError(f"no sector {sector!r}", "unknown_sector")
    if await unknown_regions(connection, regions):
        raise DocumentError("a region unknown", "unknown_region")
    nowhere, now = new_id(), datetime.now(UTC)
    return Document(
        id=nowhere,
        source_id=nowhere,
        conversion_id=conversion_id,
        owner_id=nowhere,
        work_id=None,
        draft_iri="",
        iri=None,
        revision=1,
        frozen_at=None,
        title=None,
        document_type_iri=None,
        sector_iri=sector_iri,
        regions=tuple(regions),
        rights_status="unklar",
        created_at=now,
        updated_at=now,
        copy_of=None,
        issuer=None,
        edition=None,
    )
