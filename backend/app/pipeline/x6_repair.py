"""The job extract.repair: X6, then X5 again (plan M1 8.6, 8b, F2-F6; konzept §13.2 "X6 Reparatur |
nur fehlerhafte Einheiten erneut | 0-2 | wie X4").

X6 asks the model again for the work packages whose statements X5 or the reading of the answer found
wrong (app/pipeline/x6_units.py) - each once a job, twice at most in all -, with X4's question behind
the same prefix and the defects named (prompts/x6.py), side by side as X4 asks, and writes each anew as
soon as it is answered (app/pipeline/x6_unit.py). An answer out of form leaves its package as it was: it
is counted as a repair, and its finding (``x6.unanswered``) asks for one more; so does an answer of no
statement for a package that has some (``x6.empty_answer``). An answer cut at the output cap leaves it
too, but counts no repair and asks for none: no repair under a cap no higher asks the package again
(``x6.answer_cut``, with the cap). A budget spent lets no further package begin, as in X4, nor does a
provider's error, which ends the run as in X4. Then X5 checks the document again, its findings replacing
the ones before (app/pipeline/x5_stage.py) - also where the budget ended X6, before the job ends with
it.

A document is repaired once X5 has checked it, every package done then; one not checked yet goes on
with extract.run (``document_not_checked``). With nothing to repair - the editors took it meanwhile -
no model is asked. An attempt after a break asks none of the packages an attempt before asked, and
passes over an X6 done; X5 checks the document whenever a repair began since its last check
(app/db/runs.x5_owed) - this job's, or one that ended before its check, which extract.run checks too.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from app.conversion.base import Block
from app.db.conversions import all_blocks, printed_pages
from app.db.documents import Document, document_for_job
from app.db.findings import Finding, add_findings, drop_findings_naming
from app.db.runs import RunStart, done_stages, finish_run, stages_done_by, start_run, x5_owed
from app.db.units import count_repair
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.llm.calls import StageAgent, output_cap
from app.llm.metering import BudgetExhausted
from app.llm.raw import RawResponses
from app.pipeline.asking import AnswerCut, Asking, Unanswered, ended, model_of
from app.pipeline.extraction import REPAIR_KIND as REPAIR_KIND
from app.pipeline.extraction import document_in
from app.pipeline.ground import ground_of
from app.pipeline.progress import report
from app.pipeline.prompts import x6
from app.pipeline.side_by_side import PROVIDER_ERRORS, ask_side_by_side, fail_by_provider, first_of
from app.pipeline.x2_segments import WorkPackage
from app.pipeline.x4_question import UnitQuestions, unit_questions
from app.pipeline.x4_read import WrongUnit, read_unit
from app.pipeline.x5_stage import run_x5
from app.pipeline.x6_unit import EmptyAnswer, rewrite_unit
from app.pipeline.x6_units import RepairUnit, asked_by, repairable_units

PROMPT_VERSION = x6.PROMPT_VERSION


async def repair_document(context: JobContext, job: Job) -> dict[str, Any]:
    """The handler of extract.repair: X6 of the document, then X5 again."""
    document = await _current(context, document_in(job.payload))
    async with context.pool.connection() as connection:
        # X5 runs once X4 has done every package (app/pipeline/x4_statements.py): none is open then
        if "X5" not in await done_stages(connection, document.id):
            raise PermanentError("document_not_checked", "the document's extraction has not come to X5")
        done = await stages_done_by(connection, job.id)
        blocks = await all_blocks(connection, document.conversion_id)
        printed = await printed_pages(connection, document.conversion_id)
    if "X6" not in done:
        try:
            await run_x6(context, job, document, blocks, printed)
        except PermanentError as ending:
            # what was repaired - beside a request refused for good too - is checked all the same
            if ending.code in ("budget_exhausted", "model_refused"):
                await _check(context, job, document.id)
            raise
    await _check(context, job, document.id)
    async with context.pool.connection() as connection:  # the job's, whichever attempt asked
        units = len(await asked_by(connection, document.id, job.id))
        checked = "X5" in await stages_done_by(connection, job.id)
    return {"document_id": str(document.id), "units": units, "checked": checked}


async def _check(context: JobContext, job: Job, document_id: Any) -> None:
    """X5 again, where a repair began since the document's last check."""
    async with context.pool.connection() as connection:
        owed = await x5_owed(connection, document_id)
    if owed:
        await run_x5(context, job, await _current(context, document_id), again=True)


async def run_x6(
    context: JobContext, job: Job, document: Document, blocks: Sequence[Block], printed: Sequence[str | None]
) -> dict[str, Any]:
    """X6 of the document of these blocks (all of its conversion's, in order); the run's result, or
    ``{"units": 0}`` without a run where nothing is to be repaired."""
    model, model_name = model_of(context)
    assert context.llm is not None  # noqa: S101 - the stage has its model (model_of)
    async with context.pool.connection() as connection:
        asked = await asked_by(connection, document.id, job.id)
        repairable = await repairable_units(connection, document.id, output_cap(model))
        units = [unit for unit in repairable if unit.package.key not in asked]
        if not units:
            return {"units": 0}
        await report(connection, job, "repair_units", done=0, total=len(units))
    async with context.pool.connection() as connection:
        ground = await ground_of(connection, document)
        questions = await unit_questions(
            connection, context.llm, document, blocks, printed, ground, model, stage="x6"
        )
    await questions.check([unit.package for unit in units])
    async with context.pool.connection() as connection:
        start = RunStart(
            document.id,
            job.id,
            job.attempts,
            "X6",
            model_name,
            PROMPT_VERSION,
            ground.profile,
            ground.release,
        )
        run_id = await start_run(connection, start)
    keeper = RawResponses(context.storage.sync, run_id, "x6")
    asking = Asking(context, job, document, run_id, model, model_name, keeper)
    return await ended(context, run_id, "X6", _Repairs(asking, questions, len(units)).run(units))


