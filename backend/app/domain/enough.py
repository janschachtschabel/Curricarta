"""Whether numbers of the map are enough to say more than themselves (plan M4, V10; the one place that decides
it): a share of a whole, that one side of a comparison alone says something, that two sides may be compared
at all. A number itself is always told; "not counted" is no number, and none of this module's."""

from dataclasses import dataclass
from typing import Final

SHARE_FROM: Final = 30  # statements: of fewer, one more or less moves a share by more than three in a hundred
DECIDED_PERCENT: Final = 80  # an assumption, until a pilot has shown how much a side undecided changes


@dataclass(frozen=True)
class Share:
    """``part`` of ``whole``: a percentage is never told without them."""

    part: int
    whole: int

    @property
    def percent(self) -> int:
        """Rounded, half up; 0 says none and 100 all, so what is neither is 1 to 99."""
        if self.part in (0, self.whole):
            return 100 if self.part else 0
        return min(max((200 * self.part + self.whole) // (2 * self.whole), 1), 99)


@dataclass(frozen=True)
class TooFew:
    """No share is told of so few."""

    part: int
    whole: int


@dataclass(frozen=True)
class Scope:
    """What the curricula of one side of a comparison are for; None where it is not known."""

    grades: frozenset[int] | None
    school_forms: frozenset[str] | None


def share(part: int, whole: int) -> Share | TooFew:
    if not 0 <= part <= whole:
        raise ValueError(f"{part} is no part of {whole}")
    return Share(part, whole) if whole >= SHARE_FROM else TooFew(part, whole)


def decided_enough(decided: int, due: int) -> bool:
    """Whether enough of a side's statements ``due`` a decision have one to say what the other side alone
    says. A side without any says nothing."""
    return due > 0 and 100 * decided >= DECIDED_PERCENT * due


def alike(left: Scope, right: Scope) -> bool:
    """Whether both sides are for the same grades and the same school forms: else what one says and the other
    does not may be said in a grade the other does not cover. Not known of both is the same."""
    return left == right
