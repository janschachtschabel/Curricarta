"""The job interpret.run (plan M3b E2), the first step of a document's interpretation
(app/pipeline/interpretation.py): its learning outcomes, development goals and standards decomposed by the
model, under a run of the stage N1.

A document X5 has checked as it stands is interpreted, frozen or a draft; one it owes a check - never
checked, edited since - ends the job as ``document_not_checked``, an import from MEM-Schule, whose wording
is not ours to hand to a provider (V14), as ``not_interpretable``. A draft copy first takes over what still
fits of the revision it copies. What is due then (app/db/decompositions.py) is asked in batches
(app/pipeline/n1_batches.py), side by side as X4 asks its units, no database connection held meanwhile.

Each batch is written as soon as it is answered, in one transaction under the attempt's lease and the tree's
lock. Editors change the document beside it: the answer for a statement edited or taken away since it was read
is dropped, as is one for a statement a person decided on meanwhile; the batch's others are written. A
statement the answer leaves out stays due for the next run.

A batch whose answer is cut at the output cap, or never takes the form, is asked in halves, down to the one
statement it fails on. Is the fault the statement's and not the model's (app/pipeline/in_vain.py), it is noted
in the run's result and held back from later runs (app/db/decompose_notes.py): one statement keeps neither the
others nor the document's next step waiting, and the run ends done. Is it the model's, the run ends as
``answer_cut`` or ``model_unanswered``. A statement too long for the model's window is counted, not asked and
not held back; where no other is due in a document never answered, the run ends as ``prefix_too_long``.

A budget spent and a provider's error end the run as they end X4's: the batches asking are written first, and
the next job asks the rest alone. No finding is written (V16) and nothing of the document changes, so X5
owes it no check.

The run's result: its notes, and of a run done ``asked`` (statements), ``made`` (decompositions), ``dropped``
and of it ``reasons`` - those of app/pipeline/n1_read.py, ``changed`` and ``decided`` -, and ``counts``, the
statements of this run by what became of them: ``decomposed``, ``empty``, ``cut``, ``unformed``,
``unanswered`` (left out), ``too_long``.
"""

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final

import psycopg

from app.db.decompose_notes import Asker, begin_notes, note, was_answered
from app.db.decompositions import DueStatement, due_statements, empty_answer, replace_decompositions
from app.db.documents import Document, document_for_job
from app.db.interpretation_copy import adopt_interpretation
from app.db.runs import RunStart, done_stages, finish_run, start_run, x5_owed
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.llm.calls import StageAgent
from app.llm.metering import BudgetExhausted
from app.llm.raw import RawResponses
from app.pipeline.asking import AnswerCut, Asking, Unanswered, ended, model_of
from app.pipeline.extraction import document_in
from app.pipeline.in_vain import Failure, InVain, ask_in_halves
from app.pipeline.interpretation import RUN_KIND, enqueue_next, next_made, report_step, unlocked
from app.pipeline.n1_batches import batches_of, question_of
from app.pipeline.n1_lists import Choices, choices_of
from app.pipeline.n1_read import ReadDecompositions, read_decompositions
from app.pipeline.prompts import n1
from app.pipeline.side_by_side import PROVIDER_ERRORS, ask_side_by_side, fail_by_provider, first_of
from app.vocab.lookup import current_release

PURPOSE: Final = "n1.decompose"  # as the ledger books its requests


