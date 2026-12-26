"""What a curriculum is said to be, of all that is known of it (plan M4 A1, app/domain/facets.py): by hand,
by a confirmed value, by its wording, by the register, in this order; each fact by itself, and none where in
doubt."""

from dataclasses import replace
from typing import Any

import pytest

from app.domain.facets import Facets, Hand, Known, RegisterRow, facets_of
from app.domain.subjects import SEED_KEYS, SUBJECTS, group_of, subject_of
from tests.domain.plan_titles import TITLES

CV = "https://w3id.org/wlo/curriculum/vocab#"
SCHOOL, VOCATIONAL, HIGHER = CV + "sec_school", CV + "sec_vocational", CV + "sec_higher"
BARE = Known(sector=SCHOOL, region="DE-NW", field_text=None, title="Plan")
PHYSICS_9 = RegisterRow("physik", 5, 9, "Gymnasium")
NAMES = {subject.key: subject.name for subject in SUBJECTS}
SEEDED = {group: key for key, group in SEED_KEYS.items()}  # a key of the seed for each row it knows
NOTHING = Facets(None, None, (), (), "none", "none", "none", "none", ())


def of(hand: Hand | None = None, **known: Any) -> Facets:
    return facets_of(replace(BARE, **known), hand or Hand())


def test_nothing_known_is_nothing_said() -> None:
    assert of() == NOTHING


def test_the_wording_says_subject_grades_stage_and_form() -> None:
    assert of(field_text="Physik", title="Lehrplan Physik Gymnasium, Klassen 5\u201310") == Facets(
        "physik",
        (5, 10),
        ("lower_secondary",),
        ("gymnasium",),
        "wording",
        "wording",
        "wording",
        "wording",
        (),
    )


def test_the_register_says_what_the_wording_leaves_open() -> None:
    assert of(register=(PHYSICS_9,)) == Facets(
        "physik",
        (5, 9),
        ("lower_secondary",),
        ("gymnasium",),
        "register",
        "register",
        "register",
        "register",
        (),
    )


def test_the_wording_goes_before_the_register_and_the_two_are_told_apart() -> None:
    found = of(field_text="Chemie", title="Realschule, Klassen 7\u201310", register=(PHYSICS_9,))

    assert (found.subject, found.grades, found.school_forms) == ("chemie", (7, 10), ("realschule",))
    assert found.disagrees == ("subject", "grades", "school_forms")


def test_a_confirmed_value_goes_before_the_wording() -> None:
    found = of(
        title="Gymnasium, Klassen 5\u201310", grade_spans=((5, 6), (7, 8)), institutions=("Realschule",)
    )

    assert (found.grades, found.grades_basis) == ((5, 8), "value")
    assert (found.school_forms, found.forms_basis) == (("realschule",), "value")
    assert found.disagrees == ("grades", "school_forms")


def test_confirmed_values_that_do_not_meet_leave_the_grades_open() -> None:
    found = of(title="Klassen 5\u201310", grade_spans=((5, 6), (9, 10)), register=(PHYSICS_9,))

    assert (found.grades, found.grades_basis, found.stages) == (None, "none", ())


@pytest.mark.parametrize(
    ("field_text", "title"),
    [
        ("Biologie, Chemie, Physik", "Plan"),  # the register names one of the three
        ("Physik", "Chemie"),
        ("Physik", "Lehrplan Chemie"),
        (None, "Einführung in die Chemie"),  # no whole name, but another than the register's
        (None, "Physik und Chemie"),
    ],
)
def test_a_subject_in_doubt_is_none_whatever_the_register_says(field_text: str | None, title: str) -> None:
    found = of(field_text=field_text, title=title, register=(PHYSICS_9,))

    assert (found.subject, found.subject_basis) == (None, "none")
    assert found.disagrees == ("subject",)  # one was found and taken away: the editors' to settle


def test_a_wording_that_names_the_register_s_subject_does_not_stop_it() -> None:
    found = of(title="Lehrplan", register=(PHYSICS_9,))
    assert (found.subject, found.subject_basis, found.disagrees) == ("physik", "register", ())

    # beside words no list knows it may be another subject: the register's stands, and the editors are told
    for title in ("Einführung in die Physik", "Physik (für Einsteiger)"):
        found = of(title=title, register=(PHYSICS_9,))
        assert (found.subject, found.subject_basis, found.disagrees) == ("physik", "register", ("subject",))


