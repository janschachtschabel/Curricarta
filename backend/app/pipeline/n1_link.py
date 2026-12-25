"""The job interpret.link (plan M3b E5), the third step of a document's interpretation
(app/pipeline/interpretation.py): what its decompositions, titles and content speak of, linked to concepts
under a run of the stage N1, of ``part`` "link".

Before any request, and without a model too, the rule ``n1.area``: the titles of areas that recur in the
document, or that a confirmed area is called by, are areas, and their nodes linked to them
(app/pipeline/n1_areas.py). Beside it the rule ``n1.occupation``: a specification of vocational education
that names an occupation of the KldB is linked to it (app/pipeline/n1_occupation.py).

What else is to be linked (app/db/link_work.py) is asked once a text (app/pipeline/n1_link_batches.py). First
the rule ``n1.label``: a text that is the label of one concept, beyond doubt, is linked to it, and no model
asked; a homonym is not guessed (app/db/link_choice.py). The others the model is asked about, ten at a time
and one request after the other: each offers the candidates found just before it (app/db/candidates.py) -
confirmed concepts and the document's own proposals, what the batch before proposed among them -, and the
answer chooses some by their numbers or names a new label, which is proposed. Before each batch is paid for,
and each half of one that failed, its texts are looked at once more: one whose label a batch before proposed
is linked by the rule, one an editor settled since is left out. Last, the rule ``n1.competency``: a
decomposition of learners with a known operator expresses the competency of that and of its content, a content
a person chose too; where that is another by now, the link of the one before is replaced, unless a person
decided on it, and the proposal stays.

The document is not asked to stand checked, unlike in the first step: editors change it beside the chain, and
the texts are read as they are now. Each answer is written as soon as it is there, in one transaction
under the attempt's lease, the tree's lock and the concepts', in this order (app/pipeline/n1_link_write.py);
no lock and no connection is held while the model is asked. For a text changed, gone or decided on by a person
since it was read nothing is written, nor proposed. What the editors rejected is linked to nowhere and not
made again.

A text that names no concept, or only a rejected one, is noted in the run's result, and one the model fails on
alone where the fault is the text's (app/pipeline/in_vain.py): by its hash, so that it is not paid for again
while the model and the question are the same (app/db/decompose_notes.py) - nor, of a rejected concept, before
that is open again. What an answer leaves out stays to be asked. A run the account's budget will not hold
(app/pipeline/n1_reckoned.py) ends before its first request, as ``run_over_budget``. This, a model silent, a
budget spent and a provider's error end the run as they end interpret.run's, once the competencies of what is
linked are made.

A start with nothing left to do - all linked, settled or too long - leaves no run. The run's result: its
notes, and of a run done ``asked`` (texts put to the model, but for those settled before a half of their batch
was), ``made`` (links to contents), ``competencies`` (links to them), ``areas`` (links to areas),
``occupations`` (links to them) and ``occupations_open`` (specifications that name one, but not which),
``dropped`` and of it ``reasons`` - those of app/pipeline/n1_link_read.py and app/db/link_choice.py,
``changed`` and ``candidate_gone`` -, and ``counts``, the texts by what became of them: ``known`` (linked by
their label), ``linked`` (by the model), ``none`` (no concept), ``rejected``, ``cut``, ``unformed``,
``unanswered``, ``held`` (noted by a run before), ``too_long`` and ``nameless`` (signs alone).
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final
from uuid import UUID

import psycopg

from app.db.area_work import AreasDue, areas_due
from app.db.decompose_notes import Asker, begin_notes, held_entries, was_answered
from app.db.documents import Document, document_for_job
from app.db.link_choice import named_by, to_express
from app.db.link_work import unlinked
from app.db.runs import RunStart, start_run
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.llm.calls import StageAgent
from app.llm.raw import RawResponses
from app.pipeline.asking import Asking, ended, model_of
from app.pipeline.extraction import document_in
from app.pipeline.in_vain import Failure, ask_in_halves
from app.pipeline.interpretation import LINK_KIND, enqueue_next, next_made, report_step, unlocked
from app.pipeline.n1_link_batches import (
    LinkEntry,
    batches_of,
    candidates_of,
    entries_of,
    question_of,
    version_of,
)
from app.pipeline.n1_link_read import read_choices
from app.pipeline.n1_link_write import LinkWriter
from app.pipeline.n1_occupation import OccupationsDue, occupations_due
from app.pipeline.n1_reckoned import link_requests, watch_requests
from app.pipeline.n1_requests import Requests, asker_for
from app.pipeline.prompts import n1_link
from app.vocab.lookup import current_release

PURPOSE: Final = "n1.link"  # as the ledger books its requests
_NO_OCCUPATIONS: Final = OccupationsDue()


@dataclass(frozen=True)
class LinkPlan:
    """The document's texts to link, by what is done with them."""

    known: list[LinkEntry]  # by the rule
    to_ask: list[LinkEntry]
    rejected: int
    held: int
    nameless: int
    competencies: bool  # whether some may be due already
    areas: AreasDue
    occupations: OccupationsDue = _NO_OCCUPATIONS  # not read by ``plan_of``: no model is asked for them

    @property
    def entries(self) -> int:
        return len(self.known) + len(self.to_ask) + self.rejected + self.held


