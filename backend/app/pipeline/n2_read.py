"""N2's choices read from an answer of the schema's form (plan M3c C4; schema n2-normdatenwahl): for each
entry a candidate by its number in that entry's list, or none. Nothing is mended, and what is dropped is
counted by its reason:

- ``unknown_item``: a key not asked;
- ``unknown_candidate``: a number past the list, 0 or less;
- ``relation_alone``: a relation without a candidate;
- ``relation_missing``: a candidate without one - but of Wikidata, whose items are always ``closeMatch``,
  whatever the answer names;
- ``duplicate``: a further choice for an entry that has one.

An entry the answer leaves out, or whose choices were all dropped, is unanswered. That is not to say that no
candidate fits.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from app.db.authority_search import Found
from app.domain.alignment import System
from app.pipeline.prompts.n2 import ChoiceItem

ITEM_RELATION: Final = "closeMatch"  # a notation of cv:AlignmentRelations


@dataclass(frozen=True)
class Choice:
    """The candidate chosen, its number in the list, and the notation of the relation to it."""

    rank: int
    candidate: Found
    relation: str


@dataclass(frozen=True)
class ReadChoices:
    made: dict[str, Choice | None]  # by the entry's key; None where no candidate fits
    dropped: Counter[str]  # by the reasons the module names
    unanswered: list[str]  # keys, in the order asked


def read_choices(answer: Mapping[str, Any], items: Sequence[ChoiceItem], system: System) -> ReadChoices:
    """The choices of ``answer`` to the question about ``items``, whose candidates are of ``system``."""
    asked = {item.key: item for item in items}
    made: dict[str, Choice | None] = {}
    dropped: Counter[str] = Counter()
    for given in answer["choices"]:
        key = given["itemId"].strip()
        if key not in asked:
            dropped["unknown_item"] += 1
        elif isinstance(read := _choice(asked[key], given, system), str):
            dropped[read] += 1
        elif key in made:
            dropped["duplicate"] += 1
        else:
            made[key] = read
    return ReadChoices(made, dropped, [key for key in asked if key not in made])


def _choice(item: ChoiceItem, given: Mapping[str, Any], system: System) -> Choice | str | None:
    """The choice, None where it says that no candidate fits; or why it is dropped."""
    number, relation = given["candidate"], given["relation"]
    if number is None:
        return None if relation is None else "relation_alone"
    if not 1 <= number <= len(item.candidates):
        return "unknown_candidate"
    if system == "wikidata":
        relation = ITEM_RELATION
    if relation is None:
        return "relation_missing"
    return Choice(number, item.candidates[number - 1], relation)
