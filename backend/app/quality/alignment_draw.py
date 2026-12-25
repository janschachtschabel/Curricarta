"""The sample that says whether the search in ESCO needs vectors (plan M3c G2; when to draw it,
app/quality/alignment_sections.py tells): competencies by chance out of those ``open`` and ``without``
together, for the editors to link by hand. Occupations are left out, as they are found by their codes and
not by this search.

Each concept has its place by the seed and its id alone, so a seed gives the same sample while the same
concepts are there, and a larger one under it begins with the smaller. What is told are ids and counts, no
label: the editors open the concepts by them."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import batched
from typing import Final
from uuid import UUID

import psycopg

from app.db.alignment_lookup import outcomes_of
from app.db.alignments import alignments_of
from app.domain.alignment import System
from app.quality.alignment_states import BATCH, CONCEPTS, state_of
from app.quality.sampling import place

_SYSTEM: Final[System] = "esco"
_CLASSES: Final = ["competency"]


@dataclass(frozen=True)
class Draw:
    seed: str
    open: int  # how many there were to draw from
    without: int
    concepts: tuple[UUID, ...]  # in the order they were drawn

    def printed(self) -> Mapping[str, object]:
        return {
            "seed": self.seed,
            "frame": {"open": self.open, "without": self.without},
            "concepts": [str(concept) for concept in self.concepts],
        }


async def draw(connection: psycopg.AsyncConnection, size: int, seed: str) -> Draw:
    """``size`` of them, or all where there are fewer."""
    cursor = await connection.execute(CONCEPTS, (_CLASSES,))
    states: dict[UUID, str] = {}
    for some in batched([concept for concept, _ in await cursor.fetchall()], BATCH, strict=False):
        outcomes = await outcomes_of(connection, _SYSTEM, some)
        for concept, rows in (await alignments_of(connection, some)).items():
            own = [row for row in rows if row.system == _SYSTEM]
            states[concept] = state_of(own, outcomes.get(concept))
    pool = [concept for concept, state in states.items() if state in ("open", "without")]
    held = Counter(states.values())
    chosen = sorted(pool, key=lambda concept: place(seed, str(concept)))[:size]
    return Draw(seed, held["open"], held["without"], tuple(chosen))
