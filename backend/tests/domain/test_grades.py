"""Which grades a text names, and which stages they are (plan M4 A1, app/domain/grades.py)."""

import pytest

from app.domain.grades import grades_of, joined, stages_of

CV = "https://w3id.org/wlo/curriculum/vocab#"
SCHOOL = CV + "sec_school"


@pytest.mark.parametrize(
    ("text", "grades"),
    [
        ("Klasse 5", (5, 5)),
        ("Klassen 5\u201310", (5, 10)),
        ("Klassen 5 bis 10", (5, 10)),
        ("KLASSEN 5 - 10", (5, 10)),
        ("Jahrgangsstufen 5 bis 10", (5, 10)),
        ("Jahrgangsstufe 7/8", (7, 8)),
        ("Klassenstufen 5, 6 und 7", (5, 7)),
        ("Schuljahrgänge 5\u201310", (5, 10)),
        ("Jahrgänge 11 und 12", (11, 12)),
        ("5. Klasse", (5, 5)),
        ("5. bis 10. Klasse", (5, 10)),
        ("5.\u201310. Schuljahr", (5, 10)),
        ("7./8. Klasse", (7, 8)),
        ("von Klasse 5 bis Klasse 10", (5, 10)),
        ("Jgst. 5\u20137", (5, 7)),
        ("Physik, Sekundarstufe I (Klassen 5\u201310), 2016", (5, 10)),
        ("Klasse 5, 2016", (5, 5)),
        ("Klasse 5: 60 Stunden", (5, 5)),
        ("Klassen 5\u201310. Lehrplan für die Klassen 5 bis 10", (5, 10)),
        # the number before the noun is the part's, not the grade's
        ("Teil 2. Klassen 5\u201310", (5, 10)),
        ("Band 1. Jahrgangsstufen 7 bis 10", (7, 10)),
        ("Heft 12. Klassen 5\u201310", (5, 10)),
        ("Doppeljahrgangsstufe 7/8", (7, 8)),
        ("Jg 9/10", (9, 10)),
        ("Jgst 7", (7, 7)),
        ("Klassen 5, 6 Gymnasium", (5, 6)),
        ("Klassen 5\u201310, Heft 3/4", (5, 10)),
        ("Klassenstufe 5/6, 2 bis 3 Stunden", (5, 6)),
        ("Klassen 5\u201310 (2\u20133 Wochenstunden)", (5, 10)),
    ],
)
def test_ranges_as_curricula_write_them(text: str, grades: tuple[int, int]) -> None:
    assert grades_of(text) == grades


@pytest.mark.parametrize(
    "text",
    [
        "", "60 Stunden", "§ 5", "5\u201310", "Lehrplan 2016", "Sekundarstufe I", "Stufe 5",
        "Kompetenzstufe 3", "1. Ausbildungsjahr", "Leistungsklasse 3", "Klassenarbeiten 4",
        "Schuljahr 10/11", "Jahrgang 2012", "Jahrgang 09/10", "Klasse 14", "Klassen 5\u201360",
        "Klasse 5\u201360 Stunden", "Klasse 5 \u2013 10 Stunden", "Klasse 5, 6 Wochenstunden", "Klasse 5.2",
        "Klasse 5a", "Klasse 5\u00b2", "Klassen 5\u20132016",
    ],
)  # fmt: skip
def test_a_number_that_is_no_grade_is_none(text: str) -> None:
    assert grades_of(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "ab Klasse 7", "bis Klasse 10", "nach Klasse 4", "am Ende der Jahrgangsstufe 6", "ab der 7. Klasse",
        "Klasse 7 und höher", "Klassen 7 ff.", "Klassen 5 und 10", "Klasse 5 oder 6", "Klassen 10\u20135",
        "Klassen 5/6 bis 9/10", "Klassen 5\u201310, 11\u201313", "Klassen 5\u20136 und Klassen 9\u201310",
        "Klassen 5\u201310 ohne Klasse 7", "Klassen 5\u20136. Klassen 7\u201310",
        "Klasse 5, Physik, Klasse 6", "Klassen 5\u20139 (G8) bzw. 5\u201310 (G9)",
        "Klassenstufen 5 bis 9 bzw. 5 bis 8", "Klassen 5 bis 9 bzw. 10", "Klassen 5\u20139 (G8) bzw. 10 (G9)",
        "Klassen 5\u20139 (G8), 5\u201310 (G9)",
        "Klasse 5, 6 Themen", "am Ende von Klasse 6", "Beginn Klasse 7", "Eintritt in Klasse 5",
    ],
)  # fmt: skip
def test_what_leaves_the_grades_in_doubt_is_none(text: str) -> None:
    assert grades_of(text) is None


def test_spans_side_by_side_are_one() -> None:
    assert joined([(7, 8), (5, 6), (9, 10)]) == (5, 10)
    assert joined([(5, 10), (7, 8)]) == (5, 10)
    assert joined([(5, 6), (9, 10)]) is None  # a gap is not taught over
    assert joined([]) is None


def test_primary_ends_with_six_in_berlin_and_brandenburg() -> None:
    for region in ("DE-BE", "DE-BB"):
        assert stages_of(SCHOOL, region, (1, 6)) == ("primary",)
        assert stages_of(SCHOOL, region, (5, 6)) == ("primary",)
        assert stages_of(SCHOOL, region, (7, 10)) == ("lower_secondary",)
        assert stages_of(SCHOOL, region, (1, 10)) == ("primary", "lower_secondary")
        # a Gymnasium that begins with grade 5 is no primary school there either
        assert stages_of(SCHOOL, region, (5, 10), ("gymnasium",)) == ("lower_secondary",)
        assert stages_of(SCHOOL, region, (5, 10), ("gesamtschule", "gymnasium")) == (
            "primary", "lower_secondary",
        )  # fmt: skip
    for elsewhere in ("DE-NW", "DE", None):
        assert stages_of(SCHOOL, elsewhere, (1, 4)) == ("primary",)
        assert stages_of(SCHOOL, elsewhere, (1, 6)) == ("primary", "lower_secondary")
        assert stages_of(SCHOOL, elsewhere, (5, 6)) == ("lower_secondary",)


@pytest.mark.parametrize(
    ("grades", "stages"),
    [
        ((1, 10), ("primary", "lower_secondary")),
        ((5, 10), ("lower_secondary",)),
        ((10, 10), ("lower_secondary",)),
        ((5, 12), ("lower_secondary", "upper_secondary")),
        ((11, 13), ("upper_secondary",)),
        # an upper level of three years to grade 12 begins with grade 10
        ((10, 12), ("upper_secondary",)),
        (None, ()),
    ],
)
def test_a_range_stands_in_each_stage_it_reaches(
    grades: tuple[int, int] | None, stages: tuple[str, ...]
) -> None:
    assert stages_of(SCHOOL, "DE-NW", grades) == stages


def test_another_sector_is_its_own_stage() -> None:
    told = {"elementary": "early", "vocational": "vocational", "higher": "higher", "adult": "continuing"}
    for sector, stage in told.items():
        assert stages_of(CV + "sec_" + sector, "DE-BY", (1, 3)) == (stage,)
        assert stages_of(CV + "sec_" + sector, None, None) == (stage,)
    assert stages_of(CV + "sec_new", None, (1, 3)) == ()


def test_grades_of_another_country_are_no_stage_of_ours() -> None:
    assert stages_of(SCHOOL, "AT-9", (5, 8)) == ()