async def interpret_document(context: JobContext, job: Job) -> None:
    """The handler of interpret.run."""
    unlocked(context.settings)
    document_id = document_in(job.payload)
    async with context.pool.connection() as connection:
        if await next_made(connection, job) is not None:
            return
        document = None if document_id is None else await document_for_job(connection, document_id)
        if document is None:
            raise PermanentError("document_gone", "the document to interpret is gone")
        if document.mem_iri is not None:
            raise PermanentError("not_interpretable", "an import from MEM-Schule is not interpreted")
        if "X5" not in await done_stages(connection, document.id) or await x5_owed(connection, document.id):
            raise PermanentError("document_not_checked", "X5 has not checked the document as it stands")
        async with connection.transaction():
            await hold_lease(connection, job)
            await adopt_interpretation(connection, document.id)
    # on its own: in the block above, the locks on the job, the tree and the concepts would be held on
    async with context.pool.connection() as connection:
        due = await due_statements(connection, document.id, asker_of(context))
    if due:
        await _decompose(context, job, document, due)
    async with context.pool.connection() as connection:
        await enqueue_next(connection, context.settings, job, document.id, RUN_KIND)


def asker_of(context: JobContext) -> Asker | None:
    """What the worker would ask with; None where it has no language model - a run says so (``model_of``)."""
    if context.llm is None:
        return None
    return Asker(context.llm.openai_model, n1.PROMPT_VERSION, context.llm.llm_max_output_tokens)


async def _decompose(context: JobContext, job: Job, document: Document, due: Sequence[DueStatement]) -> None:
    model, model_name = model_of(context)
    asker = asker_of(context)
    assert context.llm is not None and asker is not None  # noqa: S101 - it has its model (model_of)
    async with context.pool.connection() as connection:
        choices = await choices_of(connection, document.id)
        release = await current_release(connection)
    # the tokenizer over every wording: beside the event loop
    batches, too_long = await asyncio.to_thread(batches_of, due, choices, context.llm)
    async with context.pool.connection() as connection:
        async with connection.transaction():
            await hold_lease(connection, job)  # an attempt that lost it starts no run that would never end
            start = RunStart(
                document.id, job.id, job.attempts, "N1", model_name, asker.prompt_version, None, release
            )
            run_id = await start_run(connection, start)
            await begin_notes(connection, run_id)
        await report_step(connection, job, done=0, total=len(due))
    keeper = RawResponses(context.storage.sync, run_id, "n1")
    asking = Asking(context, job, document, run_id, model, model_name, keeper)
    work = _Batches(asking, choices, len(due), asker)
    await ended(context, run_id, "N1", work.run(batches, too_long))