@dataclass
class _Repairs:
    """One run's packages being asked again and written anew."""

    asking: Asking
    questions: UnitQuestions
    total: int
    done: int = 0
    written: int = 0
    dropped: int = 0
    targets_lost: int = 0
    spent: BudgetExhausted | None = None  # once set, no further package begins
    broken: Exception | None = None  # the provider's first error (PROVIDER_ERRORS); as spent
    unanswered: list[str] = field(default_factory=list)

    async def run(self, units: Sequence[RepairUnit]) -> dict[str, Any]:
        stage = self.asking.agent(x6.SCHEMA, x6.SCHEMA_NAME, x6.INSTRUCTIONS)
        await ask_side_by_side(self.asking.context.settings, units, lambda unit: self._unit(unit, stage))
        return await self._end()

    async def _unit(self, unit: RepairUnit, stage: StageAgent) -> None:
        if self.spent is not None or self.broken is not None:
            return

        def task(package: WorkPackage, node: str, excerpt: str) -> str:
            return x6.repair_task(package, node, excerpt, unit.defects, unit.kept)

        question = await self.questions.question(unit.package, task)
        try:
            answer = await self.asking.answer(stage, "x6.unit", question.prompt)
            read = read_unit(answer, self.questions.statements, unit.package)
        except BudgetExhausted as spent:
            self.spent = spent
            return
        except PROVIDER_ERRORS as error:
            self.broken = first_of(self.broken, error)
            return
        except AnswerCut:
            message = "the answer was cut at the output cap: the unit stays as it was"
            of_unit = {"unit": unit.package.key, "cap": stage.output_tokens}
            cut = Finding("x6.answer_cut", "warning", self.asking.document.id, message, None, of_unit)
            # the request is booked: the note that it was cut must not go with a cancel
            await asyncio.shield(self._left([cut], repaired=False, replaces="x6.answer_cut"))
            return
        except (Unanswered, WrongUnit):
            message = "the model's answer never took the form of the unit, or answered for another"
            of_unit = {"unit": unit.package.key}
            await self._left(
                [Finding("x6.unanswered", "warning", self.asking.document.id, message, None, of_unit)]
            )
            return
        key = unit.package.key
        named = [replace(found, details={**found.details, "unit": key}) for found in read.findings]
        read = replace(read, findings=[*question.findings, *named])
        context, job, document = self.asking.context, self.asking.job, self.asking.document
        left = False
        async with context.pool.connection() as connection:
            try:
                made = await rewrite_unit(connection, job, document, unit, read, run_id=self.asking.run_id)
            except EmptyAnswer:
                left = True  # the connection goes back first: a package holds one at a time
            else:
                self.written += made.statements
                self.dropped += made.dropped
                self.targets_lost += made.targets_lost
                self.done += 1
                await report(connection, job, "repair_units", done=self.done, total=self.total)
        if left:  # with what reading it found: the next repair is told what was wrong
            message = "the answer held no statement to write, of a unit that has some: it stays as it was"
            empty = Finding("x6.empty_answer", "warning", document.id, message, None, {"unit": key})
            await self._left([*read.findings, empty])

    async def _left(
        self, findings: Sequence[Finding], *, repaired: bool = True, replaces: str | None = None
    ) -> None:
        """The package the last of the findings names stays as it was; its repair is counted (it was
        paid for) where ``repaired`` - not for an answer cut at the cap, which changed nothing and is
        not asked again under that cap -, and the findings kept, in place of the package's findings of
        the rule ``replaces``: one cut a package."""
        context, job, document = self.asking.context, self.asking.job, self.asking.document
        key = findings[-1].details["unit"]
        self.unanswered.append(key)
        async with context.pool.connection() as connection:
            async with connection.transaction():
                await hold_lease(connection, job)
                if repaired:
                    await count_repair(connection, document.id, key)
                if replaces is not None:
                    await drop_findings_naming(connection, document.id, replaces, key)
                await add_findings(connection, document.id, self.asking.run_id, findings)
            self.done += 1
            await report(connection, job, "repair_units", done=self.done, total=self.total)

    async def _end(self) -> dict[str, Any]:
        if self.spent is not None:
            raise self.spent
        if self.broken is not None:
            fail_by_provider(self.broken)
        context, job, run_id = self.asking.context, self.asking.job, self.asking.run_id
        result = {
            "units": self.total,
            "statements": self.written,
            "dropped": self.dropped,
            "targets_lost": self.targets_lost,
            "unanswered": sorted(self.unanswered, key=lambda key: int(key[1:])),
        }
        async with context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, job)
            await finish_run(connection, run_id, "done", result)
        return result


async def _current(context: JobContext, document_id: Any) -> Document:
    """The document as it stands; ``document_gone`` where it does not."""
    async with context.pool.connection() as connection:
        current = None if document_id is None else await document_for_job(connection, document_id)
    if current is None:
        raise PermanentError("document_gone", "the document to repair is gone")
    return current
