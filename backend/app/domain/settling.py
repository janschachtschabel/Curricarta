"""What a draft lacks of its work, issuer and edition, proposed to the editors (plan M4 A2), without a model.

The document's IRI is made of these when it is frozen, for good. So a proposal says nothing where it is not
sure, and ``unsure`` says why there is no work.

A work is told by its country, subject, school form and grades - the stages only where no grades are known,
since a country may have a plan of its own for each grade. One that is there is proposed where it is named by
just that, and no other work of the country may be the draft's: one whose name says the subject, or its group,
and no other form or grades. A name without a school form decides nothing, as the one may be the grammar
school's and the other the comprehensive's. Where no such work is there, a new one is proposed.

No work is proposed where a title - the document's, its edition's, a curriculum's - says more than the work
and the edition would (app/domain/accounted.py): two confessions, two courses are two works. Of a work told by
its stage the time says it too: the Einführungsphase is not the Oberstufe. The editors get the name such a
work would have but for that, ``unfinished``: to be gone on with, never to be taken as it is. Nor is one that
holds a document of such a title or of another edition: an old plan and a new one may be one curriculum or
two.

A draft that has a work of a country it is not for is proposed one as if it had none; that is for the editors
to set at the document, and is held against no other draft.

``settled`` holds the proposals of one list against each other: two drafts of one edition that get the same
new work name each other, so that the second takes the work made for the first; two that may be of one work,
or get one but not by the same edition, get none.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, Literal
from uuid import UUID

from app.domain.accounted import Account, names_another_school, says_more, says_part
from app.domain.facets import Facets
from app.domain.iris import names_part
from app.domain.standing import Missing
from app.domain.work_names import WorkName, may_be_one, names_of, read_short

Unsure = Literal["region", "subject", "grades", "school_forms", "variant", "similar"]
OF_THE_WORK: Final[frozenset[Missing]] = frozenset({"work", "region", "short_title"})
_YEAR = re.compile(r"\b(?:19|20)[0-9]{2}\b")


@dataclass(frozen=True)
class Draft:
    missing: frozenset[Missing]
    regions: tuple[str, ...]  # its own, ISO 3166
    title: str | None
    valid_from: str | None  # as the document gives them: a date, a month or a year
    issued: str | None
    issuers: tuple[str, ...]  # what the other documents made of its file name
    edition: str | None = None  # its own
    work_id: UUID | None = None  # its own: one that names nothing
    titles: tuple[str, ...] = ()  # its own and its curricula's, with their fields
    schools: tuple[str, ...] = ()  # what else is said of the schools they are for
    times: tuple[str, ...] = ()  # and of their time
    elsewhere: bool = False  # its work is of a country it is not for: proposed one anew


@dataclass(frozen=True)
class KnownWork:
    id: UUID
    title: str
    region: str | None
    short_title: str | None
    editions: tuple[str | None, ...] = ()  # of its documents; None for one whose edition nobody knows
    titles: tuple[str, ...] = ()  # of its documents, as a draft's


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
    unfinished: WorkProposal | None = None  # what a work of its own is to be called and more: no proposal


class Works:
    """The works there are, asked for those that may be a draft's: each name of one is read once, however many
    drafts a list has."""

    def __init__(self, works: Iterable[KnownWork]) -> None:
        self._named: dict[str | None, list[tuple[KnownWork, list[WorkName]]]] = {}
        for work in works:
            self._named.setdefault(work.region, []).append((work, names_of(work.title, work.short_title)))
        self._asked: dict[tuple[str, WorkName], list[KnownWork]] = {}

    def like(self, region: str, name: WorkName) -> list[KnownWork]:
        if (found := self._asked.get((region, name))) is None:
            found = self._asked[region, name] = [
                work
                for work, others in self._named.get(region, ())
                if any(may_be_one(name, other) for other in others)
            ]
        return found


def propose(draft: Draft, facets: Sequence[Facets], works: Works) -> Proposal:
    """What the draft lacks, of what is known of its curricula and the ``works`` there are."""
    said = _work(draft, facets, works) if draft.elsewhere or draft.missing & OF_THE_WORK else Proposal()
    issuer = draft.issuers[0] if len(draft.issuers) == 1 and names_part(draft.issuers[0]) else None
    return replace(
        said,
        issuer=issuer if "issuer" in draft.missing else None,
        edition=_year(draft) if "edition" in draft.missing else None,
    )


def edition_of(draft: Draft) -> str | None:
    """The edition it has, else the one proposed."""
    return draft.edition or _year(draft)


def settled(proposals: Mapping[UUID, Proposal], editions: Mapping[UUID, str | None]) -> dict[UUID, Proposal]:
    """The proposals of one list, by its drafts, held against each other as above; ``editions``: each
    draft's."""
    new: dict[tuple[str, WorkName], list[UUID]] = {}
    there: dict[UUID, list[UUID]] = {}
    for draft, proposal in proposals.items():
        if proposal.work is not None and proposal.work.work_id is not None:
            there.setdefault(proposal.work.work_id, []).append(draft)
        elif proposal.work is not None:
            name = read_short(proposal.work.short_title)
            assert name is not None  # noqa: S101 - as ``_work`` made it
            new.setdefault((proposal.work.region, name), []).append(draft)
    told = dict(proposals)
    for (region, name), drafts in new.items():
        others = [
            draft
            for (where, theirs), of_them in new.items()
            if where == region and theirs != name and may_be_one(name, theirs)
            for draft in of_them
        ]
        if len(drafts) == 1 and not others:
            continue
        sure = bool(name.forms) and not others and _one_edition(drafts, editions)
        for draft in drafts:
            near = tuple(other for other in (*drafts, *others) if other != draft)
            told[draft] = replace(told[draft], same_work=near) if sure else _none_beside(told[draft], near)
    for work, drafts in there.items():
        if len(drafts) > 1 and not _one_edition(drafts, editions):
            for draft in drafts:
                near = tuple(other for other in drafts if other != draft)
                told[draft] = replace(_none_beside(told[draft], near), similar_works=(work,))
    return told