@dataclass
class _Batches:
    """One run's batches being asked and written."""

    asking: Asking
    choices: Choices
    total: int  # statements
    asker: Asker
    done: int = 0  # statements
    made: int = 0  # decompositions
    counts: Counter[str] = field(default_factory=Counter)
    dropped: Counter[str] = field(default_factory=Counter)
    spent: BudgetExhausted | None = None  # once set, no further batch begins
    broken: Exception | None = None  # the provider's first error (PROVIDER_ERRORS); as spent
    in_vain: InVain[DueStatement] = field(default_factory=InVain)

    async def run(self, batches: Sequence[Sequence[DueStatement]], too_long: int) -> dict[str, object]:
        if not batches and not await self._answered_before():  # the window is set too small, it seems
            raise PermanentError("prefix_too_long", f"none of {too_long} statements fits the model's window")
        self.counts["too_long"] = too_long
        stage = self.asking.agent(n1.SCHEMA, n1.SCHEMA_NAME, n1.INSTRUCTIONS)

        async def ask(batch: Sequence[DueStatement]) -> Failure | None:
            return await self._ask(batch, stage)

        await ask_side_by_side(
            self.asking.context.settings, batches, lambda batch: ask_in_halves(batch, ask, self.in_vain)
        )
        return await self._end()

    async def _answered_before(self) -> bool:
        async with self.asking.context.pool.connection() as connection:
            return await was_answered(connection, self.asking.document.id, self.asker)

    async def _ask(self, batch: Sequence[DueStatement], stage: StageAgent) -> Failure | None:
        """Ask for the batch and write what is answered; how it failed where asking for less may help."""
        if self.spent is not None or self.broken is not None or self.in_vain.failed is not None:
            return None
        asked, task = question_of(batch, self.choices)
        try:
            answer = await self.asking.answer(stage, PURPOSE, task)
        except BudgetExhausted as spent:
            self.spent = spent
        except PROVIDER_ERRORS as error:
            self.broken = first_of(self.broken, error)
        except AnswerCut:
            return "cut"
        except Unanswered:
            return "unformed"
        else:
            held = self.in_vain.answer()
            lists = self.choices
            read = read_decompositions(
                answer, asked, lists.operator_iris, dimensions=lists.dimension_iris, codes=lists.codes
            )
            await self._write(asked, read, held)
        return None

    async def _write(
        self,
        asked: Sequence[n1.AskedStatement],
        read: ReadDecompositions,
        held: Sequence[tuple[Failure, DueStatement]],
    ) -> None:
        """Write what was read, and note those ``held`` back."""
        context, job, document = self.asking.context, self.asking.job, self.asking.document
        made, dropped, empty = 0, Counter(read.dropped), []
        counts = Counter(unanswered=len(read.unanswered))
        async with context.pool.connection() as connection:
            async with connection.transaction():
                await hold_lease(connection, job)
                for statement in asked:
                    if (found := read.made.get(statement.statement_id)) is None:
                        continue  # left out
                    written = await replace_decompositions(  # takes the tree's lock, held to the end
                        connection, document.id, self.asking.run_id, statement.statement_id,
                        statement.text_hash, found,
                    )  # fmt: skip
                    if written is None:
                        dropped["changed"] += 1
                    elif not found:
                        empty.append(empty_answer(statement.statement_id, statement.text_hash))
                    elif written == 0:
                        dropped["decided"] += 1
                    else:
                        made += written
                        counts["decomposed"] += 1
                await self._note(connection, held, answered=True, empty=empty)
            self.made += made
            self.dropped += dropped
            self.counts += counts + Counter(empty=len(empty)) + Counter(kind for kind, _ in held)
            self.done += len(asked) + len(held)
            await report_step(connection, job, done=self.done, total=self.total)

    async def _note(
        self,
        connection: psycopg.AsyncConnection,
        held: Sequence[tuple[Failure, DueStatement]],
        *,
        answered: bool = False,
        empty: Sequence[dict[str, str]] = (),
    ) -> None:
        kinds: dict[Failure, list[dict[str, Any]]] = {"cut": [], "unformed": []}
        for kind, due in held:
            kinds[kind].append({"statement": str(due.statement_id), "text_hash": due.text_hash})
        cut = [said | {"cap": self.asker.cap} for said in kinds["cut"]]
        await note(
            connection,
            self.asking.run_id,
            answered=answered,
            empty=empty,
            cut=cut,
            unformed=kinds["unformed"],
        )

    async def _settle(self) -> None:
        """Note what failed alone after the last answer, where the fault is the statements'."""
        context, job, document = self.asking.context, self.asking.job, self.asking.document
        async with context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, job)
            answered = await was_answered(connection, document.id, self.asker)
            held = self.in_vain.end(answered=answered)
            await self._note(connection, held)
        self.counts.update(kind for kind, _ in held)

    async def _end(self) -> dict[str, object]:
        # not after a provider's error: one going down answers out of form first, and the job's attempts would
        # hold back some more each
        if self.in_vain.waiting and self.in_vain.failed is None and self.broken is None:
            await self._settle()
        if self.spent is not None:
            raise self.spent
        if self.broken is not None:
            fail_by_provider(self.broken)
        if self.in_vain.failed is not None:
            raise self.in_vain.failed
        kinds = ("decomposed", "empty", "cut", "unformed", "unanswered", "too_long")
        result: dict[str, object] = {
            "asked": self.total,
            "made": self.made,
            "dropped": self.dropped.total(),
            "reasons": dict(self.dropped),
            "counts": {kind: self.counts[kind] for kind in kinds},
        }
        context, job, run_id = self.asking.context, self.asking.job, self.asking.run_id
        async with context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, job)
            await finish_run(connection, run_id, "done", result)
        return result
