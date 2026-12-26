"""Which subject a text names (plan M4 A1, app/domain/subjects.py): its whole name, or none."""

import re

import pytest

from app.domain.subjects import SEED_KEYS, SUBJECTS, group_of, subject_of, subjects_named
from app.sources.seed import DOCUMENTS, read_documents
from tests.domain.plan_titles import TITLES


def test_every_seed_key_leads_to_a_subject() -> None:
    rows = read_documents(DOCUMENTS).rows
    groups = {group_of(subject.key) for subject in SUBJECTS}

    assert {row.subject_key for row in rows} == SEED_KEYS.keys()
    assert set(SEED_KEYS.values()) <= groups, "the seed says the group alone: it files several under one key"
    # the name the seed gives an entry says the same as its key, or a finer subject of it
    names = {(row.subject, row.subject_key) for row in rows if row.subject and row.subject_key}
    assert [name for name, key in names if group_of(subject_of(name) or "") != SEED_KEYS[key]] == []


def test_each_subject_is_told_by_its_own_name() -> None:
    keys = [subject.key for subject in SUBJECTS]

    assert len(keys) == len(set(keys))
    assert all(re.fullmatch(r"[a-z][a-z-]{1,39}", key) for key in keys)  # as the column's check
    for subject in SUBJECTS:
        for name in (subject.name, *subject.names):
            assert subject_of(name) == subject.key, name


@pytest.mark.parametrize(
    ("text", "subject"),
    [
        ("Physik", "physik"),
        ("  PHYSIK ", "physik"),
        ("Fach Physik", "physik"),
        ("Fach: Physik", "physik"),
        ("Physik (Gymnasium, Sekundarstufe I)", "physik"),
        ("Franzo\u0308sisch", "franzoesisch"),  # a decomposed umlaut
        ("Erdkunde / Geographie", "geographie"),
        ("Geografie", "geographie"),
        ("Wirtschaft & Politik", "politik-wirtschaft"),
        ("Evangelische Religionslehre", "religion"),
        # the finer subject where the words say it, the two together where they name both
        ("Ethik", "ethik"),
        ("Philosophie", "philosophie"),
        ("Ethik/Philosophie", "philosophie-ethik"),
        ("Sozialkunde", "politik"),
        ("Evangelische und Katholische Religionslehre", "religion"),
        ("Naturwissenschaften (Biologie, Chemie, Physik)", "naturwissenschaften"),
        ("Naturwissenschaft und Technik (NwT)", "naturwissenschaften-technik"),
        ("Phy\u00adsik", "physik"),
        ("Latein als 3. Fremdsprache", "latein"),
        ("Physik Lehrplan Physik", "physik"),
        ("Arbeitsplan Mathematik, vorläufige Fassung", "mathematik"),
        ("Kerninhalte Chemie, in Kraft seit 2020", "chemie"),
        ("Biologie für alle Schulformen", "biologie"),
        ("Lehrplan Physik für die weiterführenden Schulen", "physik"),
        ("Hessisches Kultusministerium: Lehrplan Latein", "latein"),
        ("Richtlinien für Unterricht und Erziehung, Deutsch", "deutsch"),
        ("Moderne Fremdsprachen: Englisch", "englisch"),
        ("Fachlehrplan Mathematik M8", "mathematik"),
        ("Fachlehrplan Physik 8 (NTG)", "physik"),
        ("Lehrplan Deutsch 5G bis 9G", "deutsch"),
        ("Ethik als Ersatzfach für Religion", "ethik"),
        ("Lehrplan Förderschule mit dem Bildungsgang Grundschule, Musik", "musik"),
        ("Kerncurriculum Physik, Gymnasium, Abendgymnasium, Kolleg", "physik"),
    ],
)
def test_a_name_is_read_as_curricula_write_it(text: str, subject: str) -> None:
    assert subject_of(text) == subject


