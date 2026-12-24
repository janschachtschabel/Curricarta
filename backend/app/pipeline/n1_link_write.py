"""What interpret.link writes (app/pipeline/n1_link.py; plan M3b E5), and the tally of its run. Each write is
one transaction: the attempt's lease on the job's row, the tree's lock, then the concepts' - never the job's
row after that, so progress is told behind it. Under the locks everything is looked at again: whether a text
still reads as it was read and waits for a link, and where a concept leads by now."""

from collections import Counter
from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import batched
from types import MappingProxyType
from typing import Final
from uuid import UUID

import psycopg

from app.db.anchors import CV
from app.db.area_work import AreasDue
from app.db.candidates import Candidate
from app.db.concept_links import NewLink, add_links
from app.db.concepts import End, NewConcept, led_to, lock_concepts
from app.db.decompose_notes import Asker, note, was_answered
from app.db.decompositions import MODEL
from app.db.link_choice import RULE, Named, express, named_by, propose_content, to_express
from app.db.link_work import Unlinked, drop_outdated, unlinked
from app.db.nodes import lock_tree
from app.db.runs import finish_run
from app.domain.interpretation import link_confidence
from app.domain.wording import folded
from app.jobs.context import JobContext
from app.jobs.queue import Job, hold_lease
from app.pipeline.in_vain import Failure, InVain
from app.pipeline.interpretation import report_step
from app.pipeline.n1_areas import link_areas
from app.pipeline.n1_link_batches import LinkEntry
from app.pipeline.n1_link_read import Choice, ReadChoices
from app.pipeline.n1_occupation import OccupationsDue, link_occupations
from app.pipeline.prompts.n1_link import LinkItem
from app.vocab.lookup import notations_of

LABEL_RULE: Final = "n1.label"
KEPT_AT_ONCE: Final = 100  # by the rules: every other writer of concepts waits meanwhile
_KINDS: Final = (
    "known", "linked", "none", "rejected", "cut", "unformed", "unanswered", "held", "too_long", "nameless",
)  # fmt: skip


