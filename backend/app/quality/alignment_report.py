"""``python -m app.quality.alignment_report``: how well the alignments of confirmed concepts to Wikidata, the
GND and ESCO held before the editors (plan M3c G1), as counts alone.

- ``precision``: of the proposals of each rule, or of the model by its method, the share the editors confirmed
  among those they confirmed or rejected. One confirmed with another relation is a hit and told beside
  (``changed``).
- ``recall@k``: the share of the entries set by hand that the search has among its first k: for ESCO
  ``skills_like`` by the concept's label, else ``titled`` by all its names, in their order. Those the active
  release does not know any more, or where none is loaded, cannot be found and are told apart (``gone``), as
  are those of concepts whose label is not German, which no run searches for (``not searched``).
- ``coverage``: the confirmed concepts a system is for, each once: ``linked`` by a confirmed alignment, else
  ``open`` - a proposal waits, or a look-up left a case open -, else ``without``.

An alignment is read as the editors see it (app/db/alignments.py, ``alignments_of``): a merged concept is the
one it was merged into, and an entry both have counts once. A rate of no case is a dash.

What the table does not say: a proposal confirmed with another relation is a person's from then on, its rule,
method and former relation gone. Its run is kept, and that alone tells it from one set by hand, which has
none; so nothing proposed counts for the search. Whether the run asked a model says who proposed it, and the
system says which rule - but for the GND, which has two: these stand in a line of their own, and the lines of
the two rules lack them. An entry set by hand that was proposed already, with the same relation, stands as
that proposal confirmed. A proposal taken away unseen, as its concept was renamed, is not there to be counted.

Read in one snapshot that refuses every write (app/db/snapshot.py), and printed only where every name is a
code (app/quality/closed.py). Exit code 1 where one is not, 2 for a call amiss."""

import argparse
import asyncio
import logging
import math
import sys
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Final, get_args
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.alignment_lookup import SOURCE_HASH, DueSource, outcomes_of
from app.db.alignments import AlignmentRow, alignments_of
from app.db.anchors import CV
from app.db.authority import active_release
from app.db.authority_search import skills_like, titled
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.snapshot import snapshot
from app.domain.alignment import System, target_iri
from app.pipeline.n2_rules import keys_of
from app.quality.closed import NOT_CLOSED, closed
from app.quality.retrieval_report import NO_RATE, recall_at

log = logging.getLogger("app.quality.alignment_report")  # also when run as __main__

FIRST: Final = 40  # what the model is offered
PLACES: Final = (1, 10, FIRST)
BATCH: Final = 100  # concepts a query
SYSTEMS: Final[tuple[System, ...]] = get_args(System)
MODEL: Final = "meth_llmChoice"
# Which rules propose in a system (app/pipeline/n2_rules.py)
RULES: Final[Mapping[System, tuple[str, ...]]] = {
    "wikidata": ("n2.title",), "gnd": ("n2.item", "n2.name"), "esco": ("n2.skill",),
}  # fmt: skip
# As the migration's alignment_fits has it
CLASSES: Final[Mapping[System, str]] = {"wikidata": "content", "gnd": "content", "esco": "competency"}

_CONCEPTS = """
SELECT id FROM concept
WHERE home_document_id IS NULL AND merged_into_id IS NULL AND concept_class = %s ORDER BY id
"""
# Each alignment a run proposed, and whether the run asked a model
_PROPOSED_BY = """
SELECT a.id, r.model IS NOT NULL FROM alignment a JOIN alignment_run r ON r.id = a.run_id
WHERE a.id = ANY(%s)
"""
# What the runs look a concept up by (app/db/alignment_lookup.py, due_sources), due or not
_SOURCES = f"""
SELECT c.id, c.concept_class, c.pref_label AS label, c.qualifier, ARRAY(
    SELECT l.label FROM concept_label l WHERE l.concept_id = c.id AND l.role = 'alt' AND l.language = 'de'
    ORDER BY l.label COLLATE "C"
) AS alternatives, {SOURCE_HASH} AS source_hash
FROM concept c WHERE c.id = ANY(%s) AND c.language = 'de'
"""  # noqa: S608 - fixed parts
_KNOWN = "SELECT id FROM authority_entry WHERE release_id = %s AND id = ANY(%s)"


