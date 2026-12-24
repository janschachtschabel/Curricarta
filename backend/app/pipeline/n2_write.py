"""What align.choose writes (app/pipeline/n2_choose.py; plan M3c C4), and the tally of its run. Each write is
one transaction: the attempt's lease on the job's row, then the concepts' lock - never the job's row after
that, so progress is told behind it. Under the lock everything is looked at again:

- A concept renamed or merged since it was asked about, or whose case an editor closed or settled by an entry,
  keeps no choice (``changed``).
- Neither does an entry rejected meanwhile, or gone from the active release; the case stays to be asked, with
  the candidates there are then (``candidate_gone``).
- What the model proposed before, by another question, and nobody has seen goes where it names another entry
  now, the same in another relation, or none.
- Where what Wikidata says of a concept is another by this, its GND is due again (``gnd_due_again``).
"""

from collections import Counter
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

import psycopg

from app.db.alignment_lookup import DueSource, gnd_due_again
from app.db.alignment_open import OpenCase, note_asked, open_cases, was_answered
from app.db.alignments import (
    AlignmentRow,
    NewAlignment,
    add_alignments,
    alignments_of,
    drop_unwanted,
    end_alignment_run,
)
from app.db.anchors import CV
from app.db.authority_search import Found, of_ids
from app.db.concepts import lock_concepts
from app.db.decompose_notes import Asker
from app.db.decompositions import MODEL
from app.domain.alignment import target_iri
from app.domain.interpretation import link_confidence
from app.jobs.context import JobContext
from app.jobs.queue import Job, hold_lease
from app.pipeline.in_vain import Failure, InVain
from app.pipeline.n2_batches import CHOSEN_IN, Offered, offers_of
from app.pipeline.n2_read import Choice, ReadChoices
from app.pipeline.progress import report
from app.pipeline.prompts.n2 import ChoiceItem
from app.vocab.lookup import notations_of

_KINDS: Final = (
    "chosen", "none", "changed", "candidate_gone", "no_candidate", "too_long", "cut", "unformed",
    "unanswered",
)  # fmt: skip


