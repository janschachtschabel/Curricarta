"""N1's choice of concepts read from an answer of the schema's form (plan M3b, E5; schema n1-konzeptwahl):
each choice under the entry its key names, a candidate by its number in that entry's list or a new label.

What is changed on the way: a text's edges are trimmed, a new label's spaces are one each. Nothing else is
mended, and what is dropped is counted by its reason:

- a choice: ``unknown_item`` (a key not asked), ``candidate_and_label`` (both given), ``unknown_candidate``
  (a number past the list, 0 or less), ``mention_not_verbatim`` (words the entry does not hold),
  ``label_unusable`` (a label no concept can have), ``duplicate``, ``too_many`` (past ``MOST_OF_AN_ENTRY``),
  ``none_beside_others`` (no concept, beside choices that name one);
- of a choice that is kept: ``unknown_broader``.

An entry whose only choices say it names no concept has an empty list: that is an answer, whatever words it
quotes. One the answer leaves out, or whose choices were all dropped, is unanswered, and stays to be asked.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from app.db.candidates import Candidate
from app.db.concepts import checked_label
from app.domain.wording import folded
from app.pipeline.prompts.n1_link import LinkItem

MOST_OF_AN_ENTRY: Final = 10


@dataclass(frozen=True)
class Choice:
    """A concept an entry names: a candidate with its number in the list, or a new label with its notation of
    cv:ContentGranularities and the candidate broader than it, where the answer has them."""

    mention: str
    candidate: Candidate | None = None
    rank: int | None = None
    label: str | None = None
    granularity: str | None = None
    broader: Candidate | None = None


@dataclass(frozen=True)
class ReadChoices:
    made: dict[str, list[Choice]]  # by the entry's key, in the answer's order; [] where it names no concept
    dropped: Counter[str]  # by the reasons the module names
    unanswered: list[str]  # keys, in the order asked


def read_choices(answer: Mapping[str, Any], items: Sequence[LinkItem]) -> ReadChoices:
    """The choices of ``answer`` to the question about ``items``."""
    dropped: Counter[str] = Counter()
    given: dict[str, list[Mapping[str, Any]]] = {item.key: [] for item in items}
    for choice in answer["choices"]:
        if (key := choice["itemId"].strip()) in given:
            given[key].append(choice)
        else:
            dropped["unknown_item"] += 1
    made: dict[str, list[Choice]] = {}
    unanswered = []
    for item in items:
        if (read := _item(item, given[item.key], dropped)) is None:
            unanswered.append(item.key)
        else:
            made[item.key] = read
    return ReadChoices(made, dropped, unanswered)


def _item(item: LinkItem, choices: Sequence[Mapping[str, Any]], dropped: Counter[str]) -> list[Choice] | None:
    """The entry's choices, None where there is no answer among them."""
    made: list[Choice] = []
    seen: set[int | str] = set()
    none = 0
    for given in choices:
        if given["candidate"] is None and given["newLabel"] is None:
            none += 1
        elif isinstance(read := _choice(item, given), str):
            dropped[read] += 1
        elif (named := read[0]) in seen:
            dropped["duplicate"] += 1
        elif len(made) == MOST_OF_AN_ENTRY:
            dropped["too_many"] += 1
        else:
            seen.add(named)
            made.append(read[1])
            if read[1].label is not None and read[1].broader is None and given["broader"] is not None:
                dropped["unknown_broader"] += 1
    alone = none == len(choices)
    if (spare := none - 1 if alone else none) > 0:
        dropped["duplicate" if alone else "none_beside_others"] += spare
    return made if made or (none and alone) else None


def _choice(item: LinkItem, given: Mapping[str, Any]) -> tuple[int | str, Choice] | str:
    """What the choice names, by the candidate's number or the label's key, and the choice; or why it is
    dropped."""
    number, label = given["candidate"], given["newLabel"]
    if number is not None and label is not None:
        return "candidate_and_label"
    mention = given["mentionText"].strip()
    if not folded(mention) or folded(mention) not in folded(item.text):
        return "mention_not_verbatim"
    if number is not None:
        if (candidate := _numbered(item, number)) is None:
            return "unknown_candidate"
        return number, Choice(mention, candidate, number)
    label = " ".join(label.split())
    try:
        key = checked_label(label)
    except ValueError:
        return "label_unusable"
    broader = None if given["broader"] is None else _numbered(item, given["broader"])
    return key, Choice(mention, label=label, granularity=given["granularity"], broader=broader)


def _numbered(item: LinkItem, number: int) -> Candidate | None:
    return item.candidates[number - 1] if 1 <= number <= len(item.candidates) else None