@dataclass(frozen=True)
class Precision:
    confirmed: int = 0  # with another relation, too
    changed: int = 0  # of these, those with another relation
    rejected: int = 0

    @property
    def judged(self) -> int:
        return self.confirmed + self.rejected

    @property
    def rate(self) -> float:
        return self.confirmed / self.judged if self.judged else math.nan


@dataclass(frozen=True)
class Found:
    ranks: tuple[int | None, ...]  # of each entry set by hand, from 1; None where the search has it not
    gone: int
    not_searched: int


@dataclass(frozen=True)
class Coverage:
    linked: int
    open: int
    without: int


@dataclass(frozen=True)
class Report:
    precision: Mapping[tuple[System, str], Precision]  # by system and rule or method
    found: Mapping[System, Found]
    coverage: Mapping[System, Coverage]


async def alignment_report(connection: psycopg.AsyncConnection) -> Report:
    """The report as the module says."""
    precision: dict[tuple[System, str], Precision] = {}
    found, coverage = {}, {}
    for system in SYSTEMS:
        cursor = await connection.execute(_CONCEPTS, (CLASSES[system],))
        concepts = [concept for (concept,) in await cursor.fetchall()]
        verdicts = {line: Counter[str]() for line in (*RULES[system], *([] if system == "gnd" else [MODEL]))}
        covered: Counter[str] = Counter()
        by_hand: list[tuple[UUID, str]] = []
        for some in batched(concepts, BATCH, strict=False):
            read = {
                concept: [row for row in rows if row.system == system]
                for concept, rows in (await alignments_of(connection, some)).items()
            }
            rows = [row for of_concept in read.values() for row in of_concept]
            cursor = await connection.execute(_PROPOSED_BY, ([row.id for row in rows],))
            asked_model: dict[UUID, bool] = dict(await cursor.fetchall())
            for row in rows:
                changed = row.origin == HUMAN
                if changed and row.id not in asked_model:
                    if row.review_status == CONFIRMED:
                        by_hand.append((row.read_at, row.target_iri))
                elif row.review_status != PROPOSED:
                    line = _changed_line(system, asked_model[row.id]) if changed else _line(row)
                    counts = verdicts.setdefault(line, Counter())
                    counts["rejected" if row.review_status == REJECTED else "confirmed"] += 1
                    counts["changed"] += changed and row.review_status == CONFIRMED
            outcomes = await outcomes_of(connection, system, some)
            covered.update(_state(read[concept], outcomes.get(concept)) for concept in some)
        precision |= {(system, line): Precision(**counts) for line, counts in verdicts.items()}
        found[system] = await _found(connection, system, by_hand)
        coverage[system] = Coverage(covered["linked"], covered["open"], covered["without"])
    return Report(precision, found, coverage)


def _line(row: AlignmentRow) -> str:
    return row.rule_id or row.method.removeprefix(CV)


def _changed_line(system: System, asked_model: bool) -> str:
    return MODEL if asked_model else "/".join(RULES[system])


def _state(rows: Collection[AlignmentRow], outcome: str | None) -> str:
    """A concept's in a system, by its alignments there and what its last look-up came to. What a rule linked
    and the editors rejected is a case left open, as one it found several entries for."""
    statuses = {row.review_status for row in rows}
    if CONFIRMED in statuses:
        return "linked"
    return "open" if PROPOSED in statuses or outcome in ("linked", "open") else "without"


