"""N2, the alignment of the confirmed concepts to authority data (plan M3c): its job kinds, and ``align.run``,
which looks every concept that is due up by rule (app/pipeline/n2_rules.py) and writes proposals. No model is
asked and no net: the data are the releases loaded into the database (app/db/authority.py).

Either kind is a run over the whole instance, in the lane of the account that starts it (``account_lane``),
and both are made with the unique key ``ALIGNMENT_KEY``: rule and model never run side by side.

Wikidata comes first, as the GND's record follows the item, then the GND, then ESCO. A batch is read without
a lock and written in one short transaction: the attempt's lease on the job's row, then ``lock_concepts``,
and never the job's row after that - progress is told behind it. Under the lock everything is looked at again:

- A concept renamed, merged or given another alternative since it was read gets nothing and stays due
  (``changed``), as does one whose item was decided on while its record was looked up.
- Where Wikidata is loaded, the GND waits for its word on the present label in the present release: a
  concept that is due there gets no record (``changed``). The next run asks Wikidata first, so this ends.
- What a person decided stays: a rejected entry is not proposed again, and beside one confirmed as the same
  thing (``_SAME_THING``) the rule proposes no other (``kept``). It is noted as looked up all the same, and
  this relies on whoever takes a confirmation away to delete the concept's look-up row of that system: else
  nothing is proposed before the next label or release.
- What a rule proposed before and nobody has seen goes where the rule says another thing now, or nothing, and
  where another entry is confirmed as the same thing.
- Where this look-up in Wikidata changes the outcome or the items, the GND is due again (``gnd_due_again``).
  A merge brings items beside any look-up: neither it nor a new release of Wikidata that says the same makes
  the target's GND due, but another label, a new release of the GND or a decision on an item does.

Every other concept read is noted as looked up, with ``none`` too, or it were due for ever. So an attempt
after one that broke, or a run after one cancelled, goes on behind the last batch written; its counts are its
own.

The active release is read anew before each batch. One swapped in during a run is read from the next batch on;
what was looked up before is due again and is the next run's, as is a batch that was being read. A source
loaded for the first time during a run is read if its turn is still to come. Who confirms a concept meanwhile
may have to wait for the next run too.

A run's result has counts alone, one a concept and system: ``linked``, ``open``, ``none``, ``kept`` and
``changed``; and ``not_loaded``, the systems without a release. With none of the three loaded the job fails as
``authority_not_loaded`` and leaves no run.
"""

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

import psycopg

from app.db.alignment_lookup import (
    DueSource,
    Outcome,
    due_sources,
    gnd_due_again,
    note_lookups,
    outcomes_of,
    still_due,
)
from app.db.alignments import (
    AlignmentRow,
    NewAlignment,
    add_alignments,
    alignments_of,
    drop_unwanted,
    end_alignment_run,
    start_alignment_run,
)
from app.db.anchors import CV
from app.db.authority import active_release
from app.db.authority_search import Found, of_items, skills_like, titled
from app.db.concept_standing import CONFIRMED
from app.db.concepts import lock_concepts
from app.db.decompositions import PROPOSED, REJECTED
from app.db.link_choice import RULE
from app.domain.alignment import PROPOSED_RELATION, System, target_iri
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.pipeline.interpretation import unlocked
from app.pipeline.n2_rules import Decision, decide_record, decide_skill, decide_title, keys_of
from app.pipeline.progress import report

ALIGN_KIND: Final = "align.run"
CHOOSE_KIND: Final = "align.choose"
ALIGNMENT_KEY: Final = "alignment"  # one of both at a time, over the whole instance

SYSTEMS: Final[tuple[System, ...]] = ("wikidata", "gnd", "esco")
BATCH: Final = 200  # whoever writes a concept waits while one is written
_COUNTS: Final = ("linked", "open", "none", "kept", "changed", "not_loaded")
# Whose item is the concept itself: the record of a broader or related one is of another thing
_SAME_THING: Final = (CV + "rel_exactMatch", PROPOSED_RELATION)


