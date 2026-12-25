"""The parts of the report on the alignments and how they are printed (plan M3c G1; app/quality/
alignment_report.py says what each holds)."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from app.domain.alignment import System
from app.pipeline.prompts.n2 import MOST_CANDIDATES
from app.quality.closed import closed
from app.quality.retrieval_report import NO_RATE, recall_at

FIRST: Final = MOST_CANDIDATES
PLACES: Final = (1, 10, FIRST)
HINTS: Final = f"""\
precision below 0.80 with 30 judged or more: change the rule to leave its cases open instead of proposing;
  the GND goes by the line n2.item/n2.name, as a link confirmed with another relation no longer tells its
  rule: while there is one, the two rules have no rate of their own
recall@{FIRST} is a lower bound: what the model found is not set by hand. "at most" counts its confirmed
  proposals as found
neither bound says whether ESCO needs a search by vectors. That takes a sample, drawn after align.run, before
  align.choose and before anyone sets or closes anything in ESCO: draw by chance from the concepts open and
  without together (--sample), and have editors link them by hand, until "set by hand" is 50 or more. A
  concept ESCO has no entry for adds nothing there, so draw more than 50. Run this report before
  align.choose is started: recall@{FIRST} of esco below 0.80 calls for vectors
a concept is searched as the model is offered candidates now: by today's release, label and alternatives; a
  concept merged into another by that one's label and alternatives alone, which lowers the recall
"""


@dataclass(frozen=True)
class Precision:
    confirmed: int = 0  # with another relation, too
    changed: int = 0  # of these, those with another relation
    rejected: int = 0
    complete: bool = True  # not where some of its proposals can be told of a line over several alone

    @property
    def judged(self) -> int:
        return self.confirmed + self.rejected

    @property
    def rate(self) -> float:
        return self.confirmed / self.judged if self.judged and self.complete else math.nan


@dataclass(frozen=True)
class Found:
    ranks: tuple[int | None, ...]  # of each entry set by hand, from 1; None where the search has it not
    by_model: int  # the model's proposals confirmed: the search had offered each
    gone: int
    not_searched: int

    @property
    def at_most(self) -> float:
        """The share found among the first ``FIRST``, had editors set by hand what the model found, too."""
        return recall_at([*self.ranks, *[1] * self.by_model], FIRST)


@dataclass(frozen=True)
class Coverage:
    linked: int
    open: int
    without: int  # looked up, and nothing found or nothing fitting
    not_looked_up: int


@dataclass(frozen=True)
class Report:
    precision: Mapping[tuple[System, str], Precision]  # by system and rule or method
    found: Mapping[System, Found]
    coverage: Mapping[System, Coverage]


def printed(made: Report) -> str:
    """The report's tables and what follows from them. ValueError where a line's name is no code."""
    closed(list(made.precision))
    proposals = "{:<10}{:<18}{:>8}{:>11}{:>9}{:>10}{:>11}\n".format
    search = "{:<10}{:>12}{:>11}{:>11}{:>11}{:>10}{:>9}{:>6}{:>14}\n".format
    states = "{:<10}{:>10}{:>8}{:>7}{:>9}{:>15}\n".format
    told = [
        proposals("system", "proposed by", "judged", "confirmed", "changed", "rejected", "precision"),
        *(
            proposals(
                system, line, each.judged, each.confirmed, each.changed, each.rejected, _share(each.rate)
            )
            for (system, line), each in made.precision.items()
        ),
        "\n",
        search(
            "system", "set by hand", *(f"recall@{k}" for k in PLACES), "by model", "at most", "gone",
            "not searched",
        ),
        *(
            search(
                system, len(each.ranks), *(_share(recall_at(each.ranks, k)) for k in PLACES), each.by_model,
                _share(each.at_most), each.gone, each.not_searched,
            )
            for system, each in made.found.items()
        ),
        "\n",
        states("system", "concepts", "linked", "open", "without", "not looked up"),
        *(
            states(system, sum(vars(each).values()), *vars(each).values())
            for system, each in made.coverage.items()
        ),
        "\n",
        HINTS,
    ]  # fmt: skip
    return "".join(told)


def _share(rate: float) -> str:
    return NO_RATE if math.isnan(rate) else f"{rate:.3f}"
