"""The job align.choose (plan M3c C4): the model chooses among the entries of Wikidata and ESCO for the
confirmed concepts whose case the rules of align.run (app/pipeline/alignment.py) left open. It is started
apart, and what it asks is charged to the account that starts it, in whose lane it is; both jobs share one
unique key, so rule and model never run side by side.

Asked is once a model and version of the question (app/db/alignment_open.py), ten cases at a time, one request
after the other: what each shows is app/pipeline/n2_batches.py's, how the answer is read n2_read.py's. Each
batch, and each half of one asked in halves, is looked at once more before it is paid for, and each answer
written as soon as it is there, in one transaction under the attempt's lease and the concepts' lock
(n2_write.py); no lock and no connection is held while the model is asked. A choice is a proposal, for the
editors to confirm; that no candidate fits is noted and proposes nothing.

No case comes back for ever:
- One the answer leaves out, or whose choice was dropped, is asked once more at the end of the run, and then
  noted as asked.
- One whose answer is cut at the cap, or never takes the form, however little is asked beside it, is noted
  where the model answers otherwise, in this run or one before (app/pipeline/in_vain.py): under a higher
  cap it is not asked again before the question or the model is another.
- One without any candidate, or longer than the model's window holds, is not asked and costs nothing: every
  run looks at it, and asks once a release brings a candidate. Where all are too long and the model never
  answered, the window is set too small, and the run fails as ``prefix_too_long``.

The job's payload may name the ``model`` the cases were counted for (app/api/alignments.py): a worker that has
another asks nothing, reserves nothing and ends the job as ``other_model``, without a run.

A run the account's budget will not hold (app/pipeline/n2_reckoned.py) ends before its first request, as
``run_over_budget``, and leaves no run. A model silent, a budget spent and a provider's error end the run as
they end interpret.link's; what is written stays, and the next start goes on with the rest.

A run's result has counts alone: ``cases``, those due; ``counts``, by what became of them - ``chosen``,
``none`` (no candidate fits), ``changed`` and ``candidate_gone`` (n2_write.py), ``no_candidate``,
``too_long``, ``cut``, ``unformed`` and ``unanswered`` (noted, as said above) -; and ``dropped`` with its
``reasons``, those of n2_read.py.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic_ai.messages import UserContent

from app.db.alignment_open import OpenCase, open_cases
from app.db.alignments import end_alignment_run, start_alignment_run
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.llm.calls import StageAgent
from app.llm.raw import RawResponses
from app.llm.settings import LLMSettings
from app.pipeline.asking import answered, ended, model_of
from app.pipeline.in_vain import Failure, ask_in_halves
from app.pipeline.n1_reckoned import watch_requests
from app.pipeline.n1_requests import Requests, asker_for
from app.pipeline.n2_batches import CHOSEN_IN, PURPOSE, Offered, batches_of, question_of, startable
from app.pipeline.n2_read import read_choices
from app.pipeline.n2_reckoned import choice_requests
from app.pipeline.n2_write import ChoiceWriter
from app.pipeline.prompts import n2
from app.pipeline.reckoned import stage_agent


@dataclass(frozen=True)
class AccountAsking:
    """One run's requests, charged to the account that started it."""

    context: JobContext
    job: Job
    account_id: UUID
    run_id: UUID
    model_name: str
    keeper: RawResponses

    async def answer(
        self, stage: StageAgent, purpose: str, prompt: str | Sequence[UserContent]
    ) -> dict[str, Any]:
        return await answered(
            self.context, self.job, self.account_id, self.run_id, self.model_name, self.keeper, stage,
            purpose, prompt,
        )  # fmt: skip


async def choose_entries(context: JobContext, job: Job) -> None:
    """The handler of align.choose."""
    settings, llm = context.settings, context.llm
    async with context.pool.connection() as connection:
        await startable(connection, settings)
    model, model_name = model_of(context)
    if job.payload.get("model", model_name) != model_name:  # as the API names it, which counted the cases
        raise PermanentError("other_model", "OPENAI_MODEL of the API and of this worker differ")
    assert llm is not None  # noqa: S101 - it has its model (model_of)
    asker = asker_for(llm, n2.PROMPT_VERSION)
    async with context.pool.connection() as connection:
        cases = [case for system in CHOSEN_IN for case in await open_cases(connection, system, asker)]
    # the tokenizer over every case: beside the event loop
    batches, too_long = await asyncio.to_thread(batches_of, cases, llm)
    account_id = UUID(job.lane)  # app/jobs/queue.py, account_lane
    await watch_requests(
        context, job, account_id,
        lambda: choice_requests(context.pool.connection, batches, asker, llm, model, settings.ontology_dir),
    )  # fmt: skip
    async with context.pool.connection() as connection, connection.transaction():
        await hold_lease(connection, job)  # an attempt that lost it starts no run
        run_id = await start_alignment_run(connection, job, model_name, asker.prompt_version)
    writer = ChoiceWriter(context, job, run_id, asker, total=len(cases))
    writer.counts["too_long"] = too_long
    keeper = RawResponses(context.storage.sync, run_id, "n2")
    asking = AccountAsking(context, job, account_id, run_id, model_name, keeper)
    work = _run(
        batches, Requests(asking, PURPOSE), writer, llm, stage_agent(model, settings.ontology_dir, n2)
    )
    await ended(context, run_id, "N2", work, end=end_alignment_run)


async def _run(
    batches: Sequence[Sequence[OpenCase]],
    requests: Requests[Offered],
    writer: ChoiceWriter,
    llm: LLMSettings,
    stage: StageAgent,
) -> dict[str, object]:
    if not batches and writer.total and not await writer.answered_before():  # the window is set too small
        raise PermanentError("prefix_too_long", f"none of {writer.total} cases fits the model's window")

    async def still(half: Sequence[Offered]) -> list[Offered]:
        return await writer.offered([each.case for each in half])

    async def ask_all(batches: Sequence[Sequence[OpenCase]], *, again: bool) -> None:
        async def ask(batch: Sequence[Offered]) -> Failure | None:
            if requests.stopped:
                return None
            items, task = await asyncio.to_thread(question_of, batch, llm)
            answer = await requests.answer(stage, task)
            if answer is None or isinstance(answer, str):
                return answer
            read = read_choices(answer, items, batch[0].case.system)
            await writer.answered(batch, items, read, requests.in_vain.answer(), again=again)
            return None

        for batch in batches:
            if requests.stopped:
                return
            if offered := await writer.offered(batch):
                await ask_in_halves(offered, ask, requests.in_vain, still)

    await ask_all(batches, again=False)
    once_more, _ = await asyncio.to_thread(batches_of, writer.left_out, llm)
    await ask_all(once_more, again=True)
    if requests.to_settle:
        await writer.settle(requests.in_vain)
    requests.end()
    return await writer.finish()
