"""The key authority data is found by whatever its qualifier, and what an entry is linked to by (plan M3c A1,
C1)."""

import time
from decimal import Decimal
from uuid import UUID

import pytest

from app.domain.alignment import (
    System,
    alignment_confidence,
    alignment_iri,
    base_key,
    item_id,
    same_name,
    source_hash,
    target_iri,
)
from app.domain.concepts import concept_iri, label_key
from app.domain.interpretation import confidence_level, link_confidence
from app.domain.occupation import occupation_iri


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


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("Folge", "Folge", True),
        ("erfundene Folge", "Erfundene Folge", True),
        ("Erfundene folge", "Erfundene Folge", False),
        ("Folge (Mathematik)", "folge (Mathematik)", True),
        ("Folge (Mathematik)", "Folge (mathematik)", False),
        ("Elan", "ELAN", False),
        ("Welle", "Die Welle", False),
        ("die Welle", "Die Welle", True),
        ("Maße", "Masse", False),
        ("Ein\N{NO-BREAK SPACE}Wort", "Ein  Wo\N{SOFT HYPHEN}rt\N{ZERO WIDTH SPACE}", True),
        ("Gro\N{COMBINING DIAERESIS}ße", "Größe", True),
        ("A-B", "A\N{EN DASH}B", True),
        ("A-B", "AB", False),
        ("?!", "?!", True),
    ],
)
def test_a_name_is_the_same_but_for_its_first_letter_s_case(one: str, other: str, same: bool) -> None:
    assert same_name(one, other) is same_name(other, one) is same


def test_a_confidence_is_one_of_the_steps_a_link_has() -> None:
    sure, likely = link_confidence(1, 2), link_confidence(1, 1)

    assert alignment_confidence("n2.item", item_confirmed=True) == sure == Decimal("0.9")
    for rule in ("n2.title", "n2.item", "n2.name", "n2.skill", "n2.occupation"):
        assert alignment_confidence(rule) == likely == Decimal("0.7")
    # what a person confirmed makes a record sure, no name
    assert alignment_confidence("n2.title", item_confirmed=True) == likely
    assert (confidence_level(sure), confidence_level(likely)) == ("high", "middle")


def test_an_unknown_rule_has_no_confidence() -> None:
    with pytest.raises(ValueError, match="no rule"):
        alignment_confidence("n1.label")


def test_a_source_hash_tells_the_label_from_the_qualifier() -> None:
    assert source_hash("Folge", "") == source_hash("Folge", "")
    several = [("Folge", ""), ("Folge", "Mathematik"), ("FolgeMathematik", ""), ("Folge Mathematik", "")]
    assert len({source_hash(*each) for each in several}) == len(several)


@pytest.mark.parametrize(
    "base", ["https://example.org/", "https://example.org/occupation/", "http://a/concept/"]
)
def test_an_alignment_s_iri_is_under_the_base_of_what_it_is_of(base: str) -> None:
    source, alignment = UUID(int=1), UUID(int=2)

    for iri in (concept_iri(base, source), occupation_iri(base, source)):
        assert alignment_iri(iri, alignment) == f"{base}alignment/{alignment}"


def test_an_item_is_told_by_its_iri_and_nothing_else_is() -> None:
    assert item_id(target_iri("wikidata", "Q900000001")) == "Q900000001"
    no_items = ("", "P31", "Q0", "Q1/x", "Q1\n", "Q\u0661", "q1", "Q" + "9" * 17)
    others = [target_iri("wikidata", each) for each in no_items]
    others += [target_iri("gnd", "900000001"), "https://example.org/Q900000001", "Q900000001", ""]
    assert [item_id(each) for each in others] == [None] * len(others)
