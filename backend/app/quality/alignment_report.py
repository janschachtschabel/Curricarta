"""``python -m app.quality.alignment_report [--sample N [--seed TEXT]]``: how well the alignments of confirmed
concepts to Wikidata, the GND and ESCO held before the editors (plan M3c G1), as counts alone.

- ``precision``: of the proposals of each rule, or of the model by its method, the share the editors confirmed
  among those they confirmed or rejected. One confirmed with another relation is a hit and told beside
  (``changed``). The GND is judged by one line over both its rules.
- ``recall@k``: the share of the entries set by hand that are among the first k candidates the model would be
  offered for the concept now (app/pipeline/n2_batches.py, ``candidates_of``), those rejected left in; for
  the GND, which the model is not asked about, those the same way finds. A lower bound: what the model chose
  is confirmed as a proposal, so editors set by hand what is left over. ``at most`` counts the model's
  confirmed proposals (``by model``) as found, too. Entries the active release does not know any more, or
  where none is loaded, cannot be found and are told apart (``gone``), as are those of concepts whose label
  is not German, which no run looks up (``not searched``). For an entry set at a concept merged since, the
  one it was merged into is asked for, by its own label and alternatives: a merge brings it no names.
- ``coverage``: the confirmed concepts a system is for, and for ESCO the occupations with an IRI, too, each
  once: ``linked`` by a confirmed alignment, else ``open`` - a proposal waits, or a look-up left a case open
  -, else ``without`` where it was looked up, and ``not looked up`` where no
  look-up is noted: there was none, or a decision took it back. One to be looked up
  again for a new label or release counts by what the last look-up came to.

An alignment is read as the editors see it (app/db/alignments.py, ``alignments_of``): a merged concept is the
one it was merged into, and an entry both have counts once. A rate of no case is a dash.

What the table does not say: a proposal confirmed with another relation is a person's from then on, its rule,
method and former relation gone. Its run is kept, and that alone tells it from one set by hand, which has
none; so nothing proposed counts for the search. Whether the run asked a model says who proposed it, and the
system and the class of what is aligned say which rule - but for the GND, which has two: these are in the
line over both alone. As the best links are changed so, to exact matches, a rule's own line then lacks its
best, and has no rate. An entry set by hand that was proposed already, with the same relation, stands as
that proposal confirmed. A proposal taken away unseen, as its concept was renamed, is not there to be counted.

With ``--sample`` it prints as JSON, instead of the report, the ids of N competencies drawn by chance from
those ESCO has ``open`` or ``without`` (app/quality/alignment_draw.py), how many there were of each, and the
seed: without one given, one by chance.

Read in one snapshot that refuses every write (app/db/snapshot.py), and printed only where every name is a
code (app/quality/closed.py). Exit code 1 where one is not, 2 for a call amiss."""

import argparse
import asyncio
import json
import logging
import re
import secrets
import sys
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from itertools import batched
from typing import Final, get_args
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.core.logging import configure_logging
from app.core.settings import Settings
from app.db.alignment_lookup import NAMES, DueSource, outcomes_of
from app.db.alignment_source import ALIGNED, SOURCES
from app.db.alignments import AlignmentRow, alignments_of
from app.db.anchors import CV
from app.db.authority import active_release
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.snapshot import snapshot
from app.domain.alignment import System, target_iri
from app.pipeline.n2_batches import candidates_of
from app.quality.alignment_draw import Draw, draw
from app.quality.alignment_sections import Coverage, Found, Precision, Report, printed
from app.quality.alignment_states import BATCH, CONCEPTS, STATES, state_of
from app.quality.closed import LEAF, NOT_CLOSED, closed
from app.quality.sample import a_size, matching

log = logging.getLogger("app.quality.alignment_report")  # also when run as __main__

SYSTEMS: Final[tuple[System, ...]] = get_args(System)
MODEL: Final = "meth_llmChoice"
# Which rules propose in a system (app/pipeline/n2_rules.py)
RULES: Final[Mapping[System, tuple[str, ...]]] = {
    "wikidata": ("n2.title",),
    "gnd": ("n2.item", "n2.name"),
    "esco": ("n2.skill", "n2.occupation"),
}  # fmt: skip
_GND_RULES: Final = "/".join(RULES["gnd"])

