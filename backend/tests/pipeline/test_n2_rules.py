"""The rules that link a concept to authority data without a model (app/pipeline/n2_rules.py; plan M3c C2):
only what is beyond doubt is linked, anything else is left open. Every entry is invented."""

import uuid
from decimal import Decimal
from typing import Any

import pytest

from app.db.alignment_lookup import DueSource
from app.db.authority_search import Found
from app.pipeline.n2_rules import (
    LOOKUP,
    RECONCILIATION,
    Decision,
    decide_record,
    decide_skill,
    decide_title,
    keys_of,
)

OPEN, NONE = Decision("open"), Decision("none")
MIDDLE, HIGH = Decimal("0.7"), Decimal("0.9")
ITEM = "Q900000001"


def concept(label: str, qualifier: str = "", *alternatives: str, of: str = "content") -> DueSource:
    return DueSource(uuid.uuid4(), of, label, qualifier, alternatives, "a" * 64)


def found(id: str, label: str, **changes: Any) -> Found:
    values = {
        "kind": "item", "description": None, "code": None, "same_as": None, "ambiguous": False,
        "version": "1", "rank": 1,
    } | changes  # fmt: skip
    return Found(id=id, label=label, **values)


def skill(number: int, label: str, **changes: Any) -> Found:
    iri = f"http://data.europa.eu/esco/skill/00000000-0000-0000-0000-{number:012}"
    return found(iri, label, **({"kind": "skill"} | changes))


def test_the_only_title_of_a_word_is_linked() -> None:
    title = found(ITEM, "Erfundene Folge")

    decided = decide_title(concept("die erfundene Folge"), [title, title])  # found by two keys: one entry

    assert decided == Decision("linked", title, "n2.title", RECONCILIATION, MIDDLE)
    assert decide_title(concept("Erfundene Folge"), []) == NONE


def test_a_word_of_two_titles_is_left_open() -> None:
    plain, qualified = found(ITEM, "Folge"), found("Q900000002", "Folge (Mathematik)")

    assert decide_title(concept("Folge"), [plain, qualified]) == OPEN
    assert decide_title(concept("Folge"), [qualified]) == OPEN  # what it is said of, the concept does not say
    assert decide_title(concept("Folge"), [plain, found("Q900000002", "FOLGE")]) == OPEN


def test_a_disambiguation_page_is_never_linked() -> None:
    assert decide_title(concept("Folge"), [found(ITEM, "Folge", ambiguous=True)]) == OPEN
    page = found(ITEM, "Folge (Mathematik)", ambiguous=True)
    assert decide_title(concept("Folge", "Mathematik"), [page]) == OPEN
    # nor does it leave the word to the other title
    pages = [found(ITEM, "Folge"), found("Q900000002", "Folge (Begriffsklärung)", ambiguous=True)]
    assert decide_title(concept("Folge"), pages) == OPEN


def test_a_qualifier_picks_its_title() -> None:
    plain, meant = found(ITEM, "Folge"), found("Q900000002", "Folge (Mathematik)")
    other = found("Q900000003", "Folge (Film)")

    decided = decide_title(concept("Folge", "Mathematik"), [plain, meant, other])

    assert (decided.outcome, decided.target, decided.rule_id) == ("linked", meant, "n2.title")
    assert decide_title(concept("Folge", "Biologie"), [plain, meant]) == OPEN
    assert decide_title(concept("Folge", "Mathematik"), [plain]) == OPEN
    twice = found("Q900000004", "Folge (mathematik)")
    assert decide_title(concept("Folge", "Mathematik"), [meant, twice]) == OPEN


def test_a_label_with_a_parenthesis_of_its_own_is_left_open() -> None:
    assert decide_title(concept("Folge (Mathematik)"), [found(ITEM, "Folge (Mathematik)")]) == OPEN
    assert decide_title(concept("Folge (Mathematik)"), [found(ITEM, "Folge")]) == OPEN


def test_an_alternative_opens_a_case_and_links_none() -> None:
    source = concept("Erfundene Folge", "", "Erfundene Reihe")
    row, sequence = found(ITEM, "Erfundene Reihe"), found("Q900000002", "Erfundene Folge")

    assert decide_title(source, [row]) == OPEN
    assert decide_title(source, [row, sequence]).target == sequence
    assert decide_record(source, {}, [], [found("900000001", "Erfundene Reihe")]) == OPEN


@pytest.mark.parametrize(("confirmed", "confidence"), [(True, HIGH), (False, MIDDLE)])
def test_a_gnd_record_follows_the_item(confirmed: bool, confidence: Decimal) -> None:
    record = found("900000001", "Ganz anders genannt", kind="subject", same_as=ITEM)
    named = found("900000002", "Folge", kind="subject")

    decided = decide_record(concept("Folge"), {ITEM: confirmed}, [record], [named])

    assert decided == Decision("linked", record, "n2.item", LOOKUP, confidence)