async def _found(
    connection: psycopg.AsyncConnection, system: System, by_hand: Sequence[tuple[UUID, str]]
) -> Found:
    """Where the search has each entry set by hand, given with its concept."""
    release = await active_release(connection, system)
    if release is None:
        return Found((), gone=len(by_hand), not_searched=0)
    ranks: list[int | None] = []
    gone = not_searched = 0
    for some in batched(by_hand, BATCH, strict=False):
        cursor = await connection.execute(
            _KNOWN, (release.id, [target.removeprefix(target_iri(system, "")) for _, target in some])
        )
        known = {target_iri(system, entry) for (entry,) in await cursor.fetchall()}
        sought = [(concept, target) for concept, target in some if target in known]
        gone += len(some) - len(sought)
        offered = await _offered(connection, system, {concept for concept, _ in sought})
        for concept, target in sought:
            if concept not in offered:
                not_searched += 1
                continue
            places = offered[concept]
            ranks.append(places.index(target) + 1 if target in places else None)
    return Found(tuple(ranks), gone, not_searched)


async def _offered(
    connection: psycopg.AsyncConnection, system: System, concepts: Collection[UUID]
) -> dict[UUID, list[str]]:
    """The entries the search has for each concept, the first ones first; none for one no run looks up."""
    async with connection.cursor(row_factory=class_row(DueSource)) as rows:
        await rows.execute(_SOURCES, (list(concepts),))
        sources = await rows.fetchall()
    if system == "esco":
        alike = await skills_like(connection, [source.label for source in sources], limit=FIRST)
        named = {source.id: entries for source, entries in zip(sources, alike, strict=True)}
    else:
        keys = {source.id: keys_of(source) for source in sources}
        by_key = await titled(connection, system, {key for some in keys.values() for key in some})
        named = {concept: [each for key in some for each in by_key[key]] for concept, some in keys.items()}
    return {
        concept: list(dict.fromkeys(target_iri(system, each.id) for each in entries))
        for concept, entries in named.items()
    }


def printed(made: Report) -> str:
    """The report's tables and what follows from them. ValueError where a line's name is no code."""
    closed(list(made.precision))
    proposals = "{:<10}{:<18}{:>8}{:>11}{:>9}{:>10}{:>11}\n".format
    search = "{:<10}{:>12}{:>11}{:>11}{:>11}{:>7}{:>14}\n".format
    states = "{:<10}{:>10}{:>8}{:>7}{:>9}\n".format
    told = [
        proposals("system", "proposed by", "judged", "confirmed", "changed", "rejected", "precision"),
        *(
            proposals(
                system, line, each.judged, each.confirmed, each.changed, each.rejected, _share(each.rate)
            )
            for (system, line), each in made.precision.items()
        ),
        "\n",
        search("system", "set by hand", *(f"recall@{k}" for k in PLACES), "gone", "not searched"),
        *(
            search(
                system, len(each.ranks), *(_share(recall_at(each.ranks, k)) for k in PLACES), each.gone,
                each.not_searched,
            )
            for system, each in made.found.items()
        ),
        "\n",
        states("system", "concepts", "linked", "open", "without"),
        *(
            states(system, each.linked + each.open + each.without, each.linked, each.open, each.without)
            for system, each in made.coverage.items()
        ),
        "\n",
        f"recall@{FIRST} of esco below 0.80 with 50 set by hand or more: search ESCO by vectors, too\n",
        "precision of a rule below 0.80 with 30 judged or more: the rule leaves its cases open\n",
        "n2.item/n2.name: confirmed with another relation, of either rule; the lines of the two lack them\n",
    ]  # fmt: skip
    return "".join(told)


def _share(rate: float) -> str:
    return NO_RATE if math.isnan(rate) else f"{rate:.3f}"


async def _report(settings: Settings) -> Report:
    async with snapshot(settings.database_url.get_secret_value()) as connection:  # read only, one snapshot
        return await alignment_report(connection)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.quality.alignment_report", description="How well the alignments held."
    )
    parser.parse_args(sys.argv[1:] if argv is None else list(argv))  # a call amiss exits with 2
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    made = asyncio.run(_report(settings), loop_factory=asyncio.SelectorEventLoop)
    try:
        told = printed(made)
    except ValueError as error:
        log.error("%s: %s", NOT_CLOSED, error)
        return 1
    sys.stdout.buffer.write(told.encode("utf-8"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
