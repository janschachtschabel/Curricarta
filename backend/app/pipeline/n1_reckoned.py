"""What the requests of N1 are expected to charge, and the watch before the first of them (plan M3b E4), after
the extraction's (app/pipeline/reckoned.py, watch.py). Both jobs of the interpretation that ask the model hand
over the batches they are about to ask; each is put into words and counted as the job does it. Nothing is
asked and nothing written. The estimate before a run: app/pipeline/n1_estimate.py.

A job is let pass where the account has ``expected`` and ``room`` left (``Reckoned``), else it ends as
``run_over_budget`` before its first request. Its next start, with more budget or EXTRACT_BUDGET_WATCH off,
goes on with what is due then; so does an attempt after a crash, whose batches hold no more than that.

What the reckoning cannot know, all of it beside what it counts:
- An answer cut or out of form is asked in halves (app/pipeline/in_vain.py): in the worst case a batch then
  takes fewer than twice as many requests as it has items, 49 for 25 statements and 19 for ten texts, and one
  statement alone failing takes 11. Out of form, each of them is asked three times.
- interpret.link looks a batch's candidates up just before it asks. A question after the first may show,
  beside those counted here, concepts the answers before proposed (``more_with_full_lists``), or fewer
  texts, as a proposal settles the same label.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from typing import Final
from uuid import UUID

import psycopg
from pydantic_ai.models import Model

from app.db.decompositions import DueStatement
from app.db.documents import Document
from app.jobs.context import JobContext
from app.jobs.queue import Job
from app.llm.client import cost_weights
from app.llm.metering import Weights
from app.llm.settings import LLMSettings
from app.pipeline import n1_batches, n1_link_batches
from app.pipeline.n1_link_batches import LinkEntry, candidates_of
from app.pipeline.n1_lists import Choices
from app.pipeline.prompts import n1, n1_link
from app.pipeline.reckoned import Request, expected_charge, request_of, room_for, stage_agent
from app.pipeline.watch import hold_against
from app.usage.ledger import usage_of

# Assumptions, none of them measured yet: the pilot (plan M3b K2) puts measured values here
EXPECTED_DECOMPOSE_TOKENS_PER_STATEMENT: Final = 170  # 1.3 decompositions of some 130 tokens
EXPECTED_REASONING_TOKENS: Final = 800  # beside them, a request of the decomposition
EXPECTED_LINK_ANSWER_TOKENS: Final = 1_200  # a request of ten texts, its reasoning among them
EXPECTED_LINK_INPUT_TOKENS: Final = 6_900  # the same request, where it cannot be counted yet
EXPECTED_TEXTS_PER_STATEMENT: Final = 1.0  # to be linked, once decomposed: some objects are said twice
EXPECTED_CANDIDATE_TOKENS: Final = 13  # a candidate's line in the question
ASSUMPTIONS: Final[Mapping[str, float]] = {
    "decompose_answer_tokens_per_statement": EXPECTED_DECOMPOSE_TOKENS_PER_STATEMENT,
    "decompose_reasoning_tokens_per_request": EXPECTED_REASONING_TOKENS,
    "link_answer_tokens_per_request": EXPECTED_LINK_ANSWER_TOKENS,
    "link_input_tokens_per_request_projected": EXPECTED_LINK_INPUT_TOKENS,
    "link_texts_per_statement_projected": EXPECTED_TEXTS_PER_STATEMENT,
    "tokens_per_candidate_shown": EXPECTED_CANDIDATE_TOKENS,
}

_LOOKED_UP: Final = 10  # batches whose candidates are looked up in one query

# Lends a connection for one look: the pool's in a job, the one of the snapshot in the estimate
type Connect = Callable[[], AbstractAsyncContextManager[psycopg.AsyncConnection]]


@dataclass(frozen=True)
class Reckoned:
    """The requests of one job, each with the answer expected of it in tokens."""

    requests: Sequence[Request] = ()
    answers: Sequence[int] = ()
    at_once: int = 1  # how many are asked side by side
    more_with_full_lists: int = 0  # tokens of input more, showed each question after the first all it may

    def expected(self, weights: Weights) -> int:
        """What they are expected to charge. None shares a prefix the provider would read from its cache."""
        return sum(
            expected_charge([request], weights, uncached_first=1, answer_tokens=answer)
            for request, answer in zip(self.requests, self.answers, strict=True)
        )

    def room(self, weights: Weights) -> int:
        """What those asked side by side hold beyond that (app/pipeline/reckoned.py, ``room_for``)."""
        beyond = (
            room_for([request], weights, at_once=1, units=1, answer_tokens=answer)
            for request, answer in zip(self.requests, self.answers, strict=True)
        )
        return min(self.at_once, len(self.requests)) * max(beyond, default=0)


async def decompose_requests(
    batches: Sequence[Sequence[DueStatement]],
    choices: Choices,
    model: Model,
    ontology_dir: Path,
    *,
    purpose: str,
    at_once: int,
) -> Reckoned:
    """The requests interpret.run asks for these batches. Counted in threads, one a request, so that a cancel
    ends the count between two."""
    stage = stage_agent(model, ontology_dir, n1)

    def counted(batch: Sequence[DueStatement]) -> Request:
        return request_of(purpose, n1_batches.question_of(batch, choices)[1], stage)

    requests = [await asyncio.to_thread(counted, batch) for batch in batches]
    answers = [
        len(batch) * EXPECTED_DECOMPOSE_TOKENS_PER_STATEMENT + EXPECTED_REASONING_TOKENS for batch in batches
    ]
    return Reckoned(requests, answers, at_once)


async def link_requests(
    connect: Connect,
    batches: Sequence[Sequence[LinkEntry]],
    document_id: UUID,
    versions: Mapping[str, str],
    llm: LLMSettings,
    model: Model,
    ontology_dir: Path,
    *,
    purpose: str,
) -> Reckoned:
    """The requests interpret.link asks for these batches, with the candidates the search finds now; no
    connection is held while they are counted."""
    stage = stage_agent(model, ontology_dir, n1_link)
    requests: list[Request] = []
    more = 0
    for some in batched(batches, _LOOKED_UP, strict=False):
        async with connect() as connection:
            entries = [entry for batch in some for entry in batch]
            found = iter(await candidates_of(connection, entries, document_id, versions))
        for batch in some:
            offered = [next(found) for _ in batch]
            _, task = await asyncio.to_thread(n1_link_batches.question_of, batch, offered, llm)
            if requests:
                shown = sum(map(len, offered))
                more += (len(batch) * n1_link.MOST_CANDIDATES - shown) * EXPECTED_CANDIDATE_TOKENS
            requests.append(await asyncio.to_thread(request_of, purpose, task, stage))
    return Reckoned(requests, [EXPECTED_LINK_ANSWER_TOKENS] * len(requests), more_with_full_lists=more)


async def watch_requests(
    context: JobContext, job: Job, document: Document, reckon: Callable[[], Awaitable[Reckoned]]
) -> None:
    """Before a job's first request: PermanentError ``run_over_budget`` where the account has less left than
    the requests ``reckon`` counts need. Nothing is counted where the watch is off or the account has no
    limit."""
    if not context.settings.extract_budget_watch or context.llm is None:
        return
    async with context.pool.connection() as connection:
        if (await usage_of(connection, document.owner_id)).token_limit is None:
            return
    reckoned = await reckon()
    if not reckoned.requests:
        return
    weights = cost_weights(context.llm)
    said = f"{len(reckoned.requests)} requests of {reckoned.requests[0].purpose}"
    expected, room = reckoned.expected(weights), reckoned.room(weights)
    await hold_against(context, job, document, expected, room, reckoned=said)
