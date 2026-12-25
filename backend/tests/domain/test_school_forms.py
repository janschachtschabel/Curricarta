"""Which school forms a text names (plan M4 A1, app/domain/school_forms.py)."""

import pytest

from app.domain.school_forms import SCHOOL_FORMS, school_forms_of


@pytest.mark.parametrize(
    ("text", "forms"),
    [
        ("Gymnasium", ("gymnasium",)),
        ("Lehrplan Physik für die Gymnasien", ("gymnasium",)),
        ("Grundschule", ("grundschule",)),
        ("Realschule und Gymnasium", ("realschule", "gymnasium")),
        ("Gymnasium, Realschule", ("realschule", "gymnasium")),  # in the order of the list
        ("Haupt- und Realschule", ("hauptschule", "realschule")),
        ("Haupt-, Real- und Gesamtschulen", ("hauptschule", "realschule", "gesamtschule")),
        ("Realschule plus", ("mehrere-bildungsgaenge",)),
        ("Realschule+", ("mehrere-bildungsgaenge",)),
        ("Lehrplan Physik für die Realschule+ (Klassen 5-10)", ("mehrere-bildungsgaenge",)),
        ("Realschulen+ und Gymnasien", ("mehrere-bildungsgaenge", "gymnasium")),
        ("Realschule + Gymnasium", ("realschule", "gymnasium")),  # a sign between two
        ("Realschule+Gymnasium", ("realschule", "gymnasium")),
        ("Regionale Schule", ("mehrere-bildungsgaenge",)),
        ("Integrierte Sekundarschule", ("gesamtschule",)),
        ("Förderschule", ("foerderschule",)),
        ("Berufliches Gymnasium", ("berufliche",)),
        ("Technisches Gymnasium", ("berufliche",)),
        ("Berufsfachschule", ("berufliche",)),
        ("Fachschule", ("berufliche",)),
        ("Wirtschaftsgymnasium", ("berufliche",)),
        ("Schule mit dem Förderschwerpunkt Lernen", ("foerderschule",)),
        ("Lehrplan für die Schulen in Hessen, Realschule", ("realschule",)),
    ],
)
def test_a_form_is_read_as_curricula_write_it(text: str, forms: tuple[str, ...]) -> None:
    assert school_forms_of(text) == forms


@pytest.mark.parametrize(
    "text",
    ["Mittlerer Schulabschluss (MSA)", "Erster Schulabschluss (ESA)", "MSA", "ESA", "Abitur",
     "Hauptschulabschluss", "Realschulabschluss"],
)  # fmt: skip
def test_a_certificate_is_no_school_form(text: str) -> None:
    assert school_forms_of(text) == ()


@pytest.mark.parametrize(
    "text",
    ["", "Gymnasiale Oberstufe", "Grund- und Leistungskurs", "Schule", "Ohne Gymnasium",
     "Übergang von der Grundschule", "Mittelschule", "Oberschule", "Abendgymnasium",
     # a part is not told as the whole
     "Gymnasium und Oberschule", "Grund- und Mittelschule", "Haupt- und Werkrealschule",
     "Mittel- und Realschule", "Gymnasium, Abendgymnasium",
     "Vorbereitung auf das Gymnasium", "Aufbauend auf der Realschule",
     "Im Anschluss an die Grundschule", "Kooperation mit der Grundschule"],
)  # fmt: skip
def test_what_leaves_the_form_in_doubt_is_none(text: str) -> None:
    assert school_forms_of(text) == ()


def test_there_are_eight_forms() -> None:
    assert len(SCHOOL_FORMS) == 8
    assert (SCHOOL_FORMS[0], SCHOOL_FORMS[-1]) == ("grundschule", "berufliche")