def test_two_records_of_one_item_are_left_open() -> None:
    records = [found(number, "Folge", same_as=ITEM) for number in ("900000001", "900000002")]

    assert decide_record(concept("Folge"), {ITEM: True}, records, []) == OPEN


def test_an_item_no_record_names_leaves_the_name_open() -> None:
    named = found("900000001", "Folge")

    # the name links only where there is no item to go by
    assert decide_record(concept("Folge"), {ITEM: True}, [], [named]) == OPEN
    assert decide_record(concept("Folge"), {ITEM: True}, [], []) == NONE


def test_a_concept_of_two_items_is_left_open() -> None:
    record = found("900000001", "Folge", same_as=ITEM)

    assert decide_record(concept("Folge"), {ITEM: True, "Q900000002": False}, [record], []) == OPEN


def test_the_only_record_of_a_name_is_linked() -> None:
    plain, qualified = found("900000001", "Folge"), found("900000002", "Folge (Mathematik)")

    decided = decide_record(concept("Folge"), {}, [], [plain, plain])

    assert decided == Decision("linked", plain, "n2.name", RECONCILIATION, MIDDLE)
    assert decide_record(concept("Folge", "Mathematik"), {}, [], [qualified]).target == qualified
    assert decide_record(concept("Folge"), {}, [], [qualified]) == OPEN
    assert decide_record(concept("Folge", "Mathematik"), {}, [], [plain]) == OPEN
    assert decide_record(concept("Folge"), {}, [], [plain, qualified]) == OPEN
    assert decide_record(concept("Folge"), {}, [], []) == NONE


def test_a_name_that_is_another_s_variant_is_left_open() -> None:
    named, by_its_variant = found("900000001", "Folge"), found("900000002", "Erfundene Reihe")

    assert decide_record(concept("Folge"), {}, [], [named, by_its_variant]) == OPEN
    assert decide_record(concept("Folge"), {}, [], [by_its_variant]) == OPEN


def test_an_entry_named_by_signs_alone_is_no_one_s_match() -> None:
    signs = found("900000001", "?!")  # found by a variant: its own name has no key

    assert decide_title(concept("Fragezeichen"), [signs]) == OPEN
    assert decide_record(concept("Fragezeichen"), {}, [], [signs]) == OPEN
    assert decide_skill(concept("Fragezeichen"), [skill(1, "?!")], []) == OPEN


def test_masse_is_not_masze() -> None:
    assert decide_title(concept("Maße"), [found(ITEM, "Masse")]) == OPEN
    assert decide_record(concept("Maße"), {}, [], [found("900000001", "Masse")]) == OPEN


@pytest.mark.parametrize("label", ["Folgen erfinden", "Reihen erfinden"], ids=["label", "alternative"])
def test_a_competency_is_linked_by_any_of_its_names(label: str) -> None:
    source = concept("Folgen erfinden", "", "Reihen erfinden", of="competency")
    meant, like = skill(1, label), skill(2, "Listen erfinden")

    assert decide_skill(source, [meant], [like, meant]) == Decision(
        "linked", meant, "n2.skill", RECONCILIATION, MIDDLE
    )


def test_a_competency_of_two_skills_or_of_none_is_not_linked() -> None:
    source = concept("Folgen erfinden", "", "Reihen erfinden", of="competency")
    first, second = skill(1, "Folgen erfinden"), skill(2, "Reihen erfinden")

    assert decide_skill(source, [first, second], []) == OPEN
    # one found by a name that is not its own: by another skill's variant, or alone by that
    assert decide_skill(source, [first, skill(3, "Listen erfinden")], []) == OPEN
    assert decide_skill(source, [skill(3, "Listen erfinden")], []) == OPEN
    assert decide_skill(source, [], [skill(3, "Listen erfinden")]) == OPEN
    assert decide_skill(source, [], []) == NONE
    # with a qualifier only what says it too
    assert decide_skill(concept("Folgen erfinden", "Musik", of="competency"), [first], []) == OPEN


def test_an_occupation_is_no_skill() -> None:
    source = concept("Folgen erfinden", of="competency")
    occupation = skill(1, "Folgen erfinden", kind="occupation")

    assert decide_skill(source, [occupation], []) == NONE
    assert decide_skill(source, [occupation, skill(2, "Folgen erfinden")], []).outcome == "linked"


def test_a_concept_is_looked_up_by_all_it_may_be_called() -> None:
    assert keys_of(concept("die Folge", "", "Reihe (Mathematik)", "Folge")) == ("folge", "reihe")
    # the title with the qualifier has a base of its own where the label has a parenthesis
    assert keys_of(concept("Folge (a)", "b")) == ("folge", "folge (a)")