async def link_document(context: JobContext, job: Job) -> None:
    """The handler of interpret.link."""
    unlocked(context.settings)
    document_id = document_in(job.payload)
    async with context.pool.connection() as connection:
        if await next_made(connection, job) is not None:
            return
        document = None if document_id is None else await document_for_job(connection, document_id)
        if document is None:
            raise PermanentError("document_gone", "the document to link is gone")
        if document.mem_iri is not None:
            raise PermanentError("not_interpretable", "an import from MEM-Schule is not interpreted")
        plan = await plan_of(connection, document.id, link_asker(context))
    # holding no connection: it may take a child process
    plan = replace(plan, occupations=await occupations_due(context.pool, context.settings, document))
    if await _something_to_do(context, document.id, plan):
        await _link(context, job, document, plan)
    async with context.pool.connection() as connection:
        await enqueue_next(connection, context.settings, job, document.id, LINK_KIND)


def link_asker(context: JobContext) -> Asker | None:
    """What the worker would ask with; None where it has no language model - a run that needs one says so."""
    return None if context.llm is None else asker_for(context.llm, n1_link.PROMPT_VERSION)


async def plan_of(connection: psycopg.AsyncConnection, document_id: UUID, asker: Asker | None) -> LinkPlan:
    entries, nameless = entries_of(await unlinked(connection, document_id))
    named = await named_by(connection, document_id, [entry.label_key for entry in entries])
    noted = set() if asker is None else await held_entries(connection, document_id, asker)
    open_ones = [entry for entry in entries if named[entry.label_key].open]
    return LinkPlan(
        known=[entry for entry in entries if named[entry.label_key].concept is not None],
        to_ask=[entry for entry in open_ones if entry.hash not in noted],
        rejected=sum(bool(named[entry.label_key].rejected) for entry in entries),
        held=sum(entry.hash in noted for entry in open_ones),
        nameless=nameless,
        competencies=(await to_express(connection, document_id)).anything,
        areas=await areas_due(connection, document_id),
    )


async def _something_to_do(context: JobContext, document_id: UUID, plan: LinkPlan) -> bool:
    """Whether a run would do anything: not where every text left is too long to be asked - unless no run had
    an answer yet, and the window is set too small, as the run then tells."""
    if plan.known or plan.competencies or plan.areas.anything or plan.occupations.anything:
        return True
    asker = link_asker(context)
    if not plan.to_ask or context.llm is None or asker is None:
        return bool(plan.to_ask)
    batches, _ = await asyncio.to_thread(batches_of, plan.to_ask, context.llm)
    if batches:
        return True
    async with context.pool.connection() as connection:
        return not await was_answered(connection, document_id, asker, part="link")


