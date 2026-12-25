"""The rules that link a concept to authority data without a model (app/pipeline/n2_rules.py; plan M3c C2):
only what is beyond doubt is linked, anything else is left open. Every entry is invented."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from decimal import Decimal
from typing import Any

import pytest

from app.db.alignment_lookup import DueSource
from app.db.authority_search import Found
from app.db.occupation_search import EscoOccupations
from app.domain.alignment import base_key
from app.pipeline.n2_rules import (
    LOOKUP,
    RECONCILIATION,
    Decision,
    decide_occupation,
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


def title_of(source: DueSource, entries: Sequence[Found]) -> Decision:
    """What is decided where each of ``entries`` is found by the keys its own name has, or by the label's."""
    keys = keys_of(source)
    own = {key: [each for each in entries if by(each) == key] for key in keys}
    own[keys[0]] += [each for each in entries if by(each) not in keys]
    return decide_title(source, own)


def by(entry: Found) -> str | None:
    try:
        return base_key(entry.label)
    except ValueError:
        return None


def record_of(
    source: DueSource, items: Mapping[str, bool], of_items: Sequence[Found], named: Sequence[Found],
    *, refused: Collection[str] = (), has_title: bool = False,
) -> Decision:  # fmt: skip
    return decide_record(source, items, of_items, named, refused=refused, has_title=has_title)


def test_the_only_title_of_a_word_is_linked() -> None:
    title = found(ITEM, "Erfundene Folge")

    decided = title_of(concept("erfundene Folge"), [title, title])  # found by two keys: one entry

    assert decided == Decision("linked", title, "n2.title", RECONCILIATION, MIDDLE)
    assert title_of(concept("Erfundene Folge"), []) == NONE


def test_a_word_of_two_titles_is_left_open() -> None:
    plain, qualified = found(ITEM, "Folge"), found("Q900000002", "Folge (Mathematik)")

    assert title_of(concept("Folge"), [plain, qualified]) == OPEN
    assert title_of(concept("Folge"), [qualified]) == OPEN  # what it is said of, the concept does not say
    assert title_of(concept("Folge"), [plain, found("Q900000002", "FOLGE")]) == OPEN


def test_a_disambiguation_page_is_never_linked() -> None:
    assert title_of(concept("Folge"), [found(ITEM, "Folge", ambiguous=True)]) == OPEN
    page = found(ITEM, "Folge (Mathematik)", ambiguous=True)
    assert title_of(concept("Folge", "Mathematik"), [page]) == OPEN
    # nor does it leave the word to the other title
    pages = [found(ITEM, "Folge"), found("Q900000002", "Folge (Begriffsklärung)", ambiguous=True)]
    assert title_of(concept("Folge"), pages) == OPEN


def test_a_qualifier_picks_its_title() -> None:
    plain, meant = found(ITEM, "Folge"), found("Q900000002", "Folge (Mathematik)")
    other = found("Q900000003", "Folge (Film)")

    decided = title_of(concept("Folge", "Mathematik"), [plain, meant, other])

    assert (decided.outcome, decided.target, decided.rule_id) == ("linked", meant, "n2.title")
    assert title_of(concept("Folge", "Biologie"), [plain, meant]) == OPEN
    assert title_of(concept("Folge", "Mathematik"), [plain]) == OPEN
    twice = found("Q900000004", "Folge (mathematik)")
    assert title_of(concept("Folge", "Mathematik"), [meant, twice]) == OPEN


@pytest.mark.parametrize(
    ("label", "other"),
    [("Welle", "Die Welle"), ("die Welle", "Welle"), ("Elan", "ELAN"), ("Neue Zeit", "neue zeit")],
)
def test_another_name_of_one_key_is_left_open(label: str, other: str) -> None:
    content, competency = concept(label), concept("Folgen erfinden", "", label, of="competency")

    assert title_of(content, [found(ITEM, other)]) == OPEN
    assert title_of(concept(label, "Film"), [found(ITEM, f"{other} (Film)")]) == OPEN
    assert record_of(content, {}, [], [found("900000001", other)]) == OPEN
    assert decide_skill(competency, [skill(1, other)], like=False) == OPEN