@dataclass
class ChoiceWriter:
    context: JobContext
    job: Job
    run_id: UUID
    asker: Asker
    total: int  # cases
    counts: Counter[str] = field(default_factory=Counter)
    dropped: Counter[str] = field(default_factory=Counter)
    left_out: list[OpenCase] = field(default_factory=list)  # by an answer: to be asked once more
    seen: bool = False  # an answer in form, whatever became of its cases

    async def offered(self, batch: Sequence[OpenCase]) -> list[Offered]:
        """Those of ``batch`` still to be asked about, with their candidates; the others are counted."""
        async with self.context.pool.connection() as connection:
            offers = await offers_of(connection, self.asker, batch)
        await self._tell(Counter(changed=offers.changed, no_candidate=offers.no_candidate))
        return offers.offered

    async def answered(
        self,
        batch: Sequence[Offered],
        items: Sequence[ChoiceItem],
        read: ReadChoices,
        held: Sequence[tuple[Failure, Offered]],
        *,
        again: bool,
    ) -> None:
        """Write what was read of the answer about ``batch``, asked as ``items``, and note those ``held``.
        What it left out waits to be asked once more; ``again`` says that it was, and then it is noted too."""
        self.seen = True
        system = batch[0].case.system
        counts: Counter[str] = Counter()
        left_out: list[OpenCase] = []
        async with self._writing() as connection:
            cases = await open_cases(connection, system, self.asker, [each.case.source.id for each in batch])
            still = {case.source.id: case for case in cases}
            named = {each.candidate.id for each in read.made.values() if each is not None}
            there = await of_ids(connection, system, named)
            relations = await notations_of(connection, CV + "AlignmentRelations")
            asked: list[DueSource] = []
            wanted: dict[UUID, str | None] = {}
            new: list[NewAlignment] = []
            for offered, item in zip(batch, items, strict=True):
                source = offered.case.source
                case = still.get(source.id)
                if case is None or case.source.source_hash != source.source_hash:
                    counts["changed"] += 1
                    continue
                if item.key not in read.made:
                    if again:
                        counts["unanswered"] += 1
                        asked.append(source)
                    else:
                        left_out.append(case)
                    continue
                choice = read.made[item.key]
                if choice is None:
                    counts["none"] += 1
                    wanted[source.id] = None
                else:
                    iri = target_iri(system, choice.candidate.id)
                    entry = there.get(choice.candidate.id)
                    if entry is None or iri in case.refused:
                        counts["candidate_gone"] += 1
                        continue
                    counts["chosen"] += 1
                    wanted[source.id] = iri
                    new.append(self._proposal(case, choice, entry, iri, relations[choice.relation]))
                asked.append(source)
            relation_of = {each.source_id: each.relation for each in new}
            await drop_unwanted(connection, system, wanted, origin=MODEL, relations=relation_of)
            await add_alignments(connection, new)
            await note_asked(connection, system, self.asker, asked)
            await self._hold(connection, held)
            if system == "wikidata":
                now = await alignments_of(connection, wanted)
                await gnd_due_again(
                    connection, [each for each in wanted if _items(now[each]) != _items(still[each].standing)]
                )
        self.left_out += left_out
        self.dropped += read.dropped
        await self._tell(counts + _by_kind(held))

    async def answered_before(self) -> bool:
        """Whether the model answered this question in form in a run before."""
        async with self.context.pool.connection() as connection:
            return await was_answered(connection, self.asker)

    async def settle(self, in_vain: InVain[Offered]) -> None:
        """Note what failed alone after the last answer, where the fault is the cases' own."""
        async with self._writing() as connection:
            held = in_vain.end(answered=self.seen or await was_answered(connection, self.asker))
            await self._hold(connection, held)
        await self._tell(_by_kind(held))

    async def finish(self) -> dict[str, object]:
        """End the run as done; its result."""
        result: dict[str, object] = {
            "cases": self.total,
            "counts": {kind: self.counts[kind] for kind in _KINDS},
            "dropped": self.dropped.total(),
            "reasons": dict(self.dropped),
        }
        async with self.context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, self.job)
            await end_alignment_run(connection, self.run_id, "done", result)
        return result

    @asynccontextmanager
    async def _writing(self) -> AsyncIterator[psycopg.AsyncConnection]:
        async with self.context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, self.job)
            await lock_concepts(connection)
            yield connection

    def _proposal(
        self, case: OpenCase, choice: Choice, entry: Found, iri: str, relation: str
    ) -> NewAlignment:
        """Of the ``entry`` as the active release has it now."""
        return NewAlignment(
            source_id=case.source.id, system=case.system, target_iri=iri, target_label=entry.label,
            target_version=entry.version, relation=relation, origin=MODEL, method=CV + "meth_llmChoice",
            rule_id=None, confidence=link_confidence(choice.rank, 1), candidate_rank=choice.rank,
            source_hash=case.source.source_hash, run_id=self.run_id,
        )  # fmt: skip

    async def _hold(
        self, connection: psycopg.AsyncConnection, held: Sequence[tuple[Failure, Offered]]
    ) -> None:
        for system in CHOSEN_IN:
            sources = [each.case.source for _, each in held if each.case.system == system]
            await note_asked(connection, system, self.asker, sources)

    async def _tell(self, counts: Counter[str]) -> None:
        """Add what was settled to the tally, once it is committed, and say how far the job is."""
        self.counts += counts
        job, done = self.job, self.counts.total()
        async with self.context.pool.connection() as connection:
            await report(connection, job, "align_choose", done=done, total=self.total)


def _items(rows: Sequence[AlignmentRow]) -> set[tuple[str, str, str]]:
    """What of Wikidata the GND goes by (app/pipeline/alignment.py)."""
    return {(row.target_iri, row.review_status, row.source_hash) for row in rows if row.system == "wikidata"}


def _by_kind(held: Sequence[tuple[Failure, Offered]]) -> Counter[str]:
    return Counter(kind for kind, _ in held)