async def _link(context: JobContext, job: Job, document: Document, plan: LinkPlan) -> None:
    asker = link_asker(context)
    async with context.pool.connection() as connection:
        release = await current_release(connection)
        async with connection.transaction():
            await hold_lease(connection, job)  # an attempt that lost it starts no run that would never end
            model, prompt = (asker.model, asker.prompt_version) if asker is not None else (None, None)
            run_id = await start_run(
                connection,
                RunStart(document.id, job.id, job.attempts, "N1", model, prompt, None, release),
            )
            await begin_notes(connection, run_id, part="link")
        await report_step(connection, job, done=0, total=plan.entries)
    writer = LinkWriter(context, job, document.id, run_id, asker, total=plan.entries)
    await ended(context, run_id, "N1", _run(document, plan, writer))


async def _run(document: Document, plan: LinkPlan, writer: LinkWriter) -> dict[str, object]:
    writer.skipped(rejected=plan.rejected, held=plan.held, nameless=plan.nameless)
    await writer.areas(plan.areas)
    await writer.occupations(plan.occupations)
    to_ask = [*plan.to_ask, *await writer.known(plan.known)]
    requests, refused = None, None
    try:
        requests = await _ask_all(document, to_ask, writer) if to_ask else None
    except PermanentError as error:  # no model: raised once the competencies are made, which cost nothing
        refused = error
    await writer.competencies()
    if refused is not None:
        raise refused
    if requests is not None:
        requests.end()
    return await writer.finish(asked=len(to_ask) - writer.spared)


async def _ask_all(
    document: Document, to_ask: Sequence[LinkEntry], writer: LinkWriter
) -> Requests[LinkEntry]:
    """Ask for the entries, batch after batch, and write what is answered; the requests, and what stopped
    them."""
    context = writer.context
    model, model_name = model_of(context)
    assert context.llm is not None  # noqa: S101 - it has its model (model_of)
    keeper = RawResponses(context.storage.sync, writer.run_id, "n1")
    asking = Asking(context, writer.job, document, writer.run_id, model, model_name, keeper)
    requests: Requests[LinkEntry] = Requests(asking, PURPOSE)
    # the tokenizer over every text: beside the event loop
    batches, too_long = await asyncio.to_thread(batches_of, to_ask, context.llm)
    writer.skipped(too_long=too_long)
    if not batches and not await writer.answered_before():  # the window is set too small, it seems
        requests.broken = PermanentError(
            "prefix_too_long", f"none of {too_long} texts fits the model's window"
        )
        return requests
    settings, llm = context.settings, context.llm
    try:
        await watch_requests(
            context, writer.job, document.owner_id,
            lambda: link_requests(
                context.pool.connection, batches, document.id, version_of(settings), llm, model,
                settings.ontology_dir, purpose=PURPOSE,
            ),
        )  # fmt: skip
    except PermanentError as over:  # raised once the competencies are made, which cost nothing
        requests.broken = over
        return requests
    stage = asking.agent(n1_link.SCHEMA, n1_link.SCHEMA_NAME, n1_link.INSTRUCTIONS)

    async def ask(batch: Sequence[LinkEntry]) -> Failure | None:
        return await _ask(batch, requests, stage, writer)

    for batch in batches:
        if requests.stopped:
            break
        if still := await writer.still_open(batch):
            await ask_in_halves(still, ask, requests.in_vain, writer.still_open)
    if requests.to_settle:
        await writer.settle(requests.in_vain)
    return requests


async def _ask(
    batch: Sequence[LinkEntry], requests: Requests[LinkEntry], stage: StageAgent, writer: LinkWriter
) -> Failure | None:
    """Ask for the batch and write what is answered; how it failed where asking for less may help."""
    context = writer.context
    if requests.stopped or context.llm is None:
        return None
    async with context.pool.connection() as connection:
        version = version_of(context.settings)
        candidates = await candidates_of(connection, batch, writer.document_id, version)
    items, task = await asyncio.to_thread(question_of, batch, candidates, context.llm)
    answer = await requests.answer(stage, task)
    if answer is None or isinstance(answer, str):
        return answer
    await writer.answered(batch, items, read_choices(answer, items), requests.in_vain.answer())
    return None