def test_an_entry_of_which_the_word_is_a_variant_holds_its_title_back() -> None:
    title, other = found(ITEM, "Folge"), found("Q900000002", "Reihe")
    qualified = found(ITEM, "Folge (Mathematik)")

    # "Reihe" is an alternative's own title there, and found by the label all the same
    source = concept("Folge", "", "Reihe")
    assert decide_title(source, {"folge": [title, other], "reihe": [other]}) == OPEN
    assert decide_title(source, {"folge": [title], "reihe": [other]}).target == title
    assert decide_title(concept("Folge", "Mathematik"), {"folge": [qualified, other]}) == OPEN


def test_a_label_with_a_parenthesis_of_its_own_is_left_open() -> None:
    assert title_of(concept("Folge (Mathematik)"), [found(ITEM, "Folge (Mathematik)")]) == OPEN
    assert title_of(concept("Folge (Mathematik)"), [found(ITEM, "Folge")]) == OPEN


def test_an_alternative_opens_a_case_and_links_none() -> None:
    source = concept("Erfundene Folge", "", "Erfundene Reihe")
    row, sequence = found(ITEM, "Erfundene Reihe"), found("Q900000002", "Erfundene Folge")

    assert title_of(source, [row]) == OPEN
    assert title_of(source, [row, sequence]).target == sequence
    assert record_of(source, {}, [], [found("900000001", "Erfundene Reihe")]) == OPEN


@pytest.mark.parametrize(("confirmed", "confidence"), [(True, HIGH), (False, MIDDLE)])
def test_a_gnd_record_follows_the_item(confirmed: bool, confidence: Decimal) -> None:
    record = found("900000001", "Ganz anders genannt", kind="subject", same_as=ITEM)
    named = found("900000002", "Folge", kind="subject")

    decided = record_of(concept("Folge"), {ITEM: confirmed}, [record], [named])

    assert decided == Decision("linked", record, "n2.item", LOOKUP, confidence)


def test_two_records_of_one_item_are_left_open() -> None:
    records = [found(number, "Folge", same_as=ITEM) for number in ("900000001", "900000002")]

    assert record_of(concept("Folge"), {ITEM: True}, records, []) == OPEN


def test_an_item_no_record_names_leaves_the_name_open() -> None:
    named = found("900000001", "Folge")

    # the name links only where there is no item to go by
    assert record_of(concept("Folge"), {ITEM: True}, [], [named]) == OPEN
    assert record_of(concept("Folge"), {ITEM: True}, [], []) == NONE


def test_a_concept_of_two_items_is_left_open() -> None:
    record = found("900000001", "Folge", same_as=ITEM)

    assert record_of(concept("Folge"), {ITEM: True, "Q900000002": False}, [record], []) == OPEN


def test_the_only_record_of_a_name_is_linked() -> None:
    plain, qualified = found("900000001", "Folge"), found("900000002", "Folge (Mathematik)")

    decided = record_of(concept("Folge"), {}, [], [plain, plain])

    assert decided == Decision("linked", plain, "n2.name", RECONCILIATION, MIDDLE)
    assert record_of(concept("Folge", "Mathematik"), {}, [], [qualified]).target == qualified
    assert record_of(concept("Folge"), {}, [], [qualified]) == OPEN
    assert record_of(concept("Folge", "Mathematik"), {}, [], [plain]) == OPEN
    assert record_of(concept("Folge"), {}, [], [plain, qualified]) == OPEN
    assert record_of(concept("Folge"), {}, [], []) == NONE


def test_a_record_of_a_rejected_item_is_never_linked() -> None:
    record = found("900000001", "Folge", same_as=ITEM)

    assert record_of(concept("Folge"), {}, [], [record], refused=[ITEM]) == OPEN
    assert record_of(concept("Folge"), {ITEM: False}, [record], [], refused=[ITEM]) == OPEN
    assert record_of(concept("Folge"), {}, [], [record], refused=["Q900000002"]).target == record


