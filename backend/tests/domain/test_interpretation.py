"""A decomposition checked back against its statement's wording, and how sure the pipeline is of what the
model read (plan M3b A2). The rules are the ontology's: which kinds are decomposed and what the check back
finds is compared with its shapes."""

import re
from collections.abc import Sequence
from decimal import Decimal

import pytest
from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import SKOS

from app.core.settings import REPOSITORY_ONTOLOGY
from app.domain.interpretation import (
    DECOMPOSED_KINDS,
    Check,
    backcheck,
    confidence_level,
    decomposition_confidence,
    link_confidence,
)
from app.pipeline.shacl_child import validate_graph

CUR = Namespace("https://w3id.org/wlo/curriculum/core#")
CV = Namespace("https://w3id.org/wlo/curriculum/vocab#")
WORDING = "Die Lernenden wählen Messgeräte aus und begründen ihre Wahl zunehmend sachgerecht."


def test_the_kinds_decomposed_are_those_the_shape_allows() -> None:
    shapes = (REPOSITORY_ONTOLOGY / "ontologie" / "cur-shapes.ttl").read_text(encoding="utf-8")
    vocabulary = Graph().parse(REPOSITORY_ONTOLOGY / "ontologie" / "cur-vokabular.ttl")
    [rule] = re.findall(r"Zerlegt wird nur.*?NOT IN \((.*?)\)", shapes, re.DOTALL)
    allowed = re.findall(r"cv:(\w+)", rule)

    assert {str(vocabulary.value(CV[name], SKOS.notation)) for name in allowed} == DECOMPOSED_KINDS


def test_a_separable_verb_is_found_by_its_first_word() -> None:
    assert backcheck("Die Lernenden wählen Messgeräte aus", "wählen … aus", "Messgeräte", (), True) == ()


def test_an_object_not_in_the_wording_is_told() -> None:
    checks = backcheck(WORDING, "wählen … aus", "geeignete Messgeräte", (), True)

    assert decomposition_confidence(checks) == Decimal("0.4")
    assert checks == ("object_not_verbatim",)


@pytest.mark.parametrize(
    ("action", "object_text", "parts", "lemma_known", "told"),
    [
        ("auswählen", "Messgeräte", (), True, ("action_not_verbatim",)),
        ("begründen", "ihre Wahl", ("zunehmend", "sachgerecht"), True, ()),
        ("begründen", "ihre Wahl", ("sicher", "im Team"), True, ("part_not_verbatim",)),  # once
        ("begründen", "ihre Wahl", (), False, ("lemma_unknown",)),
        (
            "nennen",
            "Ursachen",
            ("sicher",),
            False,
            ("object_not_verbatim", "action_not_verbatim", "part_not_verbatim", "lemma_unknown"),
        ),
        ("begründen", " ", ("",), True, ("object_not_verbatim", "part_not_verbatim")),  # nothing is no quote
        ("", "ihre Wahl", (), True, ("action_not_verbatim",)),
    ],
)
def test_each_part_out_of_the_wording_is_told_by_its_code(
    action: str, object_text: str, parts: Sequence[str], lemma_known: bool, told: tuple[Check, ...]
) -> None:
    assert backcheck(WORDING, action, object_text, parts, lemma_known) == told


def test_a_part_is_compared_as_wordings_are() -> None:
    # how the page set it says nothing: case, a word parted at a line's end, the space between words
    wording = "Die Lernenden beschreiben Zusammen-\nhänge  von\nSpannung und Strom."

    assert backcheck(wording, "Beschreiben", "Zusammenhänge von Spannung", (), True) == ()


def test_the_back_check_finds_what_the_ontology_s_shape_finds() -> None:
    cases = [
        ("wählen … aus", "Messgeräte"),
        ("auswählen", "Messgeräte"),
        ("begründen", "ihre Wahl"),
        ("Begründen", "IHRE WAHL"),
        ("begründen", "die Wahl"),
        ("begründen sicher", "ihre Wahl"),  # the first word alone is looked for
    ]
    data = Graph()
    for place, (action, object_text) in enumerate(cases):
        made, statement = (URIRef(f"https://example.org/{kind}/{place}") for kind in ("dec", "st"))
        data.add((statement, RDF.type, CUR.Statement))
        data.add((statement, CUR.verbatim, Literal(WORDING, lang="de")))
        data.add((made, RDF.type, CUR.Decomposition))
        data.add((made, CUR.decomposes, statement))
        data.add((made, CUR.actionText, Literal(action)))
        data.add((made, CUR.objectText, Literal(object_text)))

    found = {
        result.focus
        for result in validate_graph(REPOSITORY_ONTOLOGY, data)
        if result.shape == "DecompositionBackcheckShape"
    }

    told = {
        f"https://example.org/dec/{place}"
        for place, (action, object_text) in enumerate(cases)
        if backcheck(WORDING, action, object_text, (), True)
    }
    assert told == found == {"https://example.org/dec/1", "https://example.org/dec/4"}


@pytest.mark.parametrize(
    ("checks", "confidence"),
    [
        ((), "0.9"),
        (("lemma_unknown",), "0.7"),
        (("action_not_verbatim",), "0.4"),
        (("part_not_verbatim", "lemma_unknown"), "0.4"),
    ],
)
def test_a_decomposition_is_as_sure_as_its_back_check(checks: tuple[Check, ...], confidence: str) -> None:
    assert decomposition_confidence(checks) == Decimal(confidence)


@pytest.mark.parametrize(
    ("best_rank", "channels", "confidence"),
    [
        (1, 2, "0.9"),
        (1, 3, "0.9"),
        (1, 1, "0.7"),
        (3, 1, "0.7"),
        (2, 2, "0.7"),  # two channels make a second place no first
        (4, 1, "0.5"),
        (4, 2, "0.5"),
        (None, 0, "0.5"),  # a new label
    ],
)
def test_a_link_is_as_sure_as_its_candidate_s_rank(
    best_rank: int | None, channels: int, confidence: str
) -> None:
    assert link_confidence(best_rank, channels) == Decimal(confidence)


def test_a_rank_counts_from_one() -> None:
    with pytest.raises(ValueError, match="rank"):
        link_confidence(0, 2)


@pytest.mark.parametrize("channels", [0, -1])
def test_a_rank_no_channel_gave_is_refused(channels: int) -> None:
    with pytest.raises(ValueError, match="channel"):
        link_confidence(1, channels)


@pytest.mark.parametrize(
    ("confidence", "level"),
    [("0.9", "high"), ("0.89", "middle"), ("0.7", "middle"), ("0.5", "low"), ("0.4", "low"), (None, None)],
)
def test_a_confidence_is_told_as_a_step(confidence: str | None, level: str | None) -> None:
    assert confidence_level(None if confidence is None else Decimal(confidence)) == level
