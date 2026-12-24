"""The key authority data is found by whatever its qualifier, and what an entry is linked to by (plan M3c A1,
C1)."""

import time

import pytest

from app.domain.alignment import System, base_key, target_iri
from app.domain.concepts import label_key


@pytest.mark.parametrize(
    ("label", "key"),
    [
        ("Folge (Mathematik)", "folge"),
        ("die Folge (Mathematik) ", "folge"),
        ("Folge (Mathematik) (Begriff)", "folge (mathematik)"),  # one goes: the last
        ("Folge", "folge"),
        ("(Un)gleichheit", "(un)gleichheit"),
        ("Schüler(innen)", "schüler(innen)"),  # part of the word, not said of it
        ("Folge (Mathematik) und Reihe", "folge (mathematik) und reihe"),
        ("(Mathematik)", "(mathematik)"),
        ("? (Zeichen)", "? (zeichen)"),  # nothing before it to find it by
        ("Die (Band)", "die"),
        ("Maße (Physik)", "maße"),
        ("MASSE (Physik)", "masse"),
        ("Folge (Reihe (Mathematik))", "folge"),
        ("Folge (a (b) und (c))", "folge"),
        ("Folge (a", "folge (a"),
        ("Folge a)", "folge a)"),
    ],
)
def test_base_key_drops_only_a_closing_parenthesis(label: str, key: str) -> None:
    assert base_key(label) == key


@pytest.mark.parametrize(
    "label",
    [
        "Folge (Mathematik)\N{ZERO WIDTH SPACE}",
        "Folge (Mathematik) \N{LEFT-TO-RIGHT MARK} ",
        "Folge (Mathematik)\N{SOFT HYPHEN}",
        "Folge \N{ZERO WIDTH SPACE}(Mathematik)",
        "Folge \N{SOFT HYPHEN}(Mathematik)",
        "Fol\N{SOFT HYPHEN}ge\n(Mathe-\nmatik)",
    ],
    ids=["zero-width", "mark", "soft-hyphen", "before", "soft-hyphen-before", "parted"],
)
def test_what_a_key_leaves_out_hides_no_qualifier(label: str) -> None:
    # one key, one base: else a word of two titles is found as one
    assert label_key(label) == label_key("Folge (Mathematik)")
    assert base_key(label) == "folge"


@pytest.mark.parametrize("part", [" (", " (a", " ()", "()", " (a)", "( ", ")", " (()"])
def test_no_label_takes_long_to_key(part: str) -> None:
    label = "a (" + part * (500 // len(part)) + "b"
    before = time.process_time()

    assert base_key(label) == label_key(label)

    assert time.process_time() - before < 0.5


def test_a_label_without_a_letter_or_digit_has_no_base_key() -> None:
    with pytest.raises(ValueError, match="no key"):
        base_key("?!")


@pytest.mark.parametrize(
    ("system", "entry", "iri"),
    [
        ("wikidata", "Q900000001", "http://www.wikidata.org/entity/Q900000001"),
        ("gnd", "90000000-X", "https://d-nb.info/gnd/90000000-X"),
        (
            "esco",
            "http://data.europa.eu/esco/skill/00000000-0000-0000-0000-000000000001",
            "http://data.europa.eu/esco/skill/00000000-0000-0000-0000-000000000001",
        ),
    ],
)
def test_an_entry_is_linked_to_by_its_system_s_own_iri(system: System, entry: str, iri: str) -> None:
    assert target_iri(system, entry) == iri