# Each alignment a run proposed, and whether the run asked a model
_PROPOSED_BY = """
SELECT a.id, r.model IS NOT NULL FROM alignment a JOIN alignment_run r ON r.id = a.run_id
WHERE a.id = ANY(%s)
"""
# What the runs look a concept up by, due or not
_SOURCES = f"SELECT {NAMES} FROM {SOURCES} c WHERE c.id = ANY(%s) AND c.language = 'de'"  # noqa: S608 - fixed
_KNOWN = "SELECT id FROM authority_entry WHERE release_id = %s AND id = ANY(%s)"


async def alignment_report(connection: psycopg.AsyncConnection) -> Report:
    """The report as the module says."""
    precision: dict[tuple[System, str], Precision] = {}
    found, coverage = {}, {}
    for system in SYSTEMS:
        cursor = await connection.execute(CONCEPTS, (list(ALIGNED[system]),))
        concepts: dict[UUID, str] = dict(await cursor.fetchall())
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
                    line = (
                        _changed_line(system, concepts[row.read_at], asked_model[row.id])
                        if changed
                        else _line(row)
                    )
                    counts = verdicts.setdefault(line, Counter())
                    counts["rejected" if row.review_status == REJECTED else "confirmed"] += 1
                    counts["changed"] += changed and row.review_status == CONFIRMED
            outcomes = await outcomes_of(connection, system, some)
            covered.update(state_of(read[concept], outcomes.get(concept)) for concept in some)
        own, joint = RULES[system], _GND_RULES
        untold = joint in verdicts
        if system == "gnd":
            verdicts[joint] = sum((verdicts[rule] for rule in own), verdicts.pop(joint, Counter()))
        precision |= {
            (system, line): Precision(**counts, complete=not (untold and line in own))
            for line, counts in verdicts.items()
        }
        by_model = verdicts[MODEL]["confirmed"] if MODEL in verdicts else 0
        found[system] = await _found(connection, system, by_hand, by_model)
        coverage[system] = Coverage(**{state: covered[state] for state in STATES})
    return Report(precision, found, coverage)


def _line(row: AlignmentRow) -> str:
    return row.rule_id or row.method.removeprefix(CV)


def _changed_line(system: System, concept_class: str, asked_model: bool) -> str:
    if asked_model:
        return MODEL
    if system == "esco":
        return "n2.occupation" if concept_class == "occupation" else "n2.skill"
    return _GND_RULES if system == "gnd" else "n2.title"


async def _found(
    connection: psycopg.AsyncConnection, system: System, by_hand: Sequence[tuple[UUID, str]], by_model: int
) -> Found:
    """Where the search has each entry set by hand, given with its concept."""
    release = await active_release(connection, system)
    if release is None:
        return Found((), by_model, gone=len(by_hand), not_searched=0)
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
    return Found(tuple(ranks), by_model, gone, not_searched)


async def _offered(
    connection: psycopg.AsyncConnection, system: System, concepts: Collection[UUID]
) -> dict[UUID, list[str]]:
    """The candidates of each concept, in their order; nothing for one no run looks up."""
    async with connection.cursor(row_factory=class_row(DueSource)) as rows:
        await rows.execute(_SOURCES, (list(concepts),))
        sources = await rows.fetchall()
    offered = await candidates_of(connection, system, sources)
    return {
        source.id: [target_iri(system, each.id) for each in candidates]
        for source, candidates in zip(sources, offered, strict=True)
    }


async def _read(settings: Settings, sample: int | None, seed: str) -> Report | Draw:
    async with snapshot(settings.database_url.get_secret_value()) as connection:  # read only, one snapshot
        return await (alignment_report(connection) if sample is None else draw(connection, sample, seed))


def _told(made: Report | Draw) -> str:
    if isinstance(made, Report):
        return printed(made)
    told = made.printed()
    closed(told)
    return json.dumps(told, indent=1) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.quality.alignment_report", description="How well the alignments held."
    )
    parser.add_argument("--sample", type=a_size, metavar="N", help="draw N competencies instead")
    parser.add_argument("--seed", type=matching(re.compile(LEAF), "a seed"), help="of the sample")
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))  # a call amiss exits with 2
    if args.seed is not None and args.sample is None:
        parser.error("--seed goes with --sample")
    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    made = asyncio.run(
        _read(settings, args.sample, args.seed or secrets.token_hex(8)),
        loop_factory=asyncio.SelectorEventLoop,
    )
    try:
        told = _told(made)
    except ValueError as error:
        log.error("%s: %s", NOT_CLOSED, error)
        return 1
    sys.stdout.buffer.write(told.encode("utf-8"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
