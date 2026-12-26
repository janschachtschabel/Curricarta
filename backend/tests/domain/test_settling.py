"""What is proposed for a draft short of its work, issuer or edition (plan M4 A2, app/domain/settling.py):
only what is sure, since a wrong work or year would be frozen for good."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

import pytest

from app.domain.facets import Facets
from app.domain.settling import Draft, KnownWork, Proposal, WorkProposal, Works
from app.domain.settling import propose as propose_of
from app.domain.settling import settled as settled_of
from app.domain.standing import Missing

ALL: frozenset[Missing] = frozenset({"work", "issuer", "edition"})
DRAFT = Draft(missing=ALL, regions=("DE-NW",), title="Kernlehrplan Physik", valid_from=None, issued="2019-06",
              issuers=())  # fmt: skip
PHYSICS = Facets(
    subject="physik", grades=(5, 10), stages=("lower_secondary",), school_forms=("gymnasium",),
    subject_basis="wording", grades_basis="wording", stages_basis="wording", forms_basis="wording",
    disagrees=(),
)  # fmt: skip
NEW = WorkProposal(None, "Physik, Gymnasium, Klassen 5 bis 10", "DE-NW", "physik-gymnasium-5-10")


def propose(draft: Draft, facets: Sequence[Facets], works: Iterable[KnownWork]) -> Proposal:
    return propose_of(draft, facets, Works(works))


def settled(proposals: dict[UUID, Proposal]) -> dict[UUID, Proposal]:
    """Of drafts of one year."""
    return settled_of(proposals, dict.fromkeys(proposals, "2019"))


def a_work(
    number: int, short: str | None, title: str = "Lehrplan", region: str | None = "DE-NW"
) -> KnownWork:
    return KnownWork(UUID(int=number), title, region, short)


def work_of(facets: Facets = PHYSICS, *works: KnownWork, **draft: Any) -> WorkProposal | None:
    return propose(replace(DRAFT, **draft), [facets], works).work


def test_a_new_work_is_proposed_of_the_land_the_subject_and_the_stage() -> None:
    assert propose(DRAFT, [PHYSICS], []) == Proposal(work=NEW, edition="2019")


@pytest.mark.parametrize(
    ("facts", "title", "short"),
    [
        ({"grades": (8, 8)}, "Physik, Gymnasium, Klasse 8", "physik-gymnasium-8"),
        ({"school_forms": ()}, "Physik, Klassen 5 bis 10", "physik-5-10"),
        ({"grades": None, "stages": ("lower_secondary", "upper_secondary")},
         "Physik, Gymnasium, Sekundarstufe I und Sekundarstufe II", "physik-gymnasium-sek-i-sek-ii"),
        ({"school_forms": ("realschule", "gesamtschule")},
         "Physik, Realschule/Gesamtschule, Klassen 5 bis 10", "physik-realschule-gesamtschule-5-10"),
        ({"subject": "franzoesisch"}, "Französisch, Gymnasium, Klassen 5 bis 10",
         "franzoesisch-gymnasium-5-10"),
    ],
)  # fmt: skip
def test_a_new_work_is_named_by_what_is_known(facts: dict[str, Any], title: str, short: str) -> None:
    made = work_of(replace(PHYSICS, **facts))

    assert made is not None
    assert (made.title, made.short_title) == (title, short)


@pytest.mark.parametrize(
    ("facts", "draft", "unsure"),
    [
        ({"subject": None}, {}, ("subject",)),
        ({"disagrees": ("subject",)}, {}, ("subject",)),
        ({"grades": None, "stages": ()}, {}, ("grades",)),
        ({"disagrees": ("grades",)}, {}, ("grades",)),
        ({"disagrees": ("school_forms",)}, {}, ("school_forms",)),
        ({}, {"regions": ()}, ("region",)),
        ({}, {"regions": ("DE-NW", "DE-BY")}, ("region",)),
        ({"subject": None, "disagrees": ("grades",)}, {"regions": ()}, ("region", "subject", "grades")),
    ],
)
def test_no_work_is_proposed_where_a_fact_it_is_made_of_is_in_doubt(
    facts: dict[str, Any], draft: dict[str, Any], unsure: tuple[str, ...]
) -> None:
    said = propose(replace(DRAFT, **draft), [replace(PHYSICS, **facts)], [])

    assert (said.work, said.unsure) == (None, unsure)


def test_no_work_is_proposed_for_curricula_that_differ_or_for_none() -> None:
    other = replace(PHYSICS, subject="chemie", grades=(7, 10))

    assert propose(DRAFT, [PHYSICS, PHYSICS], []).work == NEW
    assert propose(DRAFT, [PHYSICS, other], []).unsure == ("subject", "grades")
    assert propose(DRAFT, [], []).unsure == ("subject",)


def test_a_work_that_is_there_is_proposed_by_land_and_short_title() -> None:
    there = a_work(1, "physik-gymnasium-5-10", "Physik am Gymnasium")
    elsewhere = a_work(2, "physik-gymnasium-5-10", region="DE-BY")

    assert work_of(PHYSICS, there, elsewhere) == WorkProposal(
        there.id, "Physik am Gymnasium", "DE-NW", "physik-gymnasium-5-10"
    )
    assert work_of(PHYSICS, elsewhere) == NEW


@pytest.mark.parametrize(
    "works",
    [
        [a_work(1, "lp-physik", "Lehrplan")],  # named by hand: the short title names the subject
        [a_work(1, "nw-19", "Kernlehrplan Physik")],  # or the title
        [a_work(1, None, "Kernlehrplan Physik")],
        [a_work(1, "physik-gymnasium-5-9")],  # perhaps the edition before
        [a_work(1, "physik-5-10")],  # of a form nobody named
        [a_work(1, "physik-gymnasium-sek-i")],
        [a_work(1, "physik-gymnasium-5-10"), a_work(2, "physik-gymnasium-5-10")],  # two: which?
        [a_work(1, "physik-gymnasium-5-10"), a_work(2, "lp-physik")],
    ],
)
def test_beside_a_work_that_may_be_the_draft_s_none_is_proposed_and_they_are_told(
    works: list[KnownWork],
) -> None:
    said = propose(DRAFT, [PHYSICS], works)

    assert (said.work, said.unsure) == (None, ("similar",))
    assert said.similar_works == tuple(work.id for work in works)


@pytest.mark.parametrize(
    "work",
    [
        a_work(1, "physik-realschule-5-10"),
        a_work(1, "physik-gymnasium-11-13"),
        a_work(1, "chemie-gymnasium-5-10"),
        a_work(1, "lp", "Lehrplan Physik Realschule"),
        a_work(1, "lp", "Lehrplan Physik Klassen 11-13"),
        a_work(1, "philosophie-ethik-gymnasium-5-10"),
        a_work(1, "lp-physik", region=None),
    ],
)
def test_a_work_of_another_subject_form_or_grades_is_no_doubt(work: KnownWork) -> None:
    assert work_of(PHYSICS, work) == NEW


def test_a_work_of_the_subject_s_group_is_a_doubt() -> None:
    politics = replace(PHYSICS, subject="politik")

    assert propose(DRAFT, [politics], [a_work(1, "politik-wirtschaft-gymnasium-5-10")]).unsure == ("similar",)


def test_a_work_that_names_no_school_form_is_not_proposed_for_a_draft_that_names_none() -> None:
    # the one may be the grammar school's, the other the comprehensive's
    said = propose(DRAFT, [replace(PHYSICS, school_forms=())], [a_work(1, "physik-5-10")])

    assert (said.work, said.unsure) == (None, ("similar",))


@pytest.mark.parametrize(
    ("valid_from", "issued", "title", "edition"),
    [
        ("2020-08-01", None, None, "2020"),
        (None, "2019", "Lehrplan 2019", "2019"),
        ("2019-08", "2019-06-23", None, "2019"),
        ("2020-08-01", "2019-06-23", None, None),  # which of them the edition is named by nobody says
        (None, "2019", "Kernlehrplan 2014", None),
        (None, "2019", "Lehrplan 120190", "2019"),
        (None, None, "Lehrplan 2019", None),
    ],
)
def test_the_edition_is_the_one_year_the_document_states(
    valid_from: str | None, issued: str | None, title: str | None, edition: str | None
) -> None:
    draft = replace(DRAFT, valid_from=valid_from, issued=issued, title=title)

    assert propose(draft, [PHYSICS], []).edition == edition


def test_the_issuer_is_the_one_the_other_documents_of_the_file_name() -> None:
    said = {
        issuers: propose(replace(DRAFT, issuers=issuers), [PHYSICS], []).issuer
        for issuers in ((), ("Ministerium",), ("Amt", "Ministerium"), ("\u2022",))
    }

    # one that names nothing would leave the draft short of it still
    assert said == {
        (): None, ("Ministerium",): "Ministerium", ("Amt", "Ministerium"): None, ("\u2022",): None,
    }  # fmt: skip


def test_what_the_draft_has_is_not_proposed() -> None:
    draft = replace(DRAFT, issuers=("Ministerium",))

    assert propose(replace(draft, missing=frozenset({"edition"})), [PHYSICS], []) == Proposal(edition="2019")
    assert propose(replace(draft, missing=frozenset({"issuer"})), [PHYSICS], []) == Proposal(
        issuer="Ministerium"
    )
    # a work without a country or a short title names nothing: another takes its place
    for lacking in ("region", "short_title"):
        assert propose(replace(draft, missing=frozenset({lacking})), [PHYSICS], []) == Proposal(work=NEW)


def test_drafts_of_one_new_work_name_each_other() -> None:
    one, two, other = UUID(int=1), UUID(int=2), UUID(int=3)
    chemistry = replace(PHYSICS, subject="chemie")
    said = settled({
        one: propose(DRAFT, [PHYSICS], []),
        two: propose(DRAFT, [PHYSICS], []),
        other: propose(DRAFT, [chemistry], []),
    })  # fmt: skip

    assert [said[each].work == NEW for each in (one, two)] == [True, True]
    assert {each: proposal.same_work for each, proposal in said.items()} == {
        one: (two,), two: (one,), other: (),
    }  # fmt: skip


def test_two_drafts_of_a_work_that_is_there_are_no_doubt() -> None:
    there = a_work(1, "physik-gymnasium-5-10")
    said = settled({UUID(int=n): propose(DRAFT, [PHYSICS], [there]) for n in (1, 2)})

    assert [proposal.work and proposal.work.work_id for proposal in said.values()] == [there.id] * 2
    assert {proposal.same_work for proposal in said.values()} == {()}


@pytest.mark.parametrize(
    "facts",
    [
        ({"school_forms": ()}, {"school_forms": ()}),  # alike, and of a form neither names
        ({}, {"school_forms": ()}),
        ({}, {"grades": (5, 9)}),  # an edition before, perhaps
    ],
)
def test_two_drafts_that_may_be_of_one_new_work_get_none(facts: tuple[dict[str, Any], ...]) -> None:
    one, two = UUID(int=1), UUID(int=2)
    said = settled(
        {
            each: propose(DRAFT, [replace(PHYSICS, **given)], [])
            for each, given in zip((one, two), facts, strict=True)
        }
    )

    assert {each: (said[each].work, said[each].unsure, said[each].same_work) for each in said} == {
        one: (None, ("similar",), (two,)), two: (None, ("similar",), (one,)),
    }  # fmt: skip
    assert said[one].edition == "2019"  # what else is sure stays


def test_drafts_of_two_lands_are_not_of_one_work() -> None:
    said = settled({
        UUID(int=1): propose(DRAFT, [PHYSICS], []),
        UUID(int=2): propose(replace(DRAFT, regions=("DE-BY",)), [PHYSICS], []),
        UUID(int=3): propose(replace(DRAFT, regions=("DE-HE",)), [replace(PHYSICS, grades=(5, 9))], []),
    })  # fmt: skip

    assert [proposal.same_work for proposal in said.values()] == [(), (), ()]
