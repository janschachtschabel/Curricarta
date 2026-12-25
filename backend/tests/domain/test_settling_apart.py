"""Two curricula that are not one are never offered the same work (plan M4 A2, app/domain/accounted.py): what
their titles say beyond subject, school form, grades, Land, plan and edition leaves both without
one."""

from typing import Any
from uuid import UUID

import pytest

from app.domain.facets import Facets
from app.domain.settling import Draft, KnownWork, Proposal, Works, edition_of, propose, settled
from app.domain.standing import Missing

ALL: frozenset[Missing] = frozenset({"work", "issuer", "edition"})
ONE, TWO = UUID(int=1), UUID(int=2)


def told(
    subject: str, *grades: int, forms: tuple[str, ...] = ("gymnasium",), stage: Any = "lower_secondary"
) -> Facets:
    return Facets(
        subject=subject, grades=(grades[0], grades[-1]) if grades else None, stages=(stage,),
        school_forms=forms, subject_basis="wording", grades_basis="wording", stages_basis="wording",
        forms_basis="wording", disagrees=(),
    )  # fmt: skip


def a_draft(*titles: str, year: str = "2019", **more: Any) -> Draft:
    given: dict[str, Any] = {
        "missing": ALL, "regions": ("DE-NW",), "title": titles[0], "valid_from": None, "issued": year,
        "issuers": (), "titles": titles,
    } | more  # fmt: skip
    return Draft(**given)


def both(first: Draft, second: Draft, facets: Facets, *works: KnownWork) -> list[Proposal]:
    drafts = {ONE: first, TWO: second}
    there = Works(works)
    return list(
        settled(
            {each: propose(draft, [facets], there) for each, draft in drafts.items()},
            {each: edition_of(draft) for each, draft in drafts.items()},
        ).values()
    )


PAIRS = [
    ("Evangelische Religionslehre", "Katholische Religionslehre", told("religion", 5, 10)),
    ("Latein als 2. Fremdsprache", "Latein als 3. Fremdsprache", told("latein", 6, 10)),
    ("Französisch, 1. Fremdsprache", "Französisch, 2. Fremdsprache", told("franzoesisch", 5, 10)),
    ("Spanisch, neu einsetzende Fremdsprache", "Spanisch, fortgeführte Fremdsprache",
     told("spanisch", 11, 13, stage="upper_secondary")),
    ("Mathematik Grundkurs", "Mathematik Leistungskurs", told("mathematik", 11, 12, stage="upper_secondary")),
    ("Mathematik, grundlegendes Niveau", "Mathematik, erhöhtes Niveau",
     told("mathematik", 11, 12, stage="upper_secondary")),
    ("Wahlpflichtfach Informatik", "Profilfach Informatik", told("informatik", 9, 10)),
    ("Mathematik, Förderschwerpunkt Lernen", "Mathematik, Förderschwerpunkt geistige Entwicklung",
     told("mathematik", 5, 9, forms=("foerderschule",))),
    ("Geschichte bilingual Englisch", "Geschichte bilingual Französisch", told("geschichte", 5, 10)),
    ("Wirtschaft, Fachoberschule", "Wirtschaft, Berufsfachschule",
     told("wirtschaft", 11, 12, forms=("berufliche",))),
    ("Deutsch, Technisches Gymnasium", "Deutsch, Wirtschaftsgymnasium",
     told("deutsch", 11, 13, forms=("berufliche",), stage="upper_secondary")),
    ("Physik, Integrierte Gesamtschule", "Physik, Kooperative Gesamtschule",
     told("physik", 5, 10, forms=("gesamtschule",))),
    ("Physik, Gemeinschaftsschule", "Physik, Stadtteilschule",
     told("physik", 5, 10, forms=("gesamtschule",))),
    ("Physik, Abendgymnasium", "Physik, Kolleg", told("physik", 11, 13, stage="upper_secondary")),
    ("Physik, Einführungsphase", "Physik, Qualifikationsphase",
     told("physik", 11, 13, stage="upper_secondary")),
    ("Physik, Unterstufe", "Physik, Mittelstufe", told("physik", 5, 10)),
    ("Physik G8", "Physik G9", told("physik", 5, 10)),
    ("Physik, achtjähriger Bildungsgang", "Physik, neunjähriger Bildungsgang", told("physik", 5, 10)),
    ("Lehrplan Physik, auslaufend", "Lehrplan Physik, aufwachsend", told("physik", 5, 10)),
    ("Lehrplan Physik, Teil 1", "Lehrplan Physik, Teil 2", told("physik", 5, 10)),
    ("Lehrplan Physik, Entwurf", "Lehrplan Physik, Neufassung", told("physik", 5, 10)),
    ("Schulinterner Lehrplan Physik", "Arbeitsplan Physik", told("physik", 5, 10)),
    ("Neuer Lehrplan Physik", "Der neue Lehrplan Physik", told("physik", 5, 10)),
    ("Physik für Seiteneinsteiger", "Physik im Tandem", told("physik", 5, 10)),  # words no list knows
]  # fmt: skip
NAMES = [f"{one[:24]}-{other[:24]}" for one, other, _ in PAIRS]


