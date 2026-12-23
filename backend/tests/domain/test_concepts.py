"""The key two labels of one concept share, a competency's label, a confirmed concept's IRI (plan M3b A2)."""

from uuid import UUID

import pytest

from app.domain.concepts import competency_label, concept_iri, label_key

CONCEPT = UUID("01a16940-29e3-7bf4-86d3-421b72698f8e")


@pytest.mark.parametrize(
    "label",
    [
        "Stromstärke",
        "die Stromstärke",
        "Stromstärke ",
        "STROMSTÄRKE",
        "Stromsta\N{COMBINING DIAERESIS}rke",  # decomposed
        "einer\n Stromstärke",
        "Strom-\nstärke",  # parted at a line's end
    ],
)
def test_a_label_and_its_article_have_one_key(label: str) -> None:
    assert label_key(label) == "stromstärke"


@pytest.mark.parametrize(
    ("label", "key"),
    [
        ("Die", "die"),  # an article alone is the label's own word
        ("Das Der-Die-Das-Spiel", "der-die-das-spiel"),
        ("die Eine Welt", "eine welt"),  # one article goes, not two
        ("Einheit", "einheit"),
        ("C++", "c++"),
    ],
)
def test_one_leading_article_and_nothing_else_is_dropped(label: str, key: str) -> None:
    assert label_key(label) == key


@pytest.mark.parametrize("label", ["\N{EN DASH}", "", " \n", "\N{ZERO WIDTH SPACE}", "die \N{EN DASH}"])
def test_a_label_of_signs_alone_has_no_key(label: str) -> None:
    with pytest.raises(ValueError, match="no key"):
        label_key(label)


def test_a_competency_is_labelled_by_its_content_and_its_operator() -> None:
    assert competency_label("Ohmsches Gesetz", "anwenden") == "Ohmsches Gesetz anwenden"


def test_the_iri_does_not_depend_on_the_label() -> None:
    # it is made of the base and the id alone: a concept renamed keeps it
    made = concept_iri("https://example.org/kk/", CONCEPT)

    assert made == "https://example.org/kk/concept/01a16940-29e3-7bf4-86d3-421b72698f8e"


def test_a_base_without_its_slash_is_refused() -> None:
    with pytest.raises(ValueError, match="base"):
        concept_iri("https://example.org/kk", CONCEPT)
