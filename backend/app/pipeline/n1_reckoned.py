"""What the requests of N1 are expected to charge, and the watch before the first of them (plan M3b E4), after
the extraction's (app/pipeline/reckoned.py, watch.py). Both jobs of the interpretation that ask the model hand
over the batches they are about to ask; each is put into words and counted as the job does it. Nothing is
asked and nothing written. The estimate before a run: app/pipeline/n1_estimate.py.

A job is let pass where the account has ``expected`` and ``room`` left (``Reckoned``), else it ends as
``run_over_budget`` before its first request. Its next start, with more budget or EXTRACT_BUDGET_WATCH off,
goes on with what is due then; so does an attempt after a crash, whose batches hold no more than that.

What the reckoning cannot know, all of it beside what it counts:
- An answer cut or out of form is asked in halves (app/pipeline/in_vain.py): in the worst case a batch then
  takes fewer than twice as many requests as it has items, 49 for 25 statements and 19 for ten texts. Out of
  form, each of them is asked three times. What one item alone adds that is always cut: ``one_always_cut``.
- interpret.link looks a batch's candidates up just before it asks. A question after the first may show,
  beside those counted here, concepts the answers before proposed (``more_with_full_lists``; the watch does
  not ask for that room, the estimate's ``left_needed`` does), or fewer
  texts, as a proposal settles the same label.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, replace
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
from app.pipeline.in_vain import Failure, InVain, ask_in_halves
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
EXPECTED_TEXT_TOKENS: Final = 40  # a text's own lines in the question
# A candidate's line there with its broader concept, as the meter reckons it; without one it takes half
EXPECTED_CANDIDATE_TOKENS: Final = 22
ASSUMPTIONS: Final[Mapping[str, float]] = {
    "decompose_answer_tokens_per_statement": EXPECTED_DECOMPOSE_TOKENS_PER_STATEMENT,
    "decompose_reasoning_tokens_per_request": EXPECTED_REASONING_TOKENS,
    "link_answer_tokens_per_request": EXPECTED_LINK_ANSWER_TOKENS,
    "link_input_tokens_per_request_projected": EXPECTED_LINK_INPUT_TOKENS,
    "link_texts_per_statement_projected": EXPECTED_TEXTS_PER_STATEMENT,
    "tokens_per_candidate_shown": EXPECTED_CANDIDATE_TOKENS,
    "tokens_per_text_projected": EXPECTED_TEXT_TOKENS,
}

_LOOKED_UP: Final = 10  # batches whose candidates are looked up in one query

# Lends a connection for one look: the pool's in a job, the one of the snapshot in the estimate
type Connect = Callable[[], AbstractAsyncContextManager[psycopg.AsyncConnection]]


@dataclass(frozen=True)
class Reckoned:
    """The requests of one job, each with the answer expected of it in tokens."""

    requests: Sequence[Request] = ()
    items: Sequence[int] = ()  # how many statements or texts each asks about
    answer: Callable[[int], int] = lambda items: 0  # to a request about so many
    at_once: int = 1  # how many are asked side by side
    full_lists: Sequence[int] = ()  # of each, tokens of input more where every text shows 40 candidates

    @property
    def answers(self) -> list[int]:
        return [self.answer(count) for count in self.items]

    @property
    def more_with_full_lists(self) -> int:
        return sum(self.full_lists)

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

    async def one_always_cut(self, weights: Weights) -> tuple[int, int]:
        """What one statement or text adds whose answer is cut at the cap however little is asked beside it:
        the requests more, by the halving itself, and what they are charged more. Of the batch where that is
        the most, the item where it takes the most requests, each part's input taken as the whole batch's."""
        lists = self.full_lists or [0] * len(self.requests)
        most = (0, 0)
        halved: dict[int, tuple[int, list[int]]] = {}
        for request, count, more in zip(self.requests, self.items, lists, strict=True):
            if count not in halved:
                halved[count] = await _halved(count)
            cut, answered = halved[count]
            full = replace(request, input_tokens=request.input_tokens + more)
            charged = cut * weights.held(full.input_tokens, full.output_tokens) + sum(
                expected_charge([full], weights, uncached_first=1, answer_tokens=self.answer(part))
                for part in answered
            )
            alone = expected_charge([full], weights, uncached_first=1, answer_tokens=self.answer(count))
            most = max(most, (charged - alone, cut + len(answered) - 1))
        return most[1], most[0]


async def _halved(count: int) -> tuple[int, list[int]]:
    """How many requests are cut of a batch whose last item always is - it lies in the larger half each
    time -, and how many items each of the others asks about."""
    cut, answered = 0, []

    async def ask(part: Sequence[int]) -> Failure | None:
        nonlocal cut
        if count - 1 in part:
            cut += 1
            return "cut"
        answered.append(len(part))
        return None

    await ask_in_halves(range(count), ask, InVain[int]())
    return cut, answered


def decompose_answer(statements: int) -> int:
    return statements * EXPECTED_DECOMPOSE_TOKENS_PER_STATEMENT + EXPECTED_REASONING_TOKENS


def link_answer(texts: int) -> int:
    """The same for fewer texts than ten, whose answer is shorter."""
    return EXPECTED_LINK_ANSWER_TOKENS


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
    return Reckoned(requests, [len(batch) for batch in batches], decompose_answer, at_once)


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
    more: list[int] = []
    for some in batched(batches, _LOOKED_UP, strict=False):
        async with connect() as connection:
            entries = [entry for batch in some for entry in batch]
            found = iter(await candidates_of(connection, entries, document_id, versions))
        for batch in some:
            offered = [next(found) for _ in batch]
            _, task = await asyncio.to_thread(n1_link_batches.question_of, batch, offered, llm)
            missing = len(batch) * n1_link.MOST_CANDIDATES - sum(map(len, offered))
            more.append(missing * EXPECTED_CANDIDATE_TOKENS if requests else 0)  # the first shows these alone
            requests.append(await asyncio.to_thread(request_of, purpose, task, stage))
    return Reckoned(requests, [len(batch) for batch in batches], link_answer, full_lists=more)


def projected_links(texts: int, model: Model, ontology_dir: Path, *, purpose: str) -> Reckoned:
    """The requests for so many texts that are not there yet to be counted."""
    most = n1_link_batches.ENTRIES_PER_REQUEST
    items = [min(most, texts - begun) for begun in range(0, texts, most)]
    empty = request_of(purpose, n1_link.link_task([]), stage_agent(model, ontology_dir, n1_link))
    a_text = EXPECTED_TEXT_TOKENS + n1_link.MOST_CANDIDATES * EXPECTED_CANDIDATE_TOKENS
    more = [max(0, empty.input_tokens + count * a_text - EXPECTED_LINK_INPUT_TOKENS) for count in items]
    request = replace(empty, input_tokens=EXPECTED_LINK_INPUT_TOKENS)
    return Reckoned([request] * len(items), items, link_answer, full_lists=more)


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