def test_a_title_says_its_subject_to_the_end() -> None:
    for title, subject in TITLES:
        told = of(title=title)
        assert told.subject in (None, subject), title
        assert told.subject == subject_of(title), title  # what is read of it is not lost on the way
        assert told.disagrees == (), title
        if subject is None:
            continue
        # with the register's word for the same row, and with the bare name in the field
        beside = of(title=title, register=(RegisterRow(SEEDED.get(group_of(subject)), None, None, None),))
        assert (beside.subject, beside.disagrees) == (told.subject, ()), title
        assert of(title=title, field_text=NAMES[subject]).subject == subject, title


@pytest.mark.parametrize(
    ("title", "subject", "key"),
    [
        ("Naturwissenschaften (Biologie, Chemie, Physik)", "naturwissenschaften", "naturwissenschaften"),
        ("Physik (bilingual Englisch)", "physik", "physik"),
        ("Geschichte, bilingualer Unterricht Französisch", "geschichte", "geschichte"),
        ("Ethik als Ersatzfach für Religion", "ethik", "ethik"),
    ],
)
def test_a_name_the_title_accounts_for_is_no_second_subject(title: str, subject: str, key: str) -> None:
    for register in ((), (RegisterRow(key, None, None, None),)):
        found = of(title=title, register=register)
        assert (found.subject, found.subject_basis, found.disagrees) == (subject, "wording", ())


def test_the_finer_subject_of_the_words_stands_with_the_register_s_group() -> None:
    social = RegisterRow("wipo", 5, 9, "Gymnasium")

    assert of(register=(social,)).subject == "politik-wirtschaft"
    found = of(field_text="Politik", register=(social,))
    assert (found.subject, found.subject_basis, found.disagrees) == ("politik", "wording", ())
    # where the words name the one and the two together, the two are what is sure
    assert of(field_text="Politik", title="Lehrplan Politik und Wirtschaft").subject == "politik-wirtschaft"
    # two of one group: the row is certain, which of the two it is the editors say
    for title in ("Wirtschaft", "Einführung in die Wirtschaft"):
        for register in ((), (social,)):
            found = of(field_text="Politik", title=title, register=register)
            assert (found.subject, found.subject_basis) == ("politik-wirtschaft", "wording")
            assert found.disagrees == ("subject",)
    assert of(field_text="Philosophie", title="Ethik").subject == "philosophie-ethik"
    assert of(field_text="Politik", title="Ethik").subject is None


@pytest.mark.parametrize(
    "title",
    [
        "Eingangsklasse, Jahrgangsstufen 1 und 2",
        "Jahrgangsstufen 1 und 2 der Kursstufe",
        "Gymnasiale Oberstufe, Jahrgangsstufe 1",
        "1. Klasse der Berufsfachschule",
        "Klasse 1 der Fachschule",
        "Berufliches Gymnasium, Jahrgangsstufe 2",
        "Kolleg, Klasse 1",
        "Jahrgangsstufe 4, Erster Schulabschluss",
    ],
)
def test_the_first_year_of_a_later_school_is_no_first_grade(title: str) -> None:
    assert of(title=title).grades is None
    assert of(title=title).stages == (("upper_secondary",) if "Oberstufe" in title else ())  # by the word
    # it says nothing of the grades: the register is asked
    assert of(title=title, register=(RegisterRow("physik", 11, 12, None),)).grades == (11, 12)
    assert of(field_text="Klasse 1", title=title).grades is None


def test_later_grades_beside_an_upper_level_are_grades() -> None:
    assert of(title="Gymnasiale Oberstufe, Klassen 11 und 12").grades == (11, 12)
    assert of(title="Gesamtschule mit Oberstufe, Klassen 1\u201313").grades == (1, 13)


def test_an_open_span_the_editors_confirmed_is_a_doubt() -> None:
    found = of(title="Klassen 5\u201310", open_grades=True, register=(PHYSICS_9,))

    assert (found.grades, found.grades_basis, found.stages) == (None, "none", ())
    assert of(Hand(grades=(7, 10)), open_grades=True).grades == (7, 10)


def test_none_by_hand_is_a_value_of_its_own() -> None:
    known: dict[str, Any] = {"field_text": "Deutsch", "title": "Klassen 5\u201310", "register": (PHYSICS_9,)}
    found = of(Hand(subject="none", grades="none"), **known)

    assert (found.subject, found.subject_basis) == (None, "human")
    assert (found.grades, found.grades_basis) == (None, "human")
    assert (found.stages, found.stages_basis, found.disagrees) == ((), "none", ())


def test_a_gymnasium_of_berlin_is_no_primary_school() -> None:
    assert of(region="DE-BE", title="Gymnasium, Klassen 5\u201310").stages == ("lower_secondary",)


