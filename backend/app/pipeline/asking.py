"""How a stage asks the model (plan M1 6.2, 7): each request charged to an account (``answered``) -
for a stage of a document its owner's (``Asking``) - under the job - an attempt whose job ended or that
lost its lease asks no more - and every answer kept as it came under the run; and how a stage's run ends
by what broke it (``ended``). A budget spent ends the run as ``budget_exhausted`` and the job with it
(as ``batch_cap`` where it was the cap of the batch the job works for, ``price_changed`` where that was
released for another model or other weights than the worker's); an
answer cut at the output cap ends the run as failed (``answer_cut``), and one that never took its schema's
form (``model_unanswered``); a run another run's write came before ends as failed and passes the
stage over; any other error ends the run as failed and the attempt is asked again.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from pydantic_ai.messages import UserContent
from pydantic_ai.models import Model

from app.db.documents import Document
from app.db.runs import RunOutcome, finish_run
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job
from app.llm.calls import StageAgent, ask, build_agent
from app.llm.client import LLMNotConfigured, cost_weights, price_of
from app.llm.metering import BudgetExhausted, CapReached, PriceChanged
from app.llm.raw import RawResponses
from app.llm.schema import SCHEMA_DIR, load_schema
from app.pipeline.prefix import as_written
from app.usage.ledger import Charge
from app.usage.meter import LedgerMeter

# Ends a run with its outcome and result: ``finish_run`` one of a document's
type EndRun = Callable[[psycopg.AsyncConnection, UUID, RunOutcome, dict[str, Any]], Awaitable[object]]


class Unanswered(Exception):
    """No answer of a request took its schema's form, however often asked."""


class AnswerCut(Unanswered):
    """An answer was cut at the output cap: asked again under the same cap, it would be again."""


class Superseded(Exception):
    """Another run wrote the stage of the document while this one asked."""


async def answered(
    context: JobContext,
    job: Job,
    account_id: UUID,
    run_id: UUID,
    model_name: str,
    keeper: RawResponses,
    stage: StageAgent,
    purpose: str,
    prompt: str | Sequence[UserContent],
) -> dict[str, Any]:
    """The answer of ``stage`` to ``prompt`` (text, or text with a cache breakpoint), charged to the
    account, its texts as a document writes them (the raw answer is kept as it came); Unanswered where
    none took the schema's form."""
    if context.llm is None:  # a context without the model's settings has no model either
        raise PermanentError("model_not_configured", "the worker has no language model")
    weights, price = cost_weights(context.llm), price_of(context.llm)
    charge = Charge(account_id, job.id, purpose, model_name, run_id, weights=weights, price=price)
    # with the job: a handler left to unwind after it ended - cancelled, lost - asks no more
    meter = LedgerMeter(context.pool, charge, job)
    got = await ask(stage, prompt, meter=meter, raw=keeper)
    if got.cut:
        raise AnswerCut(got.failure or "an answer was cut at the output cap")
    if got.output is None:
        raise Unanswered(got.failure or "no answer took the schema's form")
    return as_written(got.output)


@dataclass(frozen=True)
class Asking:
    """One run's requests about a document, charged to its owner: its model, where they are kept."""

    context: JobContext
    job: Job
    document: Document
    run_id: UUID
    model: Model
    model_name: str
    keeper: RawResponses

    async def answer(
        self, stage: StageAgent, purpose: str, prompt: str | Sequence[UserContent]
    ) -> dict[str, Any]:
        """What ``answered`` says, charged to the document's owner."""
        return await answered(
            self.context, self.job, self.document.owner_id, self.run_id, self.model_name, self.keeper,
            stage, purpose, prompt,
        )  # fmt: skip

    def agent(self, schema: str, name: str, instructions: str) -> StageAgent:
        loaded = load_schema(self.context.settings.ontology_dir / SCHEMA_DIR, schema)
        return build_agent(self.model, schema=loaded, name=name, instructions=instructions)


def model_of(context: JobContext) -> tuple[Model, str]:
    """The worker's model and its name; PermanentError where it has none."""
    if context.model is None or context.llm is None:
        raise PermanentError("model_not_configured", "the worker has no language model")
    try:
        return context.model(), context.llm.openai_model
    except LLMNotConfigured as error:
        raise PermanentError("model_not_configured", "no key for the language model is set") from error


async def ended(
    context: JobContext,
    run_id: UUID,
    stage: str,
    work: Awaitable[dict[str, Any]],
    end: EndRun = finish_run,
) -> dict[str, Any]:
    """What ``work`` - the body of the run ``run_id`` of ``stage`` ("X3") - made; where it breaks,
    the run ended (``end``) by what broke it, as the module says."""

    async def end_run(outcome: RunOutcome, result: dict[str, Any]) -> None:
        async with context.pool.connection() as connection:
            await end(connection, run_id, outcome, result)

    try:
        return await work
    except BudgetExhausted as spent:
        await end_run("budget_exhausted", {})
        if isinstance(spent, PriceChanged):
            raise PermanentError("price_changed", "the batch was released for another price") from spent
        if isinstance(spent, CapReached):
            raise PermanentError("batch_cap", "the cap of the batch is reached") from spent
        raise PermanentError("budget_exhausted", "the account's token budget is spent") from spent
    except Superseded:
        failure = f"{stage} of the document was written by another run meanwhile"
        await end_run("failed", {"failure": failure})
        return {"superseded": True}
    except AnswerCut as cut:
        await end_run("failed", {"failure": "answer_cut"})
        raise PermanentError(
            "answer_cut", "an answer was cut at the output cap (LLM_MAX_OUTPUT_TOKENS)"
        ) from cut
    except Unanswered as unanswered:
        await end_run("failed", {"failure": str(unanswered)[:2000]})
        raise PermanentError(
            "model_unanswered", "the model's answer never took its schema's form"
        ) from unanswered
    except PermanentError as stopped:
        await end_run("failed", {"failure": stopped.code})
        raise
    except Exception as error:  # the attempt is asked again: its run ends here, by what broke it
        await end_run("failed", {"failure": type(error).__name__})
        raise