@dataclass(frozen=True)
class _Item:
    """What Wikidata says of a concept, as the GND goes by it: the ``items`` it is linked to by QID, each with
    whether that is confirmed, those ``refused``, and what the last look-up came to."""

    items: Mapping[str, bool]
    refused: frozenset[str]
    outcome: Outcome | None  # None where it was never looked up

    @property
    def has_title(self) -> bool:
        return self.outcome in ("linked", "open")


@dataclass(frozen=True)
class _Read:
    source: DueSource
    item: _Item
    decision: Decision


async def align_concepts(context: JobContext, job: Job) -> None:
    """The handler of align.run."""
    unlocked(context.settings)
    async with context.pool.connection() as connection:
        if not [each for each in SYSTEMS if await active_release(connection, each) is not None]:
            raise PermanentError("authority_not_loaded", "no release of Wikidata, the GND or ESCO is loaded")
        async with connection.transaction():
            await hold_lease(connection, job)  # an attempt that lost it starts no run
            run_id = await start_alignment_run(connection, job, None, None)
    aligner = _Aligner(context, job, run_id)
    try:
        for system in SYSTEMS:
            await aligner.align(system)
        await aligner.finish()
    except Exception as error:  # a cancelled one stays without an outcome (migration alignment)
        async with context.pool.connection() as connection:
            await end_alignment_run(connection, run_id, "failed", {"failure": type(error).__name__})
        raise


@dataclass
class _Aligner:
    context: JobContext
    job: Job
    run_id: UUID
    done: int = 0
    counts: Counter[str] = field(default_factory=Counter)

    async def align(self, system: System) -> None:
        """Look up what is due in ``system``, a batch at a time, in the order of the ids: what stays due is
        passed by, so the run ends whatever changes meanwhile."""
        job, after = self.job, None
        while True:
            async with self.context.pool.connection() as connection:
                # before anything is searched (note_lookups)
                release = await active_release(connection, system)
                if release is None:
                    self.counts["not_loaded"] += 1
                    return
                due = await due_sources(connection, system, release.id, after=after, limit=BATCH)
                read = await _read(connection, system, due) if due else []
            if not read:
                return
            self.counts += await self._write(system, release.id, read)
            self.done += len(read)
            after = read[-1].source.id
            async with self.context.pool.connection() as connection:
                await report(connection, job, "align_concepts", done=self.done)

    async def finish(self) -> None:
        async with self.context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, self.job)
            result = {each: self.counts[each] for each in _COUNTS}
            await end_alignment_run(connection, self.run_id, "done", result)

    async def _write(self, system: System, release_id: UUID, read: Sequence[_Read]) -> Counter[str]:
        """Write what was decided and still holds; the concepts by what became of them."""
        counts: Counter[str] = Counter()
        async with self.context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, self.job)
            await lock_concepts(connection)
            due = await still_due(connection, system, release_id, [each.source.id for each in read])
            standing = await alignments_of(connection, [source.id for source in due])
            items = await _items(connection, due, standing)
            waiting = (
                await _unsettled(connection, [source.id for source in due]) if system == "gnd" else set()
            )
            looked: list[tuple[DueSource, Outcome]] = []
            wanted: dict[UUID, str | None] = {}
            new = []
            for each in read:
                source, decision = each.source, each.decision
                if (
                    source not in due
                    or source in waiting
                    or (system == "gnd" and items[source.id] != each.item)
                ):
                    counts["changed"] += 1
                    continue
                target = None if decision.target is None else target_iri(system, decision.target.id)
                looked.append((source, decision.outcome))
                of_system = [row for row in standing[source.id] if row.system == system]
                same = {row.target_iri for row in of_system if _confirmed_same(row)}
                wanted[source.id] = None if same - {target} else target
                if same or any(
                    row.target_iri == target and row.review_status != PROPOSED for row in of_system
                ):
                    counts["kept"] += 1
                    continue
                counts[decision.outcome] += 1
                if decision.target is not None:
                    new.append(self._proposal(source, system, decision, decision.target))
            await drop_unwanted(connection, system, wanted)
            await add_alignments(connection, new)
            await note_lookups(connection, system, release_id, looked)
            if system == "wikidata":
                sources = [source for source, _ in looked]
                now = await _items(connection, sources, await alignments_of(connection, wanted))
                await gnd_due_again(connection, [each for each in now if now[each] != items[each]])
        return counts

    def _proposal(self, source: DueSource, system: System, decision: Decision, target: Found) -> NewAlignment:
        assert decision.method is not None  # noqa: S101 - what is linked has its rule and method
        return NewAlignment(
            source_id=source.id, system=system, target_iri=target_iri(system, target.id),
            target_label=target.label, target_version=target.version, relation=PROPOSED_RELATION,
            origin=RULE, method=decision.method, rule_id=decision.rule_id, confidence=decision.confidence,
            candidate_rank=None, source_hash=source.source_hash, run_id=self.run_id,
        )  # fmt: skip


