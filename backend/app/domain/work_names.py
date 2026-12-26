"""What a work is told by beside its country (plan M4 A2): subject, school form and grades - the stages only
where no grades are known -, as the short title and the title made of them say it, and as those of other works
do."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from app.domain.grades import STAGES, Grades, Stage, grades_of
from app.domain.school_forms import SCHOOL_FORMS, school_forms_of
from app.domain.subjects import SUBJECT_KEYS, SUBJECTS, meet, subjects_named

_FORMS: Final = {
    "grundschule": "Grundschule", "hauptschule": "Hauptschule", "realschule": "Realschule",
    "mehrere-bildungsgaenge": "Schule mit mehreren Bildungsgängen", "gesamtschule": "Gesamtschule",
    "gymnasium": "Gymnasium", "foerderschule": "Förderschule", "berufliche": "Berufliche Schule",
}  # fmt: skip
_STAGES: Final[dict[Stage, tuple[str, str]]] = {  # each with its part of a short title
    "early": ("elementar", "Elementarbereich"),
    "primary": ("primar", "Primarstufe"),
    "lower_secondary": ("sek-i", "Sekundarstufe I"),
    "upper_secondary": ("sek-ii", "Sekundarstufe II"),
    "vocational": ("beruf", "Berufliche Bildung"),
    "higher": ("hochschule", "Hochschule"),
    "continuing": ("weiterbildung", "Weiterbildung"),
}
_YEARS: Final[dict[Stage, Grades]] = {  # the grades a stage may have in one Land or another
    "primary": (1, 6), "lower_secondary": (5, 10), "upper_secondary": (11, 13),
}  # fmt: skip
_SUBJECTS: Final = {subject.key: subject.name for subject in SUBJECTS}


def _one_of(keys: Iterable[str]) -> str:
    return "(?:" + "|".join(sorted(map(re.escape, keys), key=len, reverse=True)) + ")"


_STAGE: Final = _one_of(part for part, _ in _STAGES.values())
_SHORT = re.compile(
    rf"(?P<subject>{_one_of(SUBJECT_KEYS)})(?P<forms>(?:-{_one_of(SCHOOL_FORMS)})*)"
    rf"-(?:(?P<first>[0-9]+)(?:-(?P<last>[0-9]+))?|(?P<stages>{_STAGE}(?:-{_STAGE})*))"
)


@dataclass(frozen=True)
class WorkName:
    """What a work is told by beside its country."""

    subject: str
    forms: tuple[str, ...]
    grades: Grades | None
    stages: tuple[Stage, ...]  # where no grades are known

    @property
    def short_title(self) -> str:
        if self.grades is None:
            span = [_STAGES[stage][0] for stage in self.stages]
        else:
            span = [str(grade) for grade in sorted(set(self.grades))]
        return "-".join([self.subject, *self.forms, *span])

    @property
    def title(self) -> str:
        if self.grades is None:
            span = " und ".join(_STAGES[stage][1] for stage in self.stages)
        else:
            first, last = self.grades
            span = f"Klasse {first}" if first == last else f"Klassen {first} bis {last}"
        forms = "/".join(_FORMS[form] for form in self.forms)
        return ", ".join(part for part in (_SUBJECTS[self.subject], forms, span) if part)


def read_short(short_title: str) -> WorkName | None:
    """What a short title made here says; None for another."""
    found = _SHORT.fullmatch(short_title)
    if found is None:
        return None
    first, last, stages = found["first"], found["last"], found["stages"]
    return WorkName(
        found["subject"],
        tuple(form for form in SCHOOL_FORMS if f"-{form}-" in f"{found['forms']}-"),
        None if first is None else (int(first), int(last or first)),
        tuple(stage for stage in STAGES if stages and f"-{_STAGES[stage][0]}-" in f"-{stages}-"),
    )


def names_of(title: str, short_title: str | None) -> list[WorkName]:
    """What the work may be told by: its short title made here, else each subject its names say."""
    short = short_title or ""
    if (made := read_short(short)) is not None:
        return [made]
    subjects = subjects_named(title) | subjects_named(short.replace("-", " "))
    forms, grades = school_forms_of(title), grades_of(title)
    return [WorkName(subject, forms, grades, ()) for subject in subjects]


def may_be_one(one: WorkName, other: WorkName) -> bool:
    """Whether nothing says that the two are different works."""
    if not meet(one.subject, other.subject):
        return False
    if one.forms and other.forms and not set(one.forms) & set(other.forms):
        return False
    if one.grades and other.grades:
        return one.grades[0] <= other.grades[1] and other.grades[0] <= one.grades[1]
    if one.grades or other.grades:
        graded, staged = (one, other) if one.grades else (other, one)
        return not staged.stages or any(_may_be_of(graded.grades, stage) for stage in staged.stages)
    return not (one.stages and other.stages) or bool(set(one.stages) & set(other.stages))


def _may_be_of(grades: Grades | None, stage: Stage) -> bool:
    """Whether a plan of the grades may be one that is told by the stage; an upper level may begin a year
    early."""
    if grades is None or (years := _YEARS.get(stage)) is None:
        return True
    early = stage == "upper_secondary" and grades[0] == years[0] - 1
    return early or (grades[0] <= years[1] and years[0] <= grades[1])
