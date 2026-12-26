"""Whether a work proposed for a draft accounts for all that its titles say (plan M4 A2).

What a title says beside its subject is taken off by the lists of app/domain/plan_words.py to find the
subject. Much of that tells two curricula apart all the same: the confession, the place of a foreign language,
the course, the Förderschwerpunkt, the branch of a school. A work named by its country, subject, school form
and grades would join them for good. So here a word comes off only where the work, or the edition, says just
that; ``says_more`` is true of a title with anything left, whether a list knows it or not.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from app.domain.grades import Grades, Stage, grades_of
from app.domain.plan_words import (
    BOTH_SECONDARY,
    DATED,
    GRADES_SAID,
    LAENDER,
    LAND_TITLE,
    PLAN,
    STAGE_WORDS,
    dated,
    parts_of,
    words,
)
from app.domain.school_forms import OWN_NAMES, names_a_school, uncut
from app.domain.stage_words import names_a_part, uncut_stages
from app.domain.subjects import just_the_subject, plain_of

_NEW = re.compile(r"\bneue[nrs]?\b")  # than which?
# the year a plan ends with is not that of its edition
_UNTIL = re.compile(r"\bbis(?: [a-z]+){0,3} (?:[0-9]{1,2}\. ?[0-9]{1,2}\. ?)?(?:19|20)[0-9]{2}\b")


@dataclass(frozen=True)
class Account:
    """What the work and the edition of a draft say."""

    region: str
    subject: str
    forms: tuple[str, ...]
    grades: Grades | None
    stages: tuple[Stage, ...]
    year: str | None  # the edition's


@lru_cache(maxsize=4096)
def says_more(text: str, account: Account) -> bool:
    """Whether the title says anything that ``account`` does not."""
    plain = uncut_stages(uncut(plain_of(text)))
    if _NEW.search(plain) or _UNTIL.search(plain):
        return True
    noise = _noise(account, graded=account.grades is not None and grades_of(text) == account.grades)
    return not all(just_the_subject(part, account.subject) for part in parts_of(plain, noise))


def says_part(text: str, account: Account) -> bool:
    """Whether what is said of the schools names a part of the stage the work is told by."""
    return account.grades is None and names_a_part(text)


def names_another_school(text: str, forms: tuple[str, ...]) -> bool:
    """Whether what is said of the schools names one that ``forms`` do not say by its own name."""
    plain = uncut(plain_of(text))
    return names_a_school(words([OWN_NAMES[form] for form in forms]).sub("|", plain) if forms else plain)


@lru_cache(maxsize=1024)
def _noise(account: Account, *, graded: bool) -> re.Pattern[str]:
    taken = [PLAN, *(OWN_NAMES[form] for form in account.forms)]
    if (land := LAENDER.get(account.region)) is not None:
        name, adjective = land
        taken += [f"{LAND_TITLE}(?:{name})", *([adjective] if adjective else [])]
    if account.year is not None:
        taken += [dated(account.year), DATED]
    if graded:
        taken.append(GRADES_SAID)
    if {"lower_secondary", "upper_secondary"} <= set(account.stages):
        taken.append(BOTH_SECONDARY)
    taken += [STAGE_WORDS[stage] for stage in account.stages if stage in STAGE_WORDS]
    return words(taken)
