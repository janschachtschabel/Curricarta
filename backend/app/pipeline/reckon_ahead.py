"""What reading a source will cost, reckoned from its conversion before there is a document (plan M4v B3):
the estimate a batch is released by. Nothing is asked, nothing written.

X1's requests are counted as the stage asks them (app/pipeline/x1_reckoned.py), of a document that is stored
nowhere: its questions read the sector and the regions alone. X4's units are guessed from the skeleton
(``guessed_units``), of which X2 cut half to all in the acceptance, so rather too many. The prefix is the
document as X4's requests send it, without what X1 and X3 add to it; ``figures`` reckons the rest by it.

What it does not know: how long the answers are (the measured mean is taken), whether the provider keeps the
prefix in its cache (it is taken to), how many answers are asked for again, and how a document that fits no
window whole is cut (``reads_in_windows``: each unit is reckoned at the largest prefix a window holds). The
cap of the batch holds whatever comes (app/db/batch_budget.py).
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
from app.llm.client import context_tokens, cost_weights
from app.llm.metering import Spent, Weights
from app.llm.settings import LLMSettings
from app.pipeline.ground import ground_of
from app.pipeline.prefix import prefix_budget, render_blocks
from app.pipeline.prompts import x1_outline, x1_profile, x4
from app.pipeline.reckoned import (
    EXPECTED_ANSWER_TOKENS,
    Request,
    expected_charge,
    request_of,
    stage_agent,
)
from app.pipeline.unit_question import statement_lists
from app.pipeline.x1_reckoned import Prompts, counting_model, guessed_units, x1_prompts, x1_reads

# The unfavourable case: answers twice as long, X1 and X3 half as much again
_LONGER_ANSWERS = 2
_MORE_BEFORE = 1.5


@dataclass(frozen=True)
class Ahead:
    units: int  # X4's, as the skeleton would be cut
    prefix_tokens: int  # as each of them reads it, counted plainly
    expected: int  # tokens weighed as the budget counts them
    unfavourable: int
    reads_in_windows: bool = False  # the document fits no request whole


def reckoned_for(llm: LLMSettings, release: int | None) -> str:
    """What a reckoning holds for: the model, its weights, the cap of an answer, the vocabularies' release."""
    weights = cost_weights(llm)
    parts = (llm.openai_model, weights.cached_input, weights.output, llm.llm_max_output_tokens, release)
    return "|".join(str(part) for part in parts)


async def reckon_ahead(
    pool: AsyncConnectionPool,
    ontology_dir: Path,
    llm: LLMSettings,
    conversion_id: UUID,
    sector: str,
    regions: Sequence[str],
) -> Ahead:
    """The reckoning of a document of this conversion in this sector and these regions, by their notations;
    DocumentError where none could be made. No connection is held over the counting."""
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
    prefix = min(counted.text_tokens, prefix_budget(context_tokens(llm), llm.llm_max_output_tokens))
    ahead = figures(
        counted.x1,
        units,
        prefix,
        counted.text_tokens,
        beside=counted.beside,
        cap=counted.cap,
        weights=cost_weights(llm),
    )
    return replace(ahead, reads_in_windows=prefix < counted.text_tokens)


def figures(
    x1: Sequence[Request],
    units: int,
    prefix_tokens: int,
    text_tokens: int,
    *,
    beside: int,
    cap: int,
    weights: Weights,
) -> Ahead:
    """What the stages are expected to charge, and in the unfavourable case, weighed by ``weights``: X1 as
    counted; X3 the prefix whole; X4 for each of ``units`` the prefix from the cache and the unit's share of
    ``text_tokens``, which stands for its task and the lexicon's lines over it. X3 and X4 send ``beside``
    tokens of instructions and schema with each request; an answer has EXPECTED_ANSWER_TOKENS, ``cap`` at the
    most."""
    share = math.ceil(text_tokens / units) if units else 0
    answer = min(EXPECTED_ANSWER_TOKENS, cap)
    longer = min(EXPECTED_ANSWER_TOKENS * _LONGER_ANSWERS, cap)

    def of_units(answer_tokens: int) -> int:
        spent = Spent(prefix_tokens + beside + share, prefix_tokens, answer_tokens)
        return units * weights.charged(spent)

    before = expected_charge(x1, weights, uncached_first=0)
    before += weights.charged(Spent(prefix_tokens + beside, 0, answer))
    return Ahead(
        units,
        prefix_tokens,
        expected=before + of_units(answer),
        unfavourable=math.ceil(before * _MORE_BEFORE) + of_units(longer),
    )


@dataclass(frozen=True)
class _Counted:
    x1: list[Request]
    text_tokens: int  # the document as X4's prefix writes it
    beside: int
    cap: int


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
    bare = request_of("x4.unit", "", units)
    return _Counted(
        [request_of(purpose, prompt, stages[purpose]) for purpose, prompt in prompts],
        count_tokens(render_blocks(blocks, printed) + lists),
        bare.input_tokens,
        bare.output_tokens,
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
