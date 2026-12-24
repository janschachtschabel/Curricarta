"""What the pipeline says itself of a statement's interpretation (plan M3b A2): which kinds are decomposed,
whether the parts of a decomposition stand in the wording, and how sure a decomposition or a link is.

The check back is the ontology's (shs:DecompositionBackcheckShape): the object stands in the wording as a
whole, of the action its first word - a separable verb is written "wählen … aus", and its parts stand apart.
Texts are compared as wordings are (app/domain/wording.py), so a word parted at a line's end is found where
the shape's plain comparison would not find it; a blank text is no quote. The confidences are steps the
pipeline computes from these checks and from the search's ranks, never the model's own; they are assumed,
not calibrated.
"""

from collections.abc import Collection, Sequence
from decimal import Decimal
from typing import Final, Literal

from app.domain.wording import folded

# notations of cv:StatementKinds: those the shape of cur:Decomposition allows
DECOMPOSED_KINDS: Final = frozenset({"learningOutcome", "developmentGoal", "standard"})

ConfidenceLevel = Literal["high", "middle", "low"]
Check = Literal["object_not_verbatim", "action_not_verbatim", "part_not_verbatim", "lemma_unknown"]

_SURE: Final = Decimal("0.9")
_LIKELY: Final = Decimal("0.7")
_OPEN: Final = Decimal("0.5")
_DOUBTFUL: Final = Decimal("0.4")


def backcheck(
    verbatim: str, action: str, object_text: str, parts: Sequence[str], lemma_known: bool
) -> tuple[Check, ...]:
    """What the decomposition says that its statement does not, each code once: ``parts`` are its other texts
    (condition, quality criterion, qualifier) where it has them."""
    wording = folded(verbatim)

    def stands(text: str) -> bool:
        return bool(text) and text in wording

    checks: list[Check] = []
    if not stands(folded(object_text)):
        checks.append("object_not_verbatim")
    if not stands(folded(action).partition(" ")[0]):
        checks.append("action_not_verbatim")
    if not all(stands(folded(part)) for part in parts):
        checks.append("part_not_verbatim")
    if not lemma_known:
        checks.append("lemma_unknown")
    return tuple(checks)


def decomposition_confidence(checks: Collection[Check]) -> Decimal:
    """How sure a decomposition is by its check back: an unknown lemma alone weighs less than a text the
    statement does not hold."""
    if not checks:
        return _SURE
    return _LIKELY if set(checks) == {"lemma_unknown"} else _DOUBTFUL


def link_confidence(best_rank: int | None, channels: int) -> Decimal:
    """How sure a link is by the best rank its concept had among the candidates and the number of the search's
    channels that gave it that rank; without a rank it is a new label."""
    if best_rank is None:
        return _OPEN
    if best_rank < 1:
        raise ValueError(f"a rank counts from 1, not {best_rank}")
    if channels < 1:
        raise ValueError(f"a rank comes from a channel at least, not from {channels}")
    if best_rank == 1 and channels >= 2:
        return _SURE
    return _LIKELY if best_rank <= 3 else _OPEN


def confidence_level(confidence: Decimal | None) -> ConfidenceLevel | None:
    """The confidence as it is shown: a step, as no measurement stands behind the number (plan M3b V12). None
    where there is none, as of what a person decided."""
    if confidence is None:
        return None
    return "high" if confidence >= _SURE else "middle" if confidence >= _LIKELY else "low"