def _one_edition(drafts: Sequence[UUID], editions: Mapping[UUID, str | None]) -> bool:
    """Whether the drafts are all of one edition, and it is known."""
    found = {editions[draft] for draft in drafts}
    return len(found) == 1 and None not in found


def _none_beside(proposal: Proposal, drafts: tuple[UUID, ...]) -> Proposal:
    return replace(proposal, work=None, unsure=("similar",), same_work=drafts)


def _work(draft: Draft, facets: Sequence[Facets], works: Works) -> Proposal:
    unsure: list[Unsure] = [] if len(draft.regions) == 1 else ["region"]
    unsure += _in_doubt(facets)
    if unsure:
        return Proposal(unsure=tuple(unsure))
    [region], one = draft.regions, facets[0]
    assert one.subject is not None  # noqa: S101 - else in doubt
    name = WorkName(one.subject, one.school_forms, one.grades, () if one.grades else one.stages)
    edition = edition_of(draft)
    years = set(_YEAR.findall(edition or ""))
    account = Account(
        region,
        one.subject,
        one.school_forms,
        one.grades,
        one.stages,
        years.pop() if len(years) == 1 else None,
    )
    # its own names nothing: only another helps, whatever this one is called
    similar = [work for work in works.like(region, name) if work.id != draft.work_id]
    new = WorkProposal(None, name.title, region, name.short_title)
    told = (*draft.titles, edition or "", *(() if name.grades else draft.times))
    if any(says_more(said, account) for said in told) or any(
        names_another_school(said, account.forms) or says_part(said, account) for said in draft.schools
    ):
        return Proposal(unsure=("variant",), similar_works=tuple(work.id for work in similar), unfinished=new)
    if not similar:
        return Proposal(work=new)
    if (
        len(similar) == 1 and name.forms and similar[0].short_title == name.short_title
        and set(similar[0].editions) <= ({edition} if edition else set())
        and not any(says_more(title, account) for title in (similar[0].title, *similar[0].titles))
    ):  # fmt: skip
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


def _year(draft: Draft) -> str | None:
    """The one year the document's dates name, unless its title names another."""
    years = {date[:4] for date in (draft.valid_from, draft.issued) if date}
    if len(years) != 1 or not set(_YEAR.findall(draft.title or "")) <= years:
        return None
    return years.pop()
