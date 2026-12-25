"""Which subject a text names (plan M4 A1, app/domain/subjects.py): its whole name, or none."""

import re

import pytest

from app.domain.subjects import SEED_KEYS, SUBJECTS, subject_of, subjects_named
from app.sources.seed import DOCUMENTS, read_documents


def test_every_seed_key_leads_to_a_subject() -> None:
    rows = read_documents(DOCUMENTS).rows
    keys = {subject.key for subject in SUBJECTS}

    assert {row.subject_key for row in rows} == SEED_KEYS.keys()
    assert set(SEED_KEYS.values()) == keys, "a subject the seed does not know, or one that is none"
    # the name the seed gives an entry says the same as its key
    names = {(row.subject, row.subject_key) for row in rows if row.subject and row.subject_key}
    assert [name for name, key in names if subject_of(name) != SEED_KEYS[key]] == []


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
        # the seed files the plans of either under one key: which of the two a plan is, it does not say
        ("Ethik", "philosophie-ethik"),
        ("Philosophie", "philosophie-ethik"),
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
    "text", ["", "Fach", "()", "Lehrplan Physik", "Geschichte der Physik", "Kfz-Mechatronik", "Physikalisch"]
)
def test_what_is_no_whole_name_is_no_subject(text: str) -> None:
    assert subject_of(text) is None


def test_the_subjects_a_text_names_are_told_beside() -> None:
    assert subjects_named("Lehrplan Physik für das Gymnasium") == {"physik"}
    # the longest name counts, not the ones within it
    assert subjects_named("Naturwissenschaften und Technik") == {"naturwissenschaften-technik"}
    assert subjects_named("Physikalische Grundlagen") == frozenset()
