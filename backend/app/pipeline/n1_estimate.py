"""What the interpretation of a document will ask, counted before it asks (plan M3b E4), as the estimate's
command prints it with ``--interpretation`` (app/pipeline/estimate.py): numbers alone. What is due, how it is
batched and worded is the jobs' own doing (app/pipeline/n1_decompose.py, n1_link.py), so what they hold back
or a rule settles is not counted. What no reckoning knows, batches halved after a failure among it, says
app/pipeline/n1_reckoned.py.

While statements are due, what is to be linked is not there yet: the requests for concepts are projected from
the number of statements, and so labelled (``basis``). They are reckoned once none is due - before embed.run
has run, with the candidates the words alone find. A draft copy is reckoned without what its first job takes
over from the revisions before (app/db/interpretation_copy.py), so too high until that has begun."""

import asyncio
import math
from contextlib import nullcontext
from typing import Any

import psycopg
from pydantic_ai.models import Model

from app.core.settings import Settings
from app.db.decompositions import due_statements
from app.db.documents import Document
from app.jobs.outcome import PermanentError
from app.llm.client import cost_weights
from app.llm.metering import FULL, Weights
from app.llm.settings import LLMSettings
from app.pipeline import n1_batches, n1_decompose, n1_link, n1_link_batches
from app.pipeline.interpretation import unlocked
from app.pipeline.n1_link import LinkPlan, plan_of
from app.pipeline.n1_lists import choices_of
from app.pipeline.n1_reckoned import (
    ASSUMPTIONS,
    EXPECTED_TEXTS_PER_STATEMENT,
    Reckoned,
    decompose_requests,
    link_requests,
    projected_links,
)
from app.pipeline.n1_requests import asker_for
from app.pipeline.prompts import n1
from app.pipeline.prompts import n1_link as n1_link_prompt
from app.pipeline.side_by_side import at_once


async def interpretation_estimate(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    llm: LLMSettings,
    document: Document,
    model: Model,
) -> dict[str, Any]:
    """The estimate as the command prints it, read through ``connection`` alone, which may be a snapshot that
    refuses writes. It begins with ``left_needed``, what the account must have left for both jobs where every
    question for concepts shows all the candidates it may, as in a first document it may come to;
    ``left_if_lists_stay_short`` is that without them, what the watch lets pass. ``job_ends_as`` is the code
    interpret.run ends with as things stand, whatever the numbers."""
    weights = cost_weights(llm)
    decompose, statements = await _decompose(connection, settings, llm, document, model)
    link, texts = await _link(connection, settings, llm, document, model, statements["statements"])
    parts = (decompose, link)
    expected = sum(part.expected(weights) for part in parts)
    short = expected + max(part.room(weights) for part in parts)
    return {
        "total": {
            "left_needed": short + link.more_with_full_lists,
            "left_if_lists_stay_short": short,
            "requests": sum(len(part.requests) for part in parts),
            "charged_expected": expected,
            "charged_once_at_cap": sum(_once_at_cap(part, weights) for part in parts),
        },
        "document_id": str(document.id),
        "job_ends_as": await _ends_as(connection, settings, document),
        "weights": {"cached_input": str(weights.cached_input), "output": str(weights.output)},
        "assumptions": dict(ASSUMPTIONS),
        "decompose": statements | await sums(decompose, weights),
        "link": texts | await sums(link, weights) | {"more_with_full_lists": link.more_with_full_lists},
    }


async def _ends_as(connection: psycopg.AsyncConnection, settings: Settings, document: Document) -> str | None:
    try:
        unlocked(settings)
    except PermanentError as locked:
        return locked.code
    refused = await n1_decompose.refusal_of(connection, document)
    return None if refused is None else refused.code


async def _decompose(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    llm: LLMSettings,
    document: Document,
    model: Model,
) -> tuple[Reckoned, dict[str, Any]]:
    due = await due_statements(connection, document.id, asker_for(llm, n1.PROMPT_VERSION))
    held_back = len(await due_statements(connection, document.id)) - len(due)
    choices = await choices_of(connection, document.id)
    batches, too_long = await asyncio.to_thread(n1_batches.batches_of, due, choices, llm)
    reckoned = await decompose_requests(
        batches, choices, model, settings.ontology_dir,
        purpose=n1_decompose.PURPOSE, at_once=at_once(settings),
    )  # fmt: skip
    counts = {"statements": len(due) - too_long, "held_back": held_back, "too_long": too_long}
    return reckoned, {"basis": "reckoned"} | counts


async def _link(
    connection: psycopg.AsyncConnection,
    settings: Settings,
    llm: LLMSettings,
    document: Document,
    model: Model,
    statements: int,
) -> tuple[Reckoned, dict[str, Any]]:
    plan = await plan_of(connection, document.id, asker_for(llm, n1_link_prompt.PROMPT_VERSION))
    if statements:
        texts = len(plan.to_ask) + math.ceil(statements * EXPECTED_TEXTS_PER_STATEMENT)
        projected = projected_links(texts, model, settings.ontology_dir, purpose=n1_link.PURPOSE)
        return projected, _texts("projected_from_statements", plan, texts, 0)
    batches, too_long = await asyncio.to_thread(n1_link_batches.batches_of, plan.to_ask, llm)
    reckoned = await link_requests(
        lambda: nullcontext(connection), batches, document.id, n1_link_batches.versions_of(settings),
        llm, model, settings.ontology_dir, purpose=n1_link.PURPOSE,
    )  # fmt: skip
    return reckoned, _texts("reckoned", plan, len(plan.to_ask) - too_long, too_long)


def _texts(basis: str, plan: LinkPlan, texts: int, too_long: int) -> dict[str, Any]:
    known = len(plan.known)
    return {
        "basis": basis, "texts": texts, "known": known, "held_back": plan.held, "rejected": plan.rejected,
        "too_long": too_long,
    }  # fmt: skip


async def sums(part: Reckoned, weights: Weights) -> dict[str, Any]:
    """The requests of one job as an estimate prints them; so N2's too (app/pipeline/n2_reckoned.py)."""
    more, charged = await part.one_always_cut(weights)
    _, tokens = await part.one_always_cut(FULL)
    return {
        "requests": len(part.requests),
        "input_tokens": sum(request.input_tokens for request in part.requests),
        "output_tokens": sum(request.output_tokens for request in part.requests),
        "answer_tokens_expected": sum(part.answers),
        "charged_expected": part.expected(weights),
        "charged_once_at_cap": _once_at_cap(part, weights),
        "room": part.room(weights),
        "one_always_cut_adds": {"requests": more, "tokens": tokens, "charged": charged},
    }


def _once_at_cap(part: Reckoned, weights: Weights) -> int:
    """What they are charged where each is asked once and answered up to its cap: no bound, as an answer cut
    there is asked again in halves."""
    return sum(weights.held(request.input_tokens, request.output_tokens) for request in part.requests)