@pytest.mark.parametrize(("one", "other", "facets"), PAIRS, ids=NAMES)
@pytest.mark.parametrize("place", ["document", "curriculum", "edition"])
def test_curricula_their_titles_tell_apart_get_no_work(
    one: str, other: str, facets: Facets, place: str
) -> None:
    drafts = [
        a_draft(title) if place == "document"
        else a_draft("Lehrplan", title) if place == "curriculum"
        else a_draft("Lehrplan", edition=f"{title} 2019", missing=frozenset({"work"}))
        for title in (one, other)
    ]  # fmt: skip

    assert [(said.work, said.unsure) for said in both(drafts[0], drafts[1], facets)] == [
        (None, ("variant",))
    ] * 2


@pytest.mark.parametrize(("one", "other", "facets"), PAIRS, ids=NAMES)
def test_nor_is_a_work_that_is_there_offered(one: str, other: str, facets: Facets) -> None:
    [plain, _] = both(a_draft("Lehrplan"), a_draft("Lehrplan", regions=("DE-BY",)), facets)
    assert plain.work is not None
    there = KnownWork(UUID(int=9), plain.work.title, "DE-NW", plain.work.short_title)

    for title in (one, other):
        # to the draft that says more, and to one that says nothing where the work holds a document that does
        assert propose(a_draft(title), [facets], Works([there])).unsure == ("variant",)
        holding = KnownWork(there.id, there.title, there.region, there.short_title, ("2019",), (title,))
        said = propose(a_draft("Lehrplan"), [facets], Works([holding]))
        assert (said.work, said.unsure, said.similar_works) == (None, ("similar",), (there.id,))
        named = KnownWork(there.id, title, there.region, there.short_title)
        assert propose(a_draft("Lehrplan"), [facets], Works([named])).work is None


@pytest.mark.parametrize(
    ("title", "facets"),
    [
        ("Kernlehrplan Physik für das Gymnasium, Klassen 5 bis 10, Nordrhein-Westfalen 2019",
         told("physik", 5, 10)),
        ("Lehrplan Physik (NRW), Sekundarstufe I, gültig ab 1.8.2019", told("physik", 5, 10)),
        ("Rahmenlehrplan Physik, gymnasiale Oberstufe", told("physik", 11, 13, stage="upper_secondary")),
        ("Lehrplan Religionslehre, Haupt- und Realschule",
         told("religion", 5, 10, forms=("hauptschule", "realschule"))),
        ("Bildungsplan Physik, Berufliche Schulen, Fassung Juni 2019",
         told("physik", 11, 13, forms=("berufliche",))),
        ("Curriculum Erdkunde, 5. bis 10. Klasse", told("geographie", 5, 10)),
        ("Lehrplan", told("physik", 5, 10)),
    ],
)  # fmt: skip
def test_a_title_the_work_and_the_edition_account_for_gets_one(title: str, facets: Facets) -> None:
    said = propose(a_draft(title), [facets], Works([]))

    assert said.unsure == ()
    assert said.work is not None


