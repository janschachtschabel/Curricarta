"""The stages a curriculum's words say where they name no grades (plan M4 A2, app/domain/stage_words.py), and
that a doubt leaves them unsaid: a wrong stage would hide a gap of the map and name a wrong work."""

from typing import Any

import pytest

from app.domain.facets import Facets, Hand, Known, RegisterRow, facets_of
from app.domain.grades import SCHOOL_SECTOR, Stage

PRIMARY: tuple[Stage, ...] = ("primary",)
LOWER: tuple[Stage, ...] = ("lower_secondary",)
UPPER: tuple[Stage, ...] = ("upper_secondary",)


def of(title: str, hand: Hand | None = None, **known: Any) -> Facets:
    given: dict[str, Any] = {"sector": SCHOOL_SECTOR, "region": "DE-NW", "field_text": None} | known
    return facets_of(Known(title=title, **given), hand or Hand())


@pytest.mark.parametrize(
    ("title", "stages"),
    [
        ("Kernlehrplan Physik, Sekundarstufe I", LOWER),
        ("Kernlehrplan Physik, Sek. I", LOWER),
        ("Lehrplan Physik für den Sekundarbereich II", UPPER),
        ("Physik, Sekundarstufe 2", UPPER),
        ("Rahmenlehrplan Physik, gymnasiale Oberstufe", UPPER),
        ("Mathematik in der Primarstufe", PRIMARY),
        ("Lehrplan Physik, Sekundarstufen I und II", (*LOWER, *UPPER)),
        ("Lehrplan Physik, Sekundarstufe I/II", (*LOWER, *UPPER)),
        ("Lehrplan Physik, Sekundarstufe I bis II", (*LOWER, *UPPER)),
        ("Lehrplan Physik, Sek. 1 bis 2", (*LOWER, *UPPER)),
        ("Lehrplan Physik, Sekundarstufe I bis Sekundarstufe II", (*LOWER, *UPPER)),
        ("Lehrplan Physik, Sekundarstufe I und Sekundarstufe II", (*LOWER, *UPPER)),
        ("Lehrplan Musik, Primar- und Sekundarstufe I", (*PRIMARY, *LOWER)),
        ("Lehrplan Musik, Orientierungsstufe der Sekundarstufe I", LOWER),
        ("Lehrplan Mathematik, Grundschule", PRIMARY),
        ("Physik, Gymnasium", ()),
        ("Physik, Grund- und Hauptschule", ()),
    ],
)
def test_the_stage_is_what_the_words_say(title: str, stages: tuple[Stage, ...]) -> None:
    found = of(title)

    assert (found.grades, found.stages) == (None, stages)
    assert found.stages_basis == ("wording" if stages else "none")
    assert found.disagrees == ()


@pytest.mark.parametrize(
    "title",
    [
        "Physik, Sekundarstufe",  # which?
        "Physik, Mittelstufe und Oberstufe",
        "Physik, Unter- und Oberstufe",
        "Physik ab Sekundarstufe I",
        "Physik, Primarstufe bis Sekundarstufe II",
        "Übergang in die Sekundarstufe I, Physik",
        "Vorbereitung auf die gymnasiale Oberstufe, Physik",
        "Physik im Anschluss an die Sekundarstufe I",
        "Physik, anschließend an die Sekundarstufe I",
        "Physik, aufbauend auf der Sekundarstufe I",
        "Physik mit Rückblick auf die Primarstufe",
        "Physik mit Ausblick auf die Sekundarstufe II",
        "Physik in Anknüpfung an die Primarstufe",
        "Physik in Fortführung der Sekundarstufe I",
        "Mathematik im Anschluss an die Grundschule",
        "Physik, Sekundarstufe I ab Klasse 7",  # not all of it
        "Physik, Klassen 5-6 und 8, Sekundarstufe I",
        "Physik, Realschule, Sekundarstufe II",  # a school that has none
        "Physik, Grundschule, Sekundarstufe I",
        "Physik, Gymnasium, Primarstufe",
        "Physik, Förderschule, Oberstufe",  # its grades 7 to 9
        "Musik im Elementar- und Primarbereich",  # a part would be told as all
        "Musik, Primarstufe, Sekundarstufe I und Berufsbildungsstufe",
        "Standards Deutsch (Primarbereich, Mittlerer Schulabschluss)",
        "Standards Deutsch (Sekundarstufe I, Allgemeine Hochschulreife)",
    ],
)
def test_a_doubt_leaves_the_stage_unsaid(title: str) -> None:
    found = of(title)

    assert (found.stages, found.stages_basis) == ((), "none")


