"""The job interpret.run (plan M3b E2), the first step of a document's interpretation
(app/pipeline/interpretation.py): its learning outcomes, development goals and standards decomposed by the
model, under a run of the stage N1.

A document X5 has checked as it stands is interpreted, frozen or a draft; one it owes a check - never
checked, edited since - ends the job as ``document_not_checked``, an import from MEM-Schule, whose wording
is not ours to hand to a provider (V14), as ``not_interpretable``. A draft copy first takes over what still
fits of the revision it copies. What is due then (app/db/decompositions.py) is asked in batches of
``STATEMENTS_PER_REQUEST``, side by side as X4 asks its units, no database connection held meanwhile. An
answer cut at the output cap has its batch asked in halves.

Each batch is written as soon as it is answered, in one transaction under the attempt's lease and the tree's
lock. Editors change the document beside it: the answer for a statement edited or taken away since it was read
is dropped, as is one for a statement a person decided on meanwhile; the batch's others are written. A
statement the answer leaves out stays due for the next run.

A budget spent, a provider's error, a statement alone whose answer is cut (``answer_cut``) and a batch whose
answers never took the form (``model_unanswered``) end the run as they end X4's: the batches asking are
written first, and the next job asks the rest alone. No finding is written (V16) and nothing of the document
changes, so X5 owes it no check.

The run's result: ``part`` "decompose"; ``empty``, the statements found to name no action, which no other row
tells - noted with each batch, so a run that failed, was cancelled or died with its worker tells them too -;
and of a run done ``asked`` (statements), ``made`` (decompositions), ``unanswered`` (statements left out),
``dropped`` and of it ``reasons``: those of app/pipeline/n1_read.py, ``changed`` and ``decided``.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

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
from app.pipeline.interpretation import RUN_KIND, enqueue_next, next_made, report_step, unlocked
from app.pipeline.n1_lists import Choices, choices_of
from app.pipeline.n1_read import ReadDecompositions, read_decompositions
from app.pipeline.prompts import n1
from app.pipeline.side_by_side import PROVIDER_ERRORS, ask_side_by_side, fail_by_provider, first_of
from app.vocab.lookup import current_release

PURPOSE: Final = "n1.decompose"  # as the ledger books its requests
STATEMENTS_PER_REQUEST = 25  # V9: room for the answers under the output cap
# Added to what is there in one statement: batches written side by side lose none of each other's
_NOTE_EMPTY = """
UPDATE extraction_run SET result = jsonb_build_object(
    'part', 'decompose', 'empty', coalesce(result -> 'empty', '[]') || %s
) WHERE id = %s AND outcome IS NULL
"""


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
        due = await due_statements(connection, document.id)
    if due:
        await _decompose(context, job, document, due)
    async with context.pool.connection() as connection:
        await enqueue_next(connection, context.settings, job, document.id, RUN_KIND)


def batches_of(due: Sequence[DueStatement]) -> list[Sequence[DueStatement]]:
    """The statements of each request, in the document's order."""
    return [due[at : at + STATEMENTS_PER_REQUEST] for at in range(0, len(due), STATEMENTS_PER_REQUEST)]


def question_of(batch: Sequence[DueStatement], choices: Choices) -> tuple[list[n1.AskedStatement], str]:
    """The batch's statements under their keys in the question, and the question's text."""
    asked = [
        n1.AskedStatement(
            f"a{number}", due.statement_id, due.text_hash, due.verbatim, due.kind, " / ".join(due.path)
        )
        for number, due in enumerate(batch, 1)
    ]
    return asked, n1.decompose_task(asked, choices.operators, choices.dimensions)


