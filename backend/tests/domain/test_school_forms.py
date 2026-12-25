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
        ("Regionale Schule", ("mehrere-bildungsgaenge",)),
        ("Integrierte Sekundarschule", ("gesamtschule",)),
        ("Förderschule", ("foerderschule",)),
        ("Berufliches Gymnasium", ("berufliche",)),
        ("Technisches Gymnasium", ("berufliche",)),
        ("Berufsfachschule", ("berufliche",)),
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
     "Übergang von der Grundschule", "Mittelschule", "Oberschule", "Abendgymnasium"],
)  # fmt: skip
def test_what_leaves_the_form_in_doubt_is_none(text: str) -> None:
    assert school_forms_of(text) == ()


def test_there_are_eight_forms() -> None:
    assert len(SCHOOL_FORMS) == 8
    assert (SCHOOL_FORMS[0], SCHOOL_FORMS[-1]) == ("grundschule", "berufliche")