def test_the_time_and_the_field_are_words_as_the_title_is() -> None:
    assert of("Physik", time_text="Sekundarstufe I").stages == LOWER
    assert of("Lehrplan", field_text="Physik, Oberstufe").stages == UPPER
    assert of("Physik, Sekundarstufe I", time_text="Sekundarstufe I").stages == LOWER
    # two of them that say two things
    assert of("Physik, Sekundarstufe I", time_text="Sekundarstufe II").stages == ()
    assert of("Physik, Sekundarstufe I und II", time_text="Sekundarstufe II").stages == ()
    assert of("Physik, Mittelstufe", time_text="gymnasiale Oberstufe").stages == ()
    assert of("Physik, Qualifikationsphase", time_text="gymnasiale Oberstufe").stages == UPPER
    # and one of them that leaves it open
    assert of("Physik, Sekundarstufe", time_text="Sekundarstufe I").stages == ()
    assert of("Physik ab Sekundarstufe I", time_text="Sekundarstufe II").stages == ()
    assert of("Physik, Sekundarstufe I", time_text="ab Klasse 7").stages == ()
    assert of("Physik, Mittelstufe", institution_text="Grundschule").stages == ()


def test_known_grades_go_before_the_words() -> None:
    found = of("Physik, Klassen 7-10, Sekundarstufe I")
    assert (found.grades, found.stages, found.disagrees) == ((7, 10), LOWER, ())

    register = (RegisterRow("physik", 5, 10, None),)
    found = of("Physik, Sekundarstufe II", register=register)
    assert (found.stages, found.stages_basis, found.disagrees) == (LOWER, "register", ("grades",))
    # the year an upper level begins with is of either stage
    assert of("Physik, gymnasiale Oberstufe", register=(RegisterRow("physik", 10, 10, None),)).disagrees == ()
    assert of("Physik, Sekundarstufe I und II", register=register).disagrees == ()
    # settled by hand
    for hand in (Hand(grades=(5, 10)), Hand(stages=LOWER)):
        assert of("Physik, Sekundarstufe II", hand, register=register).disagrees == ()


def test_a_grade_confirmed_that_is_open_leaves_the_words_open() -> None:
    assert of("Physik, Sekundarstufe I", open_grades=True).stages == ()
    assert of("Physik, Grundschule", open_grades=True).stages == ()


def test_a_stage_by_hand_goes_before_the_words() -> None:
    for stages in (PRIMARY, ()):
        found = of("Physik, Sekundarstufe I", Hand(stages=stages))
        assert (found.stages, found.stages_basis) == (stages, "human")
    # that there are no grades is not that there is no stage
    found = of("Physik, Klassen 5-10, Sekundarstufe I", Hand(grades="none"))
    assert (found.grades, found.stages, found.stages_basis) == (None, LOWER, "wording")


def test_the_primary_school_as_the_only_form_says_its_stage_on_its_basis() -> None:
    by_register = of("Mathematik", register=(RegisterRow(None, None, None, "Grundschule"),))
    by_hand = of("Mathematik", Hand(school_forms=("grundschule",)))
    confirmed = of("Mathematik", institutions=("Grundschule",))

    assert (by_register.stages, by_register.stages_basis) == (PRIMARY, "register")
    assert (by_hand.stages, by_hand.stages_basis) == (PRIMARY, "value")  # not set by hand itself
    assert (confirmed.stages, confirmed.stages_basis) == (PRIMARY, "value")
    assert of("Mathematik", Hand(school_forms=("grundschule", "hauptschule"))).stages == ()


def test_the_words_say_no_stage_of_another_country_or_sector() -> None:
    assert of("Physik, Sekundarstufe I", region="AT-9").stages == ()
    assert of("Mathematik, Grundschule", region="AT-9").stages == ()
    assert of("Physik, Sekundarstufe I", region=None).stages == LOWER
    vocational = SCHOOL_SECTOR.replace("sec_school", "sec_vocational")
    found = of("Physik, Sekundarstufe I", sector=vocational)
    assert (found.stages, found.stages_basis, found.disagrees) == (("vocational",), "register", ())
