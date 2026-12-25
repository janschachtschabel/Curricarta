"""A work told by its stage where nobody knows the grades (plan M4 A2): one with grades and one with the
stage alone are never the same without a person, and what the time says beyond the stage counts."""

from dataclasses import replace
from uuid import UUID

import pytest

from app.domain.settling import KnownWork, Works, propose, settled
from tests.domain.test_settling_apart import ONE, TWO, a_draft, told

TITLE = "Physik, Gymnasium, Sekundarstufe I"
SEK_I = told("physik")


def there(short: str, title: str = "Lehrplan") -> KnownWork:
    return KnownWork(UUID(int=9), title, "DE-NW", short)


@pytest.mark.parametrize(
    ("facets", "title", "short"),
    [
        (SEK_I, "Kernlehrplan Physik für das Gymnasium, Sekundarstufe I", "physik-gymnasium-sek-i"),
        (replace(SEK_I, stages=("upper_secondary",)), "Physik, gymnasiale Oberstufe",
         "physik-gymnasium-sek-ii"),
        (replace(SEK_I, stages=("lower_secondary", "upper_secondary")),
         "Kernlehrplan Physik, Sekundarstufen I und II", "physik-gymnasium-sek-i-sek-ii"),
        (replace(SEK_I, stages=("primary", "lower_secondary"), school_forms=("gesamtschule",)),
         "Kernlehrplan Physik, Primar- und Sekundarstufe I", "physik-gesamtschule-primar-sek-i"),
        (told("mathematik", forms=("grundschule",), stage="primary"), "Lehrplan Mathematik, Grundschule",
         "mathematik-grundschule-primar"),
    ],
)  # fmt: skip
def test_the_stage_stands_where_the_grades_would(facets: object, title: str, short: str) -> None:
    said = propose(a_draft(title), [facets], Works([]))  # type: ignore[list-item]

    assert said.work is not None, said
    assert (said.work.short_title, said.unsure) == (short, ())
    # and the work made of it is known again
    again = propose(a_draft(title), [facets], Works([there(short, said.work.title)]))  # type: ignore[list-item]
    assert again.work is not None and again.work.work_id == UUID(int=9)


@pytest.mark.parametrize("graded", ["physik-gymnasium-5-10", "physik-gymnasium-7", "physik-gymnasium-10-12"])
def test_a_plan_with_grades_and_one_with_the_stage_alone_are_not_the_same_unseen(graded: str) -> None:
    said = propose(a_draft("Physik"), [SEK_I], Works([there(graded)]))
    assert (said.work, said.unsure, said.similar_works) == (None, ("similar",), (UUID(int=9),))

    first, last = (int(part) for part in (graded.split("-")[2], graded.split("-")[-1]))
    of_grades = propose(
        a_draft("Physik"), [told("physik", first, last)], Works([there("physik-gymnasium-sek-i")])
    )
    assert (of_grades.work, of_grades.unsure) == (None, ("similar",))


def test_nor_are_two_drafts_of_one_list() -> None:
    drafts = {ONE: told("physik", 5, 10), TWO: SEK_I}
    said = settled(
        {each: propose(a_draft("Physik"), [facets], Works([])) for each, facets in drafts.items()},
        dict.fromkeys(drafts, "2019"),
    )

    assert [(each.work, each.unsure, each.same_work) for each in said.values()] == [
        (None, ("similar",), (TWO,)), (None, ("similar",), (ONE,)),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("graded", "stage"),
    [
        ("5-10", "upper_secondary"),
        ("11-13", "lower_secondary"),
        ("7-10", "primary"),
        ("1-4", "lower_secondary"),
        ("4", "lower_secondary"),
    ],
)
def test_grades_of_another_stage_are_another_work(graded: str, stage: str) -> None:
    said = propose(
        a_draft("Physik"), [told("physik", stage=stage)], Works([there(f"physik-gymnasium-{graded}")])
    )

    assert said.work is not None and said.work.work_id is None


