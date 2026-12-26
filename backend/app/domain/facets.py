"""What a curriculum is counted by on the map - its subject, grades, stages and school forms -, told by rules
of what is known of its specification (plan M4 A1, V4); no model is asked.

Each fact by itself, of the first source that says it: set by hand (``human``), a value the editors confirmed
in the second layer (``value``), the words of its specification (``wording``), the register's seed
(``register``). A source that says two things of a fact leaves it in doubt: then nothing is said of it,
whatever a later source knows, since a wrong one would hide a gap on the map or make one (``none``). Of the
subject the wording may say more than one name does: where a text that is not the title of one subject names
another than the one found, that is a doubt too, and where it names the one the register says beside words no
list knows, the editors are told (``disagrees``). A subject and the group it belongs to are no two
(app/domain/subjects.py): the finer one of the words stands with the register's group, and of two of one group
the group is sure.

Grades of the first four years are none where the words speak of an upper level, a vocational school or a
certificate: there the counting begins anew.

The stages follow the grades, those set by hand too, and stand on their basis - on a value where the grades
are set by hand, so that ``human`` says of the stages alone that they were set themselves. Where no grades are
known they are those the words say (app/domain/stage_words.py), and of a Grundschule alone the first; nothing
where the grades are in doubt. Words that say another stage than the grades are a doubt about these. Of
another sector than school the stages are the sector's, on the word of the document's entry (``register``). A
subject and grades by rule are for school alone: a degree in physics is no school subject.

A change of these rules: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

import re
from collections.abc import Callable, Iterable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from itertools import combinations
from typing import Final, Literal

from app.domain.grades import (
    FIRST,
    SCHOOL_SECTOR,
    Grades,
    Stage,
    grades_in_doubt,
    grades_of,
    joined,
    of_germany,
    stages_of,
)
from app.domain.school_forms import SCHOOL_FORMS, school_forms_of
from app.domain.stage_words import stages_said
from app.domain.subjects import SEED_KEYS, SUBJECT_KEYS, group_of, meet, subject_of, subjects_named
from app.domain.text import folded

Basis = Literal["human", "value", "wording", "register", "none"]  # as the domain facet_basis has them
Fact = Literal["subject", "grades", "school_forms"]  # which may be told apart, as the column's check
NoneByHand = Literal["none"]
NONE: Final[NoneByHand] = "none"  # said by hand: there is no such fact, whatever the rules find
_FIRST_YEARS: Final = 4  # up to here a number may be the year of another school as well
_LATER_SCHOOL = re.compile(
    r"\b(?:(?:[a-z]+)?oberstufe|kursstufe|studienstufe|eingangsklasse|einfuehrungsphase|qualifikationsphase"
    r"|(?:berufs|abend)?kollegs?|fachschulen?|fachakademien?|abendschulen?|[a-z]*(?:schul)?abschluss|abitur"
    r"|ausbildungsjahr)\b"
)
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
    open_grades: bool = False  # a grade level confirmed that is no span: "from grade 7 on"
    institutions: tuple[str, ...] = ()
    register: tuple[RegisterRow, ...] = ()


@dataclass(frozen=True)
class Hand:
    """The facts set by hand; None for one that is not, ``NONE`` where it was said that there is none."""

    subject: str | None = None
    grades: Grades | NoneByHand | None = None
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
    disagrees: tuple[Fact, ...]  # that the editors should look at: the sources differ, and no hand settled it


def facets_of(known: Known, hand: Hand) -> Facets:
    """What the specification is told to be."""
    sector, sector_basis = _sector(known)
    school = sector == SCHOOL_SECTOR
    texts = [text for text in (known.field_text, known.title) if text]
    # a subject and grades are a school's
    subject, subject_basis, subject_differs = (
        _subject(known, texts, hand) if school else _by_hand(hand.subject)
    )
    span, grades_basis, grades_differ = _grades(known, texts, hand) if school else _by_hand(hand.grades)
    forms: list[Said[tuple[str, ...]]] = [
        ("value", _together(known.institutions)),
        ("wording", _of_each([*texts, known.institution_text], _forms)),
        ("register", {school_forms_of(row.school_form) for row in known.register if row.school_form}),
    ]
    told, forms_basis = _first(forms)
    if hand.school_forms is not None:
        told, forms_basis = hand.school_forms, "human"
    elif not told:
        forms_basis = "none"
    stages = () if sector is None else stages_of(sector, known.region, span, told or ())
    stages_basis: Basis = _by_rule(grades_basis) if school else sector_basis
    if hand.stages is not None:
        stages, stages_basis = hand.stages, "human"
    elif school and of_germany(known.region):
        in_words = stages_said([text for text in (*texts, known.time_text) if text], told or ())
        if stages:
            # the year an upper level begins with is of either stage
            other = bool(in_words) and not set(in_words or ()) & set(stages) and span != (10, 10)
            grades_differ = grades_differ or (other and hand.grades is None)
        elif not _in_doubt(known, texts):
            stages, stages_basis = in_words or (), "wording"
            if in_words is None and told == ("grundschule",):
                stages, stages_basis = ("primary",), _by_rule(forms_basis)
    if not stages and hand.stages is None:
        stages_basis = "none"
    differ: dict[Fact, bool] = {
        "subject": subject_differs,
        "grades": grades_differ,
        "school_forms": hand.school_forms is None and _differ(forms),
    }
    return Facets(
        subject, span, stages, told or (), subject_basis, grades_basis, stages_basis, forms_basis,
        tuple(fact for fact, differs in differ.items() if differs),
    )  # fmt: skip


def _by_rule(basis: Basis) -> Basis:
    """What a fact that follows from another stands on: it was not set by hand itself."""
    return "value" if basis == "human" else basis


def _in_doubt(known: Known, texts: Sequence[str]) -> bool:
    """Whether grades are spoken of that are no span: the stage may be told of a part of it."""
    return known.open_grades or any(grades_in_doubt(text) for text in (*texts, known.time_text) if text)


def _by_hand[T](said: T | NoneByHand | None) -> tuple[T | None, Basis, bool]:
    """A fact as a hand says it, which nothing disagrees with; none where it says nothing."""
    if said is None:
        return None, "none", False
    return (None if said == NONE else said), "human", False


def _subject(known: Known, texts: Sequence[str], hand: Hand) -> tuple[str | None, Basis, bool]:
    """The subject, what says it, and whether what is known speaks against itself."""
    if hand.subject is not None:
        return _by_hand(hand.subject)
    whole = {found for text in texts if (found := subject_of(text)) is not None}
    register = _register_subjects(known)
    # named beside other words, a subject is none by itself: only the register's word may stand with it
    basis: Basis = "wording" if whole else "register"
    said = whole or register
    # a text that is for one subject names no other: what stands beside is accounted for
    beside = [subjects_named(text) for text in texts if subject_of(text) is None]
    named = {key for keys in beside for key in keys}
    alone = {key for keys in beside if len(keys) == 1 for key in keys}
    if not said:
        return None, "none", not _agree(alone)
    if len({group_of(key) for key in said | named}) > 1:
        return None, "none", True
    # beside words no list knows the subject may be another: the editors are told
    differs = not _agree(said | named | register) or (not whole and bool(named))
    subject = next(iter(said))
    sure = len(said) == 1 and all(meet(subject, other) for other in named)
    return subject if sure else group_of(subject), basis, differs


def _agree(keys: AbstractSet[str]) -> bool:
    return all(meet(one, other) for one, other in combinations(keys, 2))


def _grades(known: Known, texts: Sequence[str], hand: Hand) -> tuple[Grades | None, Basis, bool]:
    if hand.grades is not None:
        return _by_hand(hand.grades)
    read = [text for text in (*texts, known.time_text, known.institution_text) if text]
    wording = _of_each([*texts, known.time_text], grades_of)
    if any(_later_school(text) for text in read):
        wording = {span for span in wording if span[1] > _FIRST_YEARS}
    sources: list[Said[Grades]] = [
        ("value", _spans(known.grade_spans)), ("wording", wording), ("register", _register_grades(known)),
    ]  # fmt: skip
    span, basis = (None, "none") if known.open_grades else _first(sources)
    return span, basis, _differ(sources)


def _later_school(text: str) -> bool:
    """Whether the text speaks of a school that counts its years anew."""
    return _LATER_SCHOOL.search(folded(text)) is not None or "berufliche" in school_forms_of(text)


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