async def _decompose(context: JobContext, job: Job, document: Document, due: Sequence[DueStatement]) -> None:
    model, model_name = model_of(context)
    async with context.pool.connection() as connection:
        choices = await choices_of(connection, document.id)
        release = await current_release(connection)
        async with connection.transaction():
            await hold_lease(connection, job)  # an attempt that lost it starts no run that would never end
            start = RunStart(
                document.id, job.id, job.attempts, "N1", model_name, n1.PROMPT_VERSION, None, release
            )
            run_id = await start_run(connection, start)
            await _note_empty(connection, run_id, [])
        await report_step(connection, job, done=0, total=len(due))
    keeper = RawResponses(context.storage.sync, run_id, "n1")
    asking = Asking(context, job, document, run_id, model, model_name, keeper)
    await ended(context, run_id, "N1", _Batches(asking, choices, len(due)).run(due))


async def _note_empty(
    connection: psycopg.AsyncConnection, run_id: UUID, answers: Sequence[dict[str, str]]
) -> None:
    await connection.execute(_NOTE_EMPTY, (Jsonb(list(answers)), run_id))


@dataclass
class _Batches:
    """One run's batches being asked and written."""

    asking: Asking
    choices: Choices
    total: int  # statements, as the counts below but ``made``
    done: int = 0
    made: int = 0
    left_out: int = 0
    dropped: Counter[str] = field(default_factory=Counter)
    spent: BudgetExhausted | None = None  # once set, no further batch begins
    broken: Exception | None = None  # the provider's first error (PROVIDER_ERRORS); as spent
    unanswered: int = 0  # of batches whose answers never took the form
    cut: int = 0  # asked alone, and the answer cut

    async def run(self, due: Sequence[DueStatement]) -> dict[str, object]:
        stage = self.asking.agent(n1.SCHEMA, n1.SCHEMA_NAME, n1.INSTRUCTIONS)
        await ask_side_by_side(
            self.asking.context.settings, batches_of(due), lambda batch: self._batch(batch, stage)
        )
        return await self._end()

    async def _batch(self, batch: Sequence[DueStatement], stage: StageAgent) -> None:
        if self.spent is not None or self.broken is not None:
            return
        asked, task = question_of(batch, self.choices)
        halves: list[Sequence[DueStatement]] = []
        try:
            answer = await self.asking.answer(stage, PURPOSE, task)
        except BudgetExhausted as spent:
            self.spent = spent
        except PROVIDER_ERRORS as error:
            self.broken = first_of(self.broken, error)
        except AnswerCut:
            if len(batch) == 1:
                self.cut += 1
            else:
                halves = [batch[: len(batch) // 2], batch[len(batch) // 2 :]]
        except Unanswered:
            self.unanswered += len(batch)
        else:
            lists = self.choices
            read = read_decompositions(
                answer, asked, lists.operator_iris, dimensions=lists.dimension_iris, codes=lists.codes
            )
            await self._write(asked, read)
        for half in halves:  # one after the other, in the batch's place among those side by side
            await self._batch(half, stage)

    async def _write(self, asked: Sequence[n1.AskedStatement], read: ReadDecompositions) -> None:
        context, job, document = self.asking.context, self.asking.job, self.asking.document
        made, dropped, empty = 0, Counter(read.dropped), []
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
                await _note_empty(connection, self.asking.run_id, empty)
            self.made += made
            self.dropped += dropped
            self.left_out += len(read.unanswered)
            self.done += len(asked)
            await report_step(connection, job, done=self.done, total=self.total)

    async def _end(self) -> dict[str, object]:
        if self.spent is not None:
            raise self.spent
        if self.broken is not None:
            fail_by_provider(self.broken)
        if self.cut:
            raise AnswerCut(f"the answers for {self.cut} statements asked alone were cut at the output cap")
        if self.unanswered:
            raise Unanswered(f"{self.unanswered} statements were never answered in form")
        result: dict[str, object] = {
            "asked": self.total,
            "made": self.made,
            "dropped": self.dropped.total(),
            "reasons": dict(self.dropped),
            "unanswered": self.left_out,
        }
        context, job, run_id = self.asking.context, self.asking.job, self.asking.run_id
        async with context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, job)
            await finish_run(connection, run_id, "done", result)
        return result
