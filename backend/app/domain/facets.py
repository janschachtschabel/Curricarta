"""What a curriculum is counted by on the map - its subject, grades, stages and school forms -, told by rules
of what is known of its specification (plan M4 A1, V4); no model is asked.

Each fact by itself, of the first source that says it: set by hand (``human``), a value the editors confirmed
in the second layer (``value``), the words of its specification (``wording``), the register's seed
(``register``). A source that says two things of a fact leaves it in doubt: then nothing is said of it,
whatever a later source knows, since a wrong one would hide a gap on the map or make one (``none``). Of the
subject the wording may say more than one name does: where it names another subject than the one found, that
is a doubt too.

The stages follow the grades, those set by hand too, and stand on their basis - on a value where the grades
are set by hand, so that ``human`` says of the stages alone that they were set themselves; of another sector
than school they are the sector's, on the word of the document's entry (``register``). A subject and grades
by rule are for school alone: a degree in physics is no school subject.

A change of these rules: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

from collections.abc import Callable, Iterable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal

from app.domain.grades import FIRST, SCHOOL_SECTOR, Grades, Stage, grades_of, joined, stages_of
from app.domain.school_forms import SCHOOL_FORMS, school_forms_of
from app.domain.subjects import SEED_KEYS, SUBJECT_KEYS, subject_of, subjects_named

Basis = Literal["human", "value", "wording", "register", "none"]  # as the domain facet_basis has them
Fact = Literal["subject", "grades", "school_forms"]  # which may be told apart, as the column's check
type Said[T] = tuple[Basis, AbstractSet[T]]  # a source, and what it says of a fact: nothing, one, or in doubt


@dataclass(frozen=True)
class RegisterRow:
    """What the seed says of an entry at the document's address (table source_seed)."""

    subject_key: str | None
    grade_from: int | None
    grade_to: int | None
    school_form: str | None


@dataclass(frozen=True)
class Known:
    """What the rules read of a specification."""

    sector: str  # the document's, an IRI of cv:EducationSectors
    region: str | None  # the document's first country, else its work's
    field_text: str | None
    title: str
    time_text: str | None = None  # as X1 read them of its applicability
    institution_text: str | None = None
    read_sector: str | None = None
    # of the values and applicability contexts the editors confirmed
    sectors: tuple[str, ...] = ()
    grade_spans: tuple[Grades, ...] = ()
    institutions: tuple[str, ...] = ()
    register: tuple[RegisterRow, ...] = ()


@dataclass(frozen=True)
class Hand:
    """The facts set by hand; None for one that is not."""

    subject: str | None = None
    grades: Grades | None = None
    stages: tuple[Stage, ...] | None = None
    school_forms: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Facets:
    subject: str | None  # a key of app/domain/subjects.py
    grades: Grades | None
    stages: tuple[Stage, ...]
    school_forms: tuple[str, ...]
    subject_basis: Basis
    grades_basis: Basis
    stages_basis: Basis
    forms_basis: Basis
    disagrees: tuple[Fact, ...]  # of which what is known says different things, and no hand has settled it