@dataclass
class LinkWriter:
    context: JobContext
    job: Job
    document_id: UUID
    run_id: UUID
    asker: Asker | None
    total: int  # texts
    done: int = 0
    made: int = 0  # links to contents
    expressed: int = 0  # links to competencies
    placed: int = 0  # links to areas
    trained: int = 0  # links to occupations
    trained_open: int = 0  # specifications that name two occupations
    spared: int = 0  # texts settled before they were asked about
    counts: Counter[str] = field(default_factory=Counter)
    dropped: Counter[str] = field(default_factory=Counter)

    def skipped(self, **counts: int) -> None:
        """Texts nothing is written for: all but the nameless and the too long are done with."""
        self.counts.update(counts)
        self.done += counts.get("rejected", 0) + counts.get("held", 0)

    async def areas(self, due: AreasDue) -> None:
        """Link the nodes whose title names an area."""
        self.placed = await link_areas(self._writing, self.document_id, self.run_id, due)

    async def occupations(self, found: OccupationsDue) -> None:
        """Link the specifications that name an occupation."""
        self.trained_open = found.open
        self.trained = await link_occupations(self._writing, self.document_id, self.run_id, found)

    async def known(self, entries: Sequence[LinkEntry]) -> list[LinkEntry]:
        """Link each entry to the concept its label names; those whose label names none, or no one alone, by
        now."""
        no_more = []
        for some in batched(entries, KEPT_AT_ONCE, strict=False):
            async with self._writing() as connection:
                named = await named_by(connection, self.document_id, [entry.label_key for entry in some])
                due = await self._due(connection, some)
                links = []
                counts, dropped = Counter[str](), Counter[str]()
                for entry in some:
                    name = named[entry.label_key]
                    if not due[entry.label_key]:
                        dropped["changed"] += 1
                    elif name.concept is not None:
                        links += [self._by_label(each, name.concept) for each in due[entry.label_key]]
                        counts["known"] += 1
                    elif name.rejected:
                        counts["rejected"] += 1
                    else:
                        no_more.append(entry)
                made = await self._link(connection, links)
            await self._tell(made, counts, dropped, done=counts.total() + dropped.total())
        return no_more

    async def still_open(self, batch: Sequence[LinkEntry]) -> Sequence[LinkEntry]:
        """Those of ``batch`` still to be asked about: one whose label names a concept by now is linked to it,
        one settled meanwhile is counted."""
        async with self.context.pool.connection() as connection:
            named = await named_by(connection, self.document_id, [entry.label_key for entry in batch])
            due = await self._due(connection, batch)
        if all(named[entry.label_key].open and due[entry.label_key] for entry in batch):
            return batch
        still = await self.known(batch)
        self.spared += len(batch) - len(still)
        return still

    async def answered(
        self,
        batch: Sequence[LinkEntry],
        items: Sequence[LinkItem],
        read: ReadChoices,
        held: Sequence[tuple[Failure, LinkEntry]],
    ) -> None:
        """Write what was read of the answer about ``batch``, asked as ``items``, and note those ``held``."""
        counts, dropped = Counter(unanswered=len(read.unanswered)), Counter(read.dropped)
        async with self._writing() as connection:
            granularities = await notations_of(connection, CV + "ContentGranularities")
            due = await self._due(connection, batch)
            offered = [each.candidate for choices in read.made.values() for each in choices]
            ends = await led_to(connection, {each.concept_id for each in offered if each is not None})
            links: list[NewLink] = []
            nothing: dict[LinkEntry, set[UUID]] = {}
            for entry, item in zip(batch, items, strict=True):
                if (choices := read.made.get(item.key)) is None:
                    continue  # left out
                if not (holders := due[entry.label_key]):
                    dropped["changed"] += 1
                    continue
                there = [
                    each for each in choices if each.candidate is None or each.candidate.concept_id in ends
                ]
                if choices and not there:  # taken away since it was offered: to be asked again
                    counts["unanswered"] += 1
                    dropped["candidate_gone"] += len(choices)
                    continue
                dropped["candidate_gone"] += len(choices) - len(there)
                named = [
                    (choice, await self._concept(connection, choice, ends, granularities)) for choice in there
                ]
                chosen = [(choice, name.concept) for choice, name in named if name.concept is not None]
                links += [
                    self._chosen(each, choice, concept) for choice, concept in chosen for each in holders
                ]
                if not chosen:
                    nothing[entry] = {concept for _, name in named for concept in name.rejected}
                    await drop_outdated(connection, self.document_id, [each.holder for each in holders])
                counts["linked" if chosen else "rejected" if choices else "none"] += 1
            made = await self._link(connection, links)
            await self._note(connection, held, answered=True, nothing=nothing)
        await self._tell(made, counts + _by_kind(held), +dropped, done=len(batch) + len(held))

    async def settle(self, in_vain: InVain[LinkEntry]) -> None:
        """Note what failed alone after the last answer, where the fault is the texts'."""
        async with self._writing() as connection:
            held = in_vain.end(answered=await self._answered(connection))
            await self._note(connection, held)
        self.counts += _by_kind(held)

    async def answered_before(self) -> bool:
        async with self.context.pool.connection() as connection:
            return await self._answered(connection)

    async def competencies(self) -> None:
        """Link the decompositions that say a competency of a content they are linked to."""
        async with self.context.pool.connection() as connection:
            found = await to_express(connection, self.document_id)
        for some in batched(found.decompositions, KEPT_AT_ONCE, strict=False):
            async with self._writing() as connection:
                made, left = await express(connection, self.document_id, self.run_id, some)
            self.expressed += made
            self.dropped += left

    async def finish(self, *, asked: int) -> dict[str, object]:
        """End the run as done; its result."""
        result: dict[str, object] = {
            "asked": asked,
            "made": self.made,
            "competencies": self.expressed,
            "areas": self.placed,
            "occupations": self.trained,
            "occupations_open": self.trained_open,
            "dropped": self.dropped.total(),
            "reasons": dict(self.dropped),
            "counts": {kind: self.counts[kind] for kind in _KINDS},
        }
        async with self.context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, self.job)
            await finish_run(connection, self.run_id, "done", result)
        return result

    @asynccontextmanager
    async def _writing(self) -> AsyncIterator[psycopg.AsyncConnection]:
        async with self.context.pool.connection() as connection, connection.transaction():
            await hold_lease(connection, self.job)
            await lock_tree(connection, self.document_id)
            await lock_concepts(connection)
            yield connection

    async def _due(
        self, connection: psycopg.AsyncConnection, entries: Sequence[LinkEntry]
    ) -> dict[str, list[Unlinked]]:
        """By the entries' keys, those that say them still and wait for a link."""
        ids = [each.holder.id for entry in entries for each in entry.said_by]
        now = {
            (each.holder, each.text_hash) for each in await unlinked(connection, self.document_id, only=ids)
        }
        return {
            entry.label_key: [each for each in entry.said_by if (each.holder, each.text_hash) in now]
            for entry in entries
        }

    async def _concept(
        self,
        connection: psycopg.AsyncConnection,
        choice: Choice,
        ends: Mapping[UUID, End],
        granularities: Mapping[str, str],
    ) -> Named:
        """The concept chosen, as it leads by now, or the new label's; or the one the editors rejected."""
        if choice.candidate is not None:
            end = ends[choice.candidate.concept_id]
            return Named(rejected=frozenset({end.id})) if end.rejected else Named(end.id)
        assert choice.label is not None  # noqa: S101 - a choice has the one or the other (read_choices)
        new = NewConcept(
            "content", choice.label, origin=MODEL, method=CV + "meth_llmChoice",
            granularity=None if choice.granularity is None else granularities[choice.granularity],
            confidence=link_confidence(None, 0), run_id=self.run_id,
        )  # fmt: skip
        broader = None if choice.broader is None else choice.broader.concept_id
        return await propose_content(connection, self.document_id, new, broader)

    def _by_label(self, said: Unlinked, concept: UUID) -> NewLink:
        return NewLink(
            said.holder, "mentions", concept, said.text_hash, origin=RULE, rule_id=LABEL_RULE,
            method=CV + "meth_lookup", mention_text=said.text, run_id=self.run_id,
            confidence=link_confidence(1, 2),  # as sure as the search is of any
        )  # fmt: skip

    def _chosen(self, said: Unlinked, choice: Choice, concept: UUID) -> NewLink:
        # another text of the entry may differ in its article or its case: then all of it
        mention = choice.mention if folded(choice.mention) in folded(said.text) else said.text
        return NewLink(
            said.holder, "mentions", concept, said.text_hash, origin=MODEL, method=CV + "meth_llmChoice",
            mention_text=mention, confidence=_confidence(choice.candidate), candidate_rank=choice.rank,
            run_id=self.run_id,
        )  # fmt: skip

    async def _link(self, connection: psycopg.AsyncConnection, links: Sequence[NewLink]) -> int:
        await drop_outdated(connection, self.document_id, {link.holder for link in links})
        return await add_links(connection, self.document_id, links)

    async def _note(
        self,
        connection: psycopg.AsyncConnection,
        held: Sequence[tuple[Failure, LinkEntry]],
        *,
        answered: bool = False,
        nothing: Mapping[LinkEntry, Collection[UUID]] = MappingProxyType({}),
    ) -> None:
        """Note the entries ``held``, and those that name ``nothing``, each with the rejected it led to."""
        assert self.asker is not None  # noqa: S101 - it asked
        await note(
            connection,
            self.run_id,
            answered=answered,
            empty=[
                {"entry": entry.hash} | ({"rejected": sorted(map(str, ids))} if ids else {})
                for entry, ids in nothing.items()
            ],
            cut=[{"entry": entry.hash, "cap": self.asker.cap} for kind, entry in held if kind == "cut"],
            unformed=[{"entry": entry.hash} for kind, entry in held if kind == "unformed"],
        )

    async def _answered(self, connection: psycopg.AsyncConnection) -> bool:
        assert self.asker is not None  # noqa: S101 - it asks
        return await was_answered(connection, self.document_id, self.asker, part="link")

    async def _tell(self, made: int, counts: Counter[str], dropped: Counter[str], *, done: int) -> None:
        """Add what a transaction wrote to the tally, once it is committed, and say how far the job is."""
        self.made += made
        self.counts += counts
        self.dropped += dropped
        self.done += done
        async with self.context.pool.connection() as connection:
            await report_step(connection, self.job, done=self.done, total=self.total)


def _by_kind(held: Sequence[tuple[Failure, LinkEntry]]) -> Counter[str]:
    return Counter(kind for kind, _ in held)


def _confidence(candidate: Candidate | None) -> Decimal:
    if candidate is None:
        return link_confidence(None, 0)
    ranks = list(candidate.ranks.values())
    return link_confidence(min(ranks), ranks.count(min(ranks)))