@pytest.mark.parametrize("graded", ["10", "10-12", "11", "5-12"])
def test_the_year_an_upper_level_begins_with_may_be_its_own(graded: str) -> None:
    upper = told("physik", stage="upper_secondary")

    assert propose(a_draft("Physik"), [upper], Works([there(f"physik-gymnasium-{graded}")])).unsure == (
        "similar",
    )


@pytest.mark.parametrize("time", ["Einführungsphase der gymnasialen Oberstufe", "Oberstufe, 2. Halbjahr"])
def test_the_time_that_says_more_than_the_stage_leaves_none(time: str) -> None:
    upper = told("physik", stage="upper_secondary")

    assert propose(a_draft("Physik", times=(time,)), [upper], Works([])).unsure == ("variant",)
    assert propose(a_draft("Physik", times=("gymnasiale Oberstufe",)), [upper], Works([])).work
    # beside known grades it is told by them
    assert propose(a_draft("Physik", times=(time,)), [told("physik", 11, 11)], Works([])).work


@pytest.mark.parametrize("schools", ["Gymnasium, Qualifikationsphase", "Mittelstufe des Gymnasiums"])
def test_so_does_a_part_of_the_stage_named_at_the_schools(schools: str) -> None:
    assert propose(a_draft("Physik", schools=(schools,)), [SEK_I], Works([])).unsure == ("variant",)
    assert propose(a_draft("Physik", schools=("Gymnasium, Sekundarstufe I",)), [SEK_I], Works([])).work
    assert propose(a_draft("Physik", schools=(schools,)), [told("physik", 7, 8)], Works([])).work


def test_a_title_for_both_levels_says_more_than_one() -> None:
    for facets in (SEK_I, told("physik", 5, 10)):
        said = propose(a_draft("Physik, Sekundarstufen I und II"), [facets], Works([]))
        assert said.unsure == ("variant",)


def test_a_title_that_says_more_gets_a_name_to_be_finished_and_no_work() -> None:
    similar = there("physik-gymnasium-sek-i")
    said = propose(a_draft("Physik, Leistungskurs"), [SEK_I], Works([similar]))

    assert (said.work, said.unsure, said.similar_works) == (None, ("variant",), (similar.id,))
    assert said.unfinished is not None
    assert (said.unfinished.title, said.unfinished.short_title) == (TITLE, "physik-gymnasium-sek-i")
    # where the facts are in doubt there is nothing to begin with, and beside a proposal nothing to finish
    assert propose(a_draft("Physik"), [replace(SEK_I, subject=None)], Works([])).unfinished is None
    assert propose(a_draft("Physik"), [SEK_I], Works([])).unfinished is None
    assert propose(a_draft("Physik"), [SEK_I], Works([there("physik-5-10")])).unfinished is None


@pytest.mark.parametrize(
    "title",
    ["Lehrplan Physik, gültig bis 2019", "Lehrplan Physik (bis 31.7.2019)", "Physik, gültig bis Juli 2019",
     "Physik, gültig bis zum 31.7.2019", "Physik bis Ende 2019", "Physik 2015 bis 2019"],
)  # fmt: skip
def test_the_year_a_plan_ends_with_is_not_its_edition(title: str) -> None:
    assert propose(a_draft(title), [SEK_I], Works([])).unsure == ("variant",)


@pytest.mark.parametrize(
    "title", ["Lehrplan Physik, gültig ab 2019", "Physik, gültig ab 1.8.2019", "Physik, Stand Juli 2019"]
)
def test_the_year_it_begins_with_is(title: str) -> None:
    assert propose(a_draft(title), [SEK_I], Works([])).work


def test_a_realschule_plus_is_no_realschule() -> None:
    plain, plus = (told("physik", 5, 10, forms=(form,)) for form in ("realschule", "mehrere-bildungsgaenge"))

    assert propose(a_draft("Lehrplan Physik, Realschule+"), [plain], Works([])).unsure == ("variant",)
    assert propose(a_draft("Lehrplan Physik, Realschule+"), [plus], Works([])).work