def test_texts_that_name_two_spans_or_forms_leave_them_open() -> None:
    found = of(
        field_text="Klassen 5\u201310, Gymnasium",
        title="Klassen 7\u201310, Realschule",
        register=(PHYSICS_9,),
    )

    assert (found.grades, found.school_forms, found.stages) == (None, (), ())
    assert found.disagrees == ("grades", "school_forms")


def test_what_was_read_of_the_time_and_the_institution_is_wording() -> None:
    found = of(time_text="Jahrgangsstufen 5 bis 10", institution_text="Gymnasium")

    assert (found.grades, found.school_forms, found.grades_basis) == ((5, 10), ("gymnasium",), "wording")


@pytest.mark.parametrize(
    "other",
    [
        RegisterRow("chemie", 5, 9, "Gymnasium"),
        RegisterRow("a key unknown", 5, 9, "Gymnasium"),
    ],
)
def test_one_address_of_two_subjects_says_none(other: RegisterRow) -> None:
    found = of(register=(PHYSICS_9, other))

    assert (found.subject, found.grades, found.school_forms) == (None, (5, 9), ("gymnasium",))


def test_a_key_of_the_register_we_do_not_know_is_no_subject() -> None:
    assert of(register=(RegisterRow("a key unknown", 5, 9, None),)).subject is None


def test_one_address_of_other_grades_or_forms_says_none_of_them() -> None:
    found = of(register=(PHYSICS_9, RegisterRow("physik", 5, 10, "Mittlerer Schulabschluss (MSA)")))

    assert (found.subject, found.grades, found.school_forms) == ("physik", None, ())
    # an entry that says nothing of a fact does not speak against one that does
    assert of(register=(PHYSICS_9, RegisterRow(None, None, None, None))) == of(register=(PHYSICS_9,))


def test_the_register_s_grades_are_taken_whole_or_not() -> None:
    for first, last in ((None, 10), (5, None), (0, 12)):  # 0: the seed's way to say none
        assert of(register=(RegisterRow("physik", first, last, None),)).grades is None


def test_a_degree_in_physics_is_no_school_subject() -> None:
    for sector, stage in ((HIGHER, "higher"), (VOCATIONAL, "vocational")):
        found = of(sector=sector, field_text="Physik", title="Klassen 5\u201310", register=(PHYSICS_9,))

        assert (found.subject, found.grades, found.subject_basis) == (None, None, "none")
        assert (found.stages, found.stages_basis) == ((stage,), "register")
        assert found.disagrees == ()


def test_a_sector_confirmed_at_the_specification_goes_before_the_document_s() -> None:
    found = of(field_text="Physik", sectors=(VOCATIONAL,))
    assert (found.subject, found.stages, found.stages_basis) == (None, ("vocational",), "value")

    for doubt in ({"sectors": (SCHOOL, VOCATIONAL)}, {"read_sector": VOCATIONAL}):
        found = of(field_text="Physik", **doubt)
        assert (found.subject, found.stages) == (None, ())
    # one confirmed settles what was read otherwise
    assert of(field_text="Physik", sectors=(SCHOOL,), read_sector=VOCATIONAL).subject == "physik"


def test_what_is_set_by_hand_stands_and_the_rest_follows_the_rules() -> None:
    known: dict[str, Any] = {"field_text": "Physik", "title": "Gymnasium, Klassen 5\u20136"}
    found = of(Hand(subject="chemie"), **known)
    assert (found.subject, found.subject_basis) == ("chemie", "human")
    assert (found.grades, found.grades_basis, found.school_forms) == ((5, 6), "wording", ("gymnasium",))

    # the stage is that of the grades by hand; not by hand itself, it follows them again
    found = of(Hand(grades=(11, 12)), **known)
    assert (found.grades, found.stages) == ((11, 12), ("upper_secondary",))
    assert (found.grades_basis, found.stages_basis) == ("human", "value")

    found = of(Hand(stages=("primary",), school_forms=()), **known)
    assert (found.stages, found.stages_basis, found.school_forms, found.forms_basis) == (
        ("primary",), "human", (), "human",
    )  # fmt: skip


def test_a_fact_by_hand_disagrees_with_nothing() -> None:
    known: dict[str, Any] = {"field_text": "Chemie", "title": "Klassen 7\u201310", "register": (PHYSICS_9,)}

    assert of(**known).disagrees == ("subject", "grades")
    assert of(Hand(subject="chemie"), **known).disagrees == ("grades",)