def test_a_name_wikidata_has_a_title_of_links_no_record() -> None:
    record = found("900000001", "Folge", kind="place")

    assert record_of(concept("Folge"), {}, [], [record], has_title=True) == OPEN
    assert record_of(concept("Folge"), {}, [], [record]).target == record
    # the item decides then
    assert record_of(concept("Folge"), {ITEM: False}, [record], [], has_title=True).target == record


def test_a_name_that_is_another_s_variant_is_left_open() -> None:
    named, by_its_variant = found("900000001", "Folge"), found("900000002", "Erfundene Reihe")

    assert record_of(concept("Folge"), {}, [], [named, by_its_variant]) == OPEN
    assert record_of(concept("Folge"), {}, [], [by_its_variant]) == OPEN


def test_an_entry_named_by_signs_alone_is_no_one_s_match() -> None:
    signs = found("900000001", "?!")  # found by a variant: its own name has no key

    assert title_of(concept("Fragezeichen"), [signs]) == OPEN
    assert record_of(concept("Fragezeichen"), {}, [], [signs]) == OPEN
    assert decide_skill(concept("Fragezeichen"), [skill(1, "?!")], like=False) == OPEN


def test_masse_is_not_masze() -> None:
    assert title_of(concept("Maße"), [found(ITEM, "Masse")]) == OPEN
    assert record_of(concept("Maße"), {}, [], [found("900000001", "Masse")]) == OPEN


@pytest.mark.parametrize("label", ["Folgen erfinden", "Reihen erfinden"], ids=["label", "alternative"])
def test_a_competency_is_linked_by_any_of_its_names(label: str) -> None:
    source = concept("Folgen erfinden", "", "Reihen erfinden", of="competency")
    meant = skill(1, label)

    assert decide_skill(source, [meant], like=True) == Decision(
        "linked", meant, "n2.skill", RECONCILIATION, MIDDLE
    )


def test_a_competency_of_two_skills_or_of_none_is_not_linked() -> None:
    source = concept("Folgen erfinden", "", "Reihen erfinden", of="competency")
    first, second = skill(1, "Folgen erfinden"), skill(2, "Reihen erfinden")

    assert decide_skill(source, [first, second], like=False) == OPEN
    # one found by a name that is not its own: by another skill's variant, or alone by that
    assert decide_skill(source, [first, skill(3, "Listen erfinden")], like=False) == OPEN
    assert decide_skill(source, [skill(3, "Listen erfinden")], like=False) == OPEN
    assert decide_skill(source, [], like=True) == OPEN
    assert decide_skill(source, [], like=False) == NONE
    # with a qualifier only what says it too
    assert decide_skill(concept("Folgen erfinden", "Musik", of="competency"), [first], like=False) == OPEN


def test_an_occupation_is_no_skill() -> None:
    source = concept("Folgen erfinden", of="competency")
    occupation = skill(1, "Folgen erfinden", kind="occupation")

    assert decide_skill(source, [occupation], like=False) == NONE
    assert decide_skill(source, [occupation, skill(2, "Folgen erfinden")], like=False).outcome == "linked"


def test_a_concept_is_looked_up_by_all_it_may_be_called() -> None:
    assert keys_of(concept("die Folge", "", "Reihe (Mathematik)", "Folge")) == ("folge", "reihe")
    # the title with the qualifier has a base of its own where the label has a parenthesis
    assert keys_of(concept("Folge (a)", "b")) == ("folge", "folge (a)")


def test_an_occupation_is_linked_to_the_only_one_of_its_name() -> None:
    first, second = (found(f"http://data.europa.eu/esco/occupation/{n}", "Glimmer") for n in "12")

    def decided(*named: Found) -> Decision:
        return decide_occupation(EscoOccupations((first, second), frozenset(each.id for each in named)))

    assert decided(second) == Decision("linked", second, "n2.occupation", LOOKUP, MIDDLE)
    assert decided(first, second) == OPEN  # two of the name
    assert decided() == OPEN  # candidates alone propose nothing
    assert decide_occupation(EscoOccupations((), frozenset())) == NONE