@pytest.mark.parametrize(
    "title",
    [
        "Lehrplan Physik, Realschule",  # each says another thing than the facts, set by hand perhaps
        "Lehrplan Physik, Klassen 7 bis 10",
        "Lehrplan Physik, Sekundarstufe II",
        "Lehrplan Chemie",
        "Lehrplan Physik, Hessen",
        "Hessischer Lehrplan Physik",
        "Lehrplan Physik 2014",
    ],
)
def test_a_title_that_says_another_fact_than_the_work_gets_none(title: str) -> None:
    assert propose(a_draft(title), [told("physik", 5, 10)], Works([])).unsure == ("variant",)


@pytest.mark.parametrize(
    "schools", ["Fachoberschule", "Abendgymnasium", "Realschule", "Gymnasium und Realschule plus"]
)
def test_a_school_told_of_beside_the_titles_counts_as_well(schools: str) -> None:
    facets = told("physik", 5, 10)

    assert propose(a_draft("Lehrplan Physik", schools=(schools,)), [facets], Works([])).unsure == ("variant",)
    assert propose(a_draft("Lehrplan Physik", schools=("öffentliche Gymnasien",)), [facets], Works([])).work


def test_an_old_and_a_new_plan_of_a_land_do_not_meet() -> None:
    old, new = a_draft("Lehrplan Physik 2004", year="2004"), a_draft("Kernlehrplan Physik 2019")
    undated = a_draft("Kernlehrplan Physik", issued=None)
    facets = told("physik", 5, 10)

    for one, other in ((old, new), (new, undated), (undated, undated)):
        assert [(said.work, said.unsure, said.same_work) for said in both(one, other, facets)] == [
            (None, ("similar",), (TWO,)), (None, ("similar",), (ONE,)),
        ]  # fmt: skip
    [first, second] = both(new, new, facets)  # the same year: the second's freeze would be refused
    assert first.work == second.work is not None


@pytest.mark.parametrize(
    ("editions", "offered"),
    [((), True), (("2019",), True), (("2004",), False), (("2004", "2019"), False), ((None,), False)],
)
def test_a_work_that_holds_another_edition_is_told_and_not_offered(
    editions: tuple[str | None, ...], offered: bool
) -> None:
    there = KnownWork(
        UUID(int=9), "Physik, Gymnasium, Klassen 5 bis 10", "DE-NW", "physik-gymnasium-5-10", editions
    )

    said = propose(a_draft("Lehrplan Physik"), [told("physik", 5, 10)], Works([there]))

    assert (said.work is not None, said.unsure) == (offered, () if offered else ("similar",))
    assert said.similar_works == (() if offered else (there.id,))


def test_a_draft_of_no_year_is_not_offered_a_work_that_holds_one_of_none() -> None:
    title = "Physik, Gymnasium, Klassen 5 bis 10"
    there = KnownWork(UUID(int=9), title, "DE-NW", "physik-gymnasium-5-10", (None,))

    said = propose(a_draft("Lehrplan Physik", issued=None), [told("physik", 5, 10)], Works([there]))

    assert (said.work, said.unsure) == (None, ("similar",))


def test_two_drafts_of_two_years_are_not_offered_the_work_there_is() -> None:
    there = KnownWork(UUID(int=9), "Physik, Gymnasium, Klassen 5 bis 10", "DE-NW", "physik-gymnasium-5-10")
    old, new = a_draft("Lehrplan Physik", year="2004"), a_draft("Lehrplan Physik")

    assert [(said.work, said.same_work) for said in both(old, new, told("physik", 5, 10), there)] == [
        (None, (TWO,)), (None, (ONE,)),
    ]  # fmt: skip


def test_the_draft_s_own_work_that_lacks_a_name_is_no_doubt() -> None:
    own = KnownWork(UUID(int=9), "Lehrplan Physik", "DE-NW", None)
    draft = a_draft("Lehrplan Physik", missing=frozenset({"short_title"}), work_id=own.id)
    facets = told("physik", 5, 10)

    said = propose(draft, [facets], Works([own]))

    assert said.work is not None
    assert said.work.work_id is None  # only another work helps: this one is given no short title
    other = KnownWork(UUID(int=8), "Lehrplan Physik", "DE-NW", None)
    assert propose(draft, [facets], Works([own, other])).similar_works == (other.id,)