def facets_of(known: Known, hand: Hand) -> Facets:
    """What the specification is told to be."""
    sector, sector_basis = _sector(known)
    school = sector == SCHOOL_SECTOR
    texts = [text for text in (known.field_text, known.title) if text]
    # the sources of each fact in their order
    subjects: list[Said[str]] = []
    grades: list[Said[Grades]] = []
    if school:
        subjects = [("wording", _of_each(texts, _sole_subject)), ("register", _register_subjects(known))]
        grades = [
            ("value", _spans(known.grade_spans)),
            ("wording", _of_each([*texts, known.time_text], grades_of)),
            ("register", _register_grades(known)),
        ]
    forms: list[Said[tuple[str, ...]]] = [
        ("value", _together(known.institutions)),
        ("wording", _of_each([*texts, known.institution_text], _forms)),
        ("register", {school_forms_of(row.school_form) for row in known.register if row.school_form}),
    ]
    subject, subject_basis = _first(subjects)
    if subject_basis == "wording" and not any(subject_of(text) for text in texts):
        # named beside other words, it is none by itself: only the register's word may stand with it
        subject, subject_basis = _first([each for each in subjects if each[0] == "register"])
    if subject is not None and any(named - {subject} for named in map(subjects_named, texts)):
        subject, subject_basis = None, "none"
    span, grades_basis = _first(grades)
    told, forms_basis = _first(forms)
    disagrees = {
        "subject": hand.subject is None and _differ(subjects),
        "grades": hand.grades is None and _differ(grades),
        "school_forms": hand.school_forms is None and _differ(forms),
    }
    if hand.subject is not None:
        subject, subject_basis = hand.subject, "human"
    if hand.grades is not None:
        span, grades_basis = hand.grades, "human"
    if hand.school_forms is not None:
        told, forms_basis = hand.school_forms, "human"
    stages = () if sector is None else stages_of(sector, known.region, span)
    stages_basis: Basis = "none"
    if hand.stages is not None:
        stages, stages_basis = hand.stages, "human"
    elif stages:
        of_grades: Basis = "value" if grades_basis == "human" else grades_basis
        stages_basis = of_grades if school else sector_basis
    if not told and forms_basis != "human":
        forms_basis = "none"
    facts: tuple[Fact, ...] = ("subject", "grades", "school_forms")
    return Facets(
        subject, span, stages, told or (), subject_basis, grades_basis, stages_basis, forms_basis,
        tuple(fact for fact in facts if disagrees[fact]),
    )  # fmt: skip


def _sector(known: Known) -> tuple[str | None, Basis]:
    """The sector the specification is for: the one confirmed at it, else the document's; None where two are
    confirmed, and where X1 read another than the document's and nobody has said which."""
    confirmed = set(known.sectors)
    if confirmed:
        return (confirmed.pop(), "value") if len(confirmed) == 1 else (None, "none")
    if known.read_sector not in (None, known.sector):
        return None, "none"
    return known.sector, "register"


def _first[T](sources: Sequence[Said[T]]) -> tuple[T | None, Basis]:
    """What the first source that says something says; None where that leaves it in doubt."""
    for basis, said in sources:
        if said:
            return (next(iter(said)), basis) if len(said) == 1 else (None, "none")
    return None, "none"


def _differ[T](sources: Sequence[Said[T]]) -> bool:
    return len({each for _, said in sources for each in said if each != ()}) > 1


def _of_each[T](texts: Iterable[str | None], rule: Callable[[str], T | None]) -> AbstractSet[T]:
    return {found for text in texts if text and (found := rule(text)) is not None}


def _sole_subject(text: str) -> str | None:
    """The one subject the text names, be it among other words."""
    named = subjects_named(text)
    return next(iter(named)) if len(named) == 1 else None


def _forms(text: str) -> tuple[str, ...] | None:
    return school_forms_of(text) or None


def _spans(spans: Sequence[Grades]) -> AbstractSet[Grades]:
    """The confirmed spans as the one they make together; as they are where a gap stays."""
    whole = joined(spans)
    return set(spans) if whole is None else {whole}


def _together(institutions: Sequence[str]) -> AbstractSet[tuple[str, ...]]:
    """The forms of all confirmed institutions; nothing where one of them names no form we know."""
    each = [school_forms_of(text) for text in institutions]
    if not each or not all(each):
        return frozenset()
    return {tuple(form for form in SCHOOL_FORMS if any(form in forms for forms in each))}


def _register_subjects(known: Known) -> AbstractSet[str]:
    """The subjects of the entries at the document's address: a key we do not know is no subject, but beside
    others another one than theirs."""
    found = {SEED_KEYS.get(key, key) for row in known.register if (key := row.subject_key) is not None}
    return found if len(found) > 1 else found & SUBJECT_KEYS


def _register_grades(known: Known) -> AbstractSet[Grades]:
    """Their grades, where both ends are named; one from before the first is how the seed says none."""
    return {
        (row.grade_from, row.grade_to)
        for row in known.register
        if row.grade_from is not None and row.grade_to is not None and row.grade_from > FIRST
    }