@pytest.mark.parametrize(
    "text",
    ["Biologie, Chemie, Physik", "Mathematik und Physik", "Kunst/Musik", "Physik (mit Chemie)",
     "Deutsch, Sport"],
)  # fmt: skip
def test_two_subjects_in_a_text_are_none(text: str) -> None:
    assert subject_of(text) is None
    assert len(subjects_named(text)) > 1


@pytest.mark.parametrize(
    "text", ["", "Fach", "()", "Lehrplan", "Geschichte der Physik", "Kfz-Mechatronik", "Physikalisch"]
)
def test_what_is_no_whole_name_is_no_subject(text: str) -> None:
    assert subject_of(text) is None


@pytest.mark.parametrize(
    "text",
    ["Richtlinien für den Sport in der Schule", "Rahmenplan Schule und Musik", "Geschichte des Landes Hessen",
     "Geschichte in Bayern", "Geschichte des Freistaats Sachsen", "Geographie des Landes Hessen",
     "Deutsch, Moderne Fremdsprachen", "Moderne Fremdsprachen: Englisch, Spanisch",
     "Anpassung an die Bildungsstandards Physik", "Orientierungsplan Musik"],
)  # fmt: skip
def test_a_word_that_carries_the_meaning_is_left_standing(text: str) -> None:
    assert subject_of(text) is None


@pytest.mark.parametrize(
    "text",
    ["Deutsch (als Zweitsprache)", "Deutsch (DaZ)", "Deutsch als zweite Fremdsprache",
     "Geschichte (mit Gemeinschaftskunde)", "Technik (Metalltechnik)", "Naturwissenschaften (Physik)",
     "Naturwissenschaften (Biologie, Sport)", "Naturwissenschaften: Biologie, Chemie"],
)  # fmt: skip
def test_what_stands_in_brackets_is_read(text: str) -> None:
    assert subject_of(text) is None


def test_a_direction_of_a_vocational_school_is_no_subject() -> None:
    assert subject_of("Lehrplan Fachoberschule Wirtschaft") is None
    assert subject_of("Lehrplan Fachoberschule Mathematik") == "mathematik"
    assert subject_of("Lehrplan Sekundarschule Wirtschaft") == "wirtschaft"
    assert subject_of("Eingangsklasse Technik, Bildungsplan 2021") is None
    assert subject_of("Eingangsklasse Mathematik, Bildungsplan 2021") == "mathematik"
    assert subject_of("Lehrplan zum Erwerb der Fachhochschulreife: Technik") is None
    assert subject_of("Kolleg Wirtschaft") is None
    # among the schools of a list the vocational one names no direction
    for subject, key in (("Musik", "musik"), ("Informatik", "informatik")):
        title = f"Kerncurriculum {subject}, Gymnasium, Gesamtschule, Berufliches Gymnasium, Kolleg"
        assert subject_of(title) == key


def test_no_title_of_a_plan_gives_a_wrong_subject() -> None:
    told = [(title, subject_of(title), subject) for title, subject in TITLES]

    assert [each for each in told if each[1] is not None and each[1] != each[2]] == []
    meant = [each for each in told if each[2] is not None]
    # a miss leaves the plan to the register and the editors
    assert sum(found is not None for _, found, _ in meant) >= 0.9 * len(meant)


def test_a_finer_subject_stands_in_the_row_of_its_group() -> None:
    keys = {subject.key for subject in SUBJECTS}

    assert "none" not in keys  # the word of the route for no subject, by hand
    assert group_of("politik") == group_of("wirtschaft") == "politik-wirtschaft"
    assert group_of("ethik") == group_of("philosophie") == "philosophie-ethik"
    assert group_of("physik") == "physik"
    assert {group_of(key) for key in keys} <= keys
    assert all(group_of(group_of(key)) == group_of(key) for key in keys)


def test_the_subjects_a_text_names_are_told_beside() -> None:
    assert subjects_named("Lehrplan Physik für das Gymnasium") == {"physik"}
    # the longest name counts, not the ones within it
    assert subjects_named("Naturwissenschaften und Technik") == {"naturwissenschaften-technik"}
    assert subjects_named("Physikalische Grundlagen") == frozenset()