async def _read(connection: psycopg.AsyncConnection, system: System, due: Sequence[DueSource]) -> list[_Read]:
    """What the rules say of each concept, and what of Wikidata they went by."""
    items = await _items(connection, due, await alignments_of(connection, [each.id for each in due]))
    keys = {source.id: keys_of(source) for source in due}
    found = await titled(connection, system, {key for some in keys.values() for key in some})
    mine = {source.id: {key: found[key] for key in keys[source.id]} for source in due}
    decided: dict[UUID, Decision]
    if system == "wikidata":
        decided = {source.id: decide_title(source, mine[source.id]) for source in due}
    elif system == "gnd":
        records = await of_items(connection, {qid for item in items.values() for qid in item.items})
        decided = {
            source.id: decide_record(
                source, item.items, _flat(records[qid] for qid in item.items),
                _flat(mine[source.id].values()), refused=item.refused, has_title=item.has_title,
            )
            for source in due for item in [items[source.id]]
        }  # fmt: skip
    else:
        decided = await _skills(connection, due, {each: _flat(some.values()) for each, some in mine.items()})
    return [_Read(source, items[source.id], decided[source.id]) for source in due]


async def _skills(
    connection: psycopg.AsyncConnection, due: Sequence[DueSource], named: Mapping[UUID, Sequence[Found]]
) -> dict[UUID, Decision]:
    """By name first: the search by words is dear, and says no more than whether there is any candidate."""
    decided = {source.id: decide_skill(source, named[source.id], ()) for source in due}
    nameless = [source for source in due if decided[source.id].outcome == "none"]
    alike = await skills_like(connection, [source.label for source in nameless], limit=1)
    return decided | {
        source.id: decide_skill(source, (), like) for source, like in zip(nameless, alike, strict=True)
    }


async def _items(
    connection: psycopg.AsyncConnection, sources: Collection[DueSource],
    standing: Mapping[UUID, Sequence[AlignmentRow]],
) -> dict[UUID, _Item]:  # fmt: skip
    """What Wikidata says of each source, by its alignments ``standing``: the items confirmed, and only where
    none is, those proposed that were read from the label the source has."""
    outcomes = await outcomes_of(connection, "wikidata", [source.id for source in sources])
    said = {}
    for source in sources:
        items, refused = {}, set()
        for row in standing[source.id]:
            if row.system != "wikidata":
                continue
            qid = row.target_iri.removeprefix(target_iri("wikidata", ""))
            if row.review_status == REJECTED:
                refused.add(qid)
            elif _confirmed_same(row):
                items[qid] = True
            elif (
                row.review_status == PROPOSED
                and row.relation in _SAME_THING
                and row.source_hash == source.source_hash
            ):
                items[qid] = False
        if any(items.values()):
            items = {qid: True for qid, confirmed in items.items() if confirmed}
        said[source.id] = _Item(items, frozenset(refused), outcomes.get(source.id))
    return said


async def _unsettled(connection: psycopg.AsyncConnection, ids: Collection[UUID]) -> set[DueSource]:
    """Those of ``ids`` that are due in Wikidata; none where that is not loaded."""
    release = await active_release(connection, "wikidata")
    return set() if release is None else await still_due(connection, "wikidata", release.id, ids)


def _confirmed_same(row: AlignmentRow) -> bool:
    """Whether a person confirmed that the entry is the concept itself."""
    return row.review_status == CONFIRMED and row.relation in _SAME_THING


def _flat(found: Iterable[Sequence[Found]]) -> list[Found]:
    return [each for some in found for each in some]
