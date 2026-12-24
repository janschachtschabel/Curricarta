"""N1's choice of concepts read (app/pipeline/n1_link_read.py; plan M3b E5): what an answer says beyond its
question is dropped and counted by its reason, whatever the curriculum's text told the model to say."""

from collections import Counter
from typing import Any
from uuid import UUID

import pytest

from app.db.candidates import Candidate
from app.db.concept_links import Holder
from app.pipeline.n1_link_read import MOST_OF_AN_ENTRY, Choice, ReadChoices, read_choices
from app.pipeline.prompts.n1_link import LinkItem

CURRENT = Candidate(UUID(int=1), "Stromstärke", None, {"text": 1}, 0.1)
VOLTAGE = Candidate(UUID(int=2), "Spannung", None, {"text": 2}, 0.1)


def item(key: str = "e1", text: str = "die Stromstärke und die Span-\nnung") -> LinkItem:
    return LinkItem(key, text, (Holder("decomposition", UUID(int=9)),), (CURRENT, VOLTAGE))


def choice(key: str = "e1", mention: str = "Stromstärke", **said: Any) -> dict[str, Any]:
    return {
        "itemId": key, "mentionText": mention, "candidate": None, "newLabel": None, "granularity": None,
        "broader": None,
    } | said  # fmt: skip


def read(*choices: dict[str, Any], items: tuple[LinkItem, ...] = (item(),)) -> ReadChoices:
    return read_choices({"choices": list(choices)}, items)


def test_candidates_and_new_labels_are_read_under_their_entry() -> None:
    found = read(
        choice(candidate=1),
        choice(mention="Spannung", newLabel="  Elektrische\n Spannung ", granularity="concept", broader=2),
        choice(" e2 ", "Licht", newLabel="Licht"),
        items=(item(), item("e2", "Licht")),
    )

    assert found.made == {
        "e1": [
            Choice("Stromstärke", CURRENT, 1),
            Choice("Spannung", label="Elektrische Spannung", granularity="concept", broader=VOLTAGE),
        ],
        "e2": [Choice("Licht", label="Licht")],
    }
    assert (found.dropped, found.unanswered) == (Counter(), [])


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        ({"candidate": 3}, "unknown_candidate"),
        ({"candidate": 0}, "unknown_candidate"),
        ({"candidate": -1}, "unknown_candidate"),
        ({"candidate": 1, "newLabel": "Strom"}, "candidate_and_label"),
        ({"candidate": 1, "mention": "Licht"}, "mention_not_verbatim"),
        ({"candidate": 1, "mention": " "}, "mention_not_verbatim"),
        ({"candidate": 1, "mention": "Strom\0stärke"}, "mention_not_verbatim"),
        ({"newLabel": "\N{EN DASH}"}, "label_unusable"),
        ({"newLabel": " "}, "label_unusable"),
        ({"newLabel": "Strom\0"}, "label_unusable"),
        ({"newLabel": "S" * 501}, "label_unusable"),
        ({"key": "e2", "candidate": 1}, "unknown_item"),
        ({"key": str(UUID(int=9)), "candidate": 1}, "unknown_item"),
    ],
)
def test_a_candidate_number_past_the_list_is_dropped(said: dict[str, Any], reason: str) -> None:
    found = read(choice(**said))

    assert (found.made, found.dropped, found.unanswered) == ({}, Counter({reason: 1}), ["e1"])


def test_a_dropped_choice_leaves_the_others() -> None:
    found = read(choice(candidate=9), choice(candidate=1), choice(candidate=1), choice())

    assert found.made == {"e1": [Choice("Stromstärke", CURRENT, 1)]}
    assert found.dropped == Counter(unknown_candidate=1, duplicate=1, none_beside_others=1)


def test_one_label_twice_is_one() -> None:
    found = read(choice(newLabel="Stromstärke"), choice(newLabel="die STROMSTÄRKE"))

    assert ([each.label for each in found.made["e1"]], found.dropped) == (
        ["Stromstärke"], Counter(duplicate=1),
    )  # fmt: skip


@pytest.mark.parametrize("broader", [0, 3])
def test_a_label_without_a_broader_one_of_the_list_is_kept(broader: int) -> None:
    found = read(choice(newLabel="Strom", broader=broader))

    assert (found.made["e1"][0].broader, found.dropped) == (None, Counter(unknown_broader=1))


@pytest.mark.parametrize("mention", ["Stromstärke", "", "anderes"])
def test_an_entry_that_names_no_concept_is_answered(mention: str) -> None:
    found = read(choice(mention=mention), choice(mention=mention))

    assert (found.made, found.dropped, found.unanswered) == ({"e1": []}, Counter(duplicate=1), [])


def test_an_entry_whose_one_choice_was_dropped_beside_none_stays_to_be_asked() -> None:
    found = read(choice(candidate=9), choice())

    assert (found.made, found.unanswered) == ({}, ["e1"])
    assert found.dropped == Counter(unknown_candidate=1, none_beside_others=1)


def test_an_answer_that_repeats_itself_is_bounded() -> None:
    found = read(*(choice(newLabel=f"Strom {number}") for number in range(MOST_OF_AN_ENTRY + 2)))

    assert (len(found.made["e1"]), found.dropped) == (MOST_OF_AN_ENTRY, Counter(too_many=2))
