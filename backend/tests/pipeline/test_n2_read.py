"""N2's choices read from an answer (app/pipeline/n2_read.py; plan M3c C4): a number of the list or nothing,
and what is dropped is counted. Every entry is invented."""

from typing import Any

import pytest

from app.pipeline.n2_read import Choice, ReadChoices, read_choices
from app.pipeline.prompts.n2 import ChoiceItem
from tests.pipeline.test_n2_prompt import found

FIRST, SECOND = found("Q900000001", "Folge"), found("Q900000002", "Folge (Film)", rank=2)
ITEM = ChoiceItem("e1", "Folge", "", (), None, None, (FIRST, SECOND))
OTHER = ChoiceItem("e2", "Reihe", "", (), None, None, (FIRST,))


def said(key: str, candidate: int | None, relation: str | None) -> dict[str, Any]:
    return {"itemId": key, "candidate": candidate, "relation": relation}


def read(*choices: dict[str, Any], system: Any = "esco") -> ReadChoices:
    return read_choices({"choices": list(choices)}, [ITEM, OTHER], system)


def test_a_choice_is_the_candidate_of_its_number() -> None:
    got = read(said(" e1 ", 2, "broadMatch"), said("e2", None, None))

    assert got.made == {"e1": Choice(2, SECOND, "broadMatch"), "e2": None}
    assert (dict(got.dropped), got.unanswered) == ({}, [])


@pytest.mark.parametrize("number", [0, -1, 3, 900000001])
def test_a_number_past_the_list_is_dropped(number: int) -> None:
    got = read(said("e1", number, "closeMatch"), said("e2", 1, "closeMatch"))

    assert (list(got.made), got.unanswered) == (["e2"], ["e1"])
    assert dict(got.dropped) == {"unknown_candidate": 1}


@pytest.mark.parametrize(
    ("choice", "reason"),
    [
        (said("e3", 1, "closeMatch"), "unknown_item"),
        (said("Q900000001", 1, "closeMatch"), "unknown_item"),
        (said("e1", None, "closeMatch"), "relation_alone"),
        (said("e1", 1, None), "relation_missing"),
    ],
)
def test_what_names_no_whole_choice_is_dropped(choice: dict[str, Any], reason: str) -> None:
    got = read(choice, said("e2", None, None))

    assert (got.made, got.unanswered, dict(got.dropped)) == ({"e2": None}, ["e1"], {reason: 1})


def test_a_second_choice_for_an_entry_is_dropped() -> None:
    got = read(
        said("e1", 9, "closeMatch"), said("e1", 1, "closeMatch"), said("e1", 2, "closeMatch"),
        said("e2", None, None), said("e2", 1, "closeMatch"),
    )  # fmt: skip

    assert got.made == {"e1": Choice(1, FIRST, "closeMatch"), "e2": None}
    assert dict(got.dropped) == {"unknown_candidate": 1, "duplicate": 2}


@pytest.mark.parametrize("relation", ["broadMatch", "closeMatch", None])
def test_an_item_of_wikidata_is_always_close(relation: str | None) -> None:
    got = read(said("e1", 1, relation), said("e2", None, relation), system="wikidata")

    assert got.made["e1"] == Choice(1, FIRST, "closeMatch")
    assert dict(got.dropped) == ({} if relation is None else {"relation_alone": 1})
