"""What a draft lacks of its work, issuer and edition, proposed to the editors (plan M4 A2), without a model.

The document's IRI is made of these when it is frozen, for good. So a proposal says nothing where it is not
sure, and ``unsure`` says why there is no work.

A work is told by its country, subject, school form and grades - the stages only where no grades are known,
since a country may have a plan of its own for each grade. One that is there is proposed where it is named by
just that, and no other work of the country may be the draft's: one whose name says the subject, or its group,
and no other form or grades. A name without a school form decides nothing, as the one may be the grammar
school's and the other the comprehensive's. Where no such work is there, a new one is proposed.

``settled`` holds the proposals of one list against each other: two drafts that get the same new work name
each other, so that the second takes the work made for the first; two that may be of one work get none.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, Literal
from uuid import UUID

from app.domain.facets import Facets
from app.domain.grades import STAGES, Grades, Stage, grades_of
from app.domain.iris import names_part
from app.domain.school_forms import SCHOOL_FORMS, school_forms_of
from app.domain.standing import Missing
from app.domain.subjects import SUBJECT_KEYS, SUBJECTS, meet, subjects_named

Unsure = Literal["region", "subject", "grades", "school_forms", "similar"]
OF_THE_WORK: Final[frozenset[Missing]] = frozenset({"work", "region", "short_title"})
_FORMS: Final = {
    "grundschule": "Grundschule", "hauptschule": "Hauptschule", "realschule": "Realschule",
    "mehrere-bildungsgaenge": "Schule mit mehreren Bildungsgängen", "gesamtschule": "Gesamtschule",
    "gymnasium": "Gymnasium", "foerderschule": "Förderschule", "berufliche": "Berufliche Schule",
}  # fmt: skip
_STAGES: Final[dict[Stage, tuple[str, str]]] = {  # each with its part of a short title
    "early": ("elementar", "Elementarbereich"),
    "primary": ("primar", "Primarstufe"),
    "lower_secondary": ("sek-1", "Sekundarstufe I"),
    "upper_secondary": ("sek-2", "Sekundarstufe II"),
    "vocational": ("beruf", "Berufliche Bildung"),
    "higher": ("hochschule", "Hochschule"),
    "continuing": ("weiterbildung", "Weiterbildung"),
}
_SUBJECTS: Final = {subject.key: subject.name for subject in SUBJECTS}


def _one_of(keys: Iterable[str]) -> str:
    return "(?:" + "|".join(sorted(map(re.escape, keys), key=len, reverse=True)) + ")"


_STAGE: Final = _one_of(part for part, _ in _STAGES.values())
_SHORT = re.compile(
    rf"(?P<subject>{_one_of(SUBJECT_KEYS)})(?P<forms>(?:-{_one_of(SCHOOL_FORMS)})*)"
    rf"-(?:(?P<first>[0-9]+)(?:-(?P<last>[0-9]+))?|(?P<stages>{_STAGE}(?:-{_STAGE})*))"
)
_YEAR = re.compile(r"\b(?:19|20)[0-9]{2}\b")


@dataclass(frozen=True)
class Draft:
    missing: frozenset[Missing]
    regions: tuple[str, ...]  # its own, ISO 3166
    title: str | None
    valid_from: str | None  # as the document gives them: a date, a month or a year
    issued: str | None
    issuers: tuple[str, ...]  # what the other documents made of its file name


@dataclass(frozen=True)
class KnownWork:
    id: UUID
    title: str
    region: str | None
    short_title: str | None


@dataclass(frozen=True)
class WorkProposal:
    work_id: UUID | None  # None: one to be made of what follows
    title: str
    region: str
    short_title: str


@dataclass(frozen=True)
class Proposal:
    work: WorkProposal | None = None
    issuer: str | None = None
    edition: str | None = None
    unsure: tuple[Unsure, ...] = ()  # why no work is proposed, where the draft lacks one
    similar_works: tuple[UUID, ...] = ()  # works that may be the draft's
    same_work: tuple[UUID, ...] = ()  # drafts of the list that get the same new work, or may be of one


@dataclass(frozen=True)
class _Name:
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


class Works:
    """The works there are, asked for those that may be a draft's: each name of one is read once, however many
    drafts a list has."""

    def __init__(self, works: Iterable[KnownWork]) -> None:
        self._named: dict[str | None, list[tuple[KnownWork, list[_Name]]]] = {}
        for work in works:
            self._named.setdefault(work.region, []).append((work, _names_of(work)))
        self._asked: dict[tuple[str, _Name], list[KnownWork]] = {}

    def like(self, region: str, name: _Name) -> list[KnownWork]:
        if (found := self._asked.get((region, name))) is None:
            found = self._asked[region, name] = [
                work
                for work, others in self._named.get(region, ())
                if any(_may_be_one(name, other) for other in others)
            ]
        return found


def propose(draft: Draft, facets: Sequence[Facets], works: Works) -> Proposal:
    """What the draft lacks, of what is known of its curricula and the ``works`` there are."""
    said = _work(draft, facets, works) if draft.missing & OF_THE_WORK else Proposal()
    issuer = draft.issuers[0] if len(draft.issuers) == 1 and names_part(draft.issuers[0]) else None
    return replace(
        said,
        issuer=issuer if "issuer" in draft.missing else None,
        edition=_year(draft) if "edition" in draft.missing else None,
    )


def settled(proposals: Mapping[UUID, Proposal]) -> dict[UUID, Proposal]:
    """The proposals of one list, by its drafts, held against each other as above."""
    new: dict[tuple[str, _Name], list[UUID]] = {}
    for draft, proposal in proposals.items():
        if proposal.work is not None and proposal.work.work_id is None:
            name = _read(proposal.work.short_title)
            assert name is not None  # noqa: S101 - as ``_work`` made it
            new.setdefault((proposal.work.region, name), []).append(draft)
    told = dict(proposals)
    for (region, name), drafts in new.items():
        others = [
            draft
            for (where, theirs), of_them in new.items()
            if where == region and theirs != name and _may_be_one(name, theirs)
            for draft in of_them
        ]
        if len(drafts) == 1 and not others:
            continue
        for draft in drafts:
            near = tuple(other for other in (*drafts, *others) if other != draft)
            told[draft] = (
                replace(told[draft], same_work=near)
                if name.forms and not others
                else replace(told[draft], work=None, unsure=("similar",), same_work=near)
            )
    return told


def _work(draft: Draft, facets: Sequence[Facets], works: Works) -> Proposal:
    unsure: list[Unsure] = [] if len(draft.regions) == 1 else ["region"]
    unsure += _in_doubt(facets)
    if unsure:
        return Proposal(unsure=tuple(unsure))
    [region], one = draft.regions, facets[0]
    assert one.subject is not None  # noqa: S101 - else in doubt
    name = _Name(one.subject, one.school_forms, one.grades, () if one.grades else one.stages)
    similar = works.like(region, name)
    if not similar:
        return Proposal(work=WorkProposal(None, name.title, region, name.short_title))
    if len(similar) == 1 and name.forms and similar[0].short_title == name.short_title:
        return Proposal(work=WorkProposal(similar[0].id, similar[0].title, region, name.short_title))
    return Proposal(unsure=("similar",), similar_works=tuple(work.id for work in similar))


def _in_doubt(facets: Sequence[Facets]) -> list[Unsure]:
    """The facts a work is told by that the curricula leave open, or tell differently."""
    if not facets:
        return ["subject"]
    doubted = {fact for each in facets for fact in each.disagrees}
    unsure: list[Unsure] = []
    if "subject" in doubted or facets[0].subject is None or len({each.subject for each in facets}) > 1:
        unsure.append("subject")
    spans = {(each.grades, each.stages) for each in facets}
    if "grades" in doubted or (None, ()) in spans or len(spans) > 1:
        unsure.append("grades")
    if "school_forms" in doubted or len({each.school_forms for each in facets}) > 1:
        unsure.append("school_forms")
    return unsure


def _read(short_title: str) -> _Name | None:
    """What a short title made here says; None for another."""
    found = _SHORT.fullmatch(short_title)
    if found is None:
        return None
    first, last, stages = found["first"], found["last"], found["stages"]
    return _Name(
        found["subject"],
        tuple(form for form in SCHOOL_FORMS if f"-{form}-" in f"{found['forms']}-"),
        None if first is None else (int(first), int(last or first)),
        tuple(stage for stage in STAGES if stages and f"-{_STAGES[stage][0]}-" in f"-{stages}-"),
    )


def _names_of(work: KnownWork) -> list[_Name]:
    """What the work may be told by: its short title made here, else each subject its names say."""
    short = work.short_title or ""
    if (made := _read(short)) is not None:
        return [made]
    subjects = subjects_named(work.title) | subjects_named(short.replace("-", " "))
    forms, grades = school_forms_of(work.title), grades_of(work.title)
    return [_Name(subject, forms, grades, ()) for subject in subjects]


def _may_be_one(one: _Name, other: _Name) -> bool:
    """Whether nothing says that the two are different works."""
    if not meet(one.subject, other.subject):
        return False
    if one.forms and other.forms and not set(one.forms) & set(other.forms):
        return False
    if one.grades and other.grades:
        return one.grades[0] <= other.grades[1] and other.grades[0] <= one.grades[1]
    return not (one.stages and other.stages) or bool(set(one.stages) & set(other.stages))


def _year(draft: Draft) -> str | None:
    """The one year the document's dates name, unless its title names another."""
    years = {date[:4] for date in (draft.valid_from, draft.issued) if date}
    if len(years) != 1 or not set(_YEAR.findall(draft.title or "")) <= years:
        return None
    return years.pop()
