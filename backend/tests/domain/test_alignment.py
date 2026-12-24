"""The key authority data is found by whatever its qualifier (plan M3c A1)."""

import pytest

from app.domain.alignment import base_key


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
    ],
)
def test_base_key_drops_only_a_closing_parenthesis(label: str, key: str) -> None:
    assert base_key(label) == key


def test_a_label_without_a_letter_or_digit_has_no_base_key() -> None:
    with pytest.raises(ValueError, match="no key"):
        base_key("?!")
