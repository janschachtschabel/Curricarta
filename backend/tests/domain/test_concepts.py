"""The key two labels of one concept share, a competency's label, a confirmed concept's IRI (plan M3b A2)."""

from uuid import UUID

import pytest

from app.domain.concepts import competency_label, concept_iri, label_key, parted_label, shown_label

CONCEPT = UUID("01a16940-29e3-7bf4-86d3-421b72698f8e")


@pytest.mark.parametrize(
    "label",
    [
        "Stromstärke",
        "die Stromstärke",
        "Stromstärke ",
        "STROMSTÄRKE",
        "Stromsta\N{COMBINING DIAERESIS}rke",  # decomposed
        "der\n Stromstärke",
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


@pytest.mark.parametrize("article", ["der", "die", "das", "des", "dem", "den"])
def test_a_definite_article_is_dropped(article: str) -> None:
    assert label_key(f"{article.capitalize()} Kraft") == "kraft"


@pytest.mark.parametrize("article", ["ein", "eine", "eines", "einer", "einem", "einen"])
def test_an_indefinite_article_is_kept(article: str) -> None:
    assert label_key(f"{article.capitalize()} Kraft") == f"{article} kraft"


@pytest.mark.parametrize(
    ("one", "other"),
    [("Eine Welt", "Welt"), ("Maße", "Masse"), ("MA\N{LATIN CAPITAL LETTER SHARP S}E", "MASSE")],
)
def test_labels_of_two_concepts_have_two_keys(one: str, other: str) -> None:
    # equal keys are linked by rule, no model asked: what German tells apart stays apart
    assert label_key(one) != label_key(other)


@pytest.mark.parametrize(
    ("label", "key"),
    [
        ("Maße", "maße"),
        ("MA\N{LATIN CAPITAL LETTER SHARP S}E", "maße"),
        ("Ma-\nße", "maße"),  # parted before the ß
        ("MASSE", "masse"),
    ],
)
def test_a_sharp_s_is_kept_in_any_case(label: str, key: str) -> None:
    assert label_key(label) == key


def test_a_competency_is_labelled_by_its_content_and_its_operator() -> None:
    assert competency_label("Ohmsches Gesetz", "anwenden") == "Ohmsches Gesetz anwenden"


def test_the_iri_does_not_depend_on_the_label() -> None:
    # it is made of the base and the id alone: a concept renamed keeps it
    made = concept_iri("https://example.org/kk/", CONCEPT)

    assert made == "https://example.org/kk/concept/01a16940-29e3-7bf4-86d3-421b72698f8e"


def test_a_base_without_its_slash_is_refused() -> None:
    with pytest.raises(ValueError, match="base"):
        concept_iri("https://example.org/kk", CONCEPT)


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("  Der   Strom\t", "Der Strom"),
        ("Elektrischer\nStrom", "Elektrischer Strom"),
        ("Strom-\nstärke", "Stromstärke"),  # parted at a line's end, as its key has it
        ("Str\x1fo\x01m\x7f", "Strom"),
        ("\N{RIGHT-TO-LEFT OVERRIDE}Strom\N{LEFT-TO-RIGHT MARK}\N{FIRST STRONG ISOLATE}", "Strom"),
        ("Strom\N{SOFT HYPHEN}stärke\N{ZERO WIDTH SPACE}\N{ZERO WIDTH NO-BREAK SPACE}", "Stromstärke"),
        ("Strom\N{HANGUL FILLER}\N{BRAILLE PATTERN BLANK}", "Strom"),
        ("\N{HANGUL FILLER}", ""),
        # what they parted is one again
        ("Gewu\N{ZERO WIDTH SPACE}\N{COMBINING DIAERESIS}hl", "Gewühl"),
        ("Gewu\N{SOFT HYPHEN}\N{COMBINING DIAERESIS}hl", "Gewühl"),
        ("Strom-\N{ZERO WIDTH SPACE}\nstärke", "Stromstärke"),
        ("Strom\N{SOFT HYPHEN}\nstärke", "Stromstärke"),
        ("Au\N{COMBINING DIAERESIS}\N{ZERO WIDTH NON-JOINER}lage", "Aülage"),
        ("Auf\N{ZERO WIDTH NON-JOINER}lage", "Auflage"),  # a matter of setting, in this script
        ("می\N{ZERO WIDTH NON-JOINER}خواهم", "می\N{ZERO WIDTH NON-JOINER}خواهم"),
        ("क्\N{ZERO WIDTH JOINER}ष", "क्\N{ZERO WIDTH JOINER}ष"),
        ("می\N{ZERO WIDTH NON-JOINER}", "می"),
    ],
)
def test_a_label_is_kept_as_it_is_seen(typed: str, kept: str) -> None:
    assert shown_label(typed) == kept


@pytest.mark.parametrize(
    ("label", "parts"),
    [
        ("Strom (Gewässer)", ("Strom", "Gewässer")),
        ("Folge (Reihe (Mathematik))", ("Folge", "Reihe (Mathematik)")),
        ("Strom", ("Strom", "")),
        ("Strom ()", ("Strom ()", "")),
        ("Strom ( … )", ("Strom ( … )", "")),
        ("(Gewässer)", ("(Gewässer)", "")),
        ("… (Gewässer)", ("… (Gewässer)", "")),
        ("die - (X)", ("die - (X)", "")),  # an article and signs: no key of its own
        ("der … (Gewässer)", ("der … (Gewässer)", "")),
        ("der (Artikel)", ("der", "Artikel")),
        ("Schüler(innen)", ("Schüler(innen)", "")),
        ("Strom (Gewässer) messen", ("Strom (Gewässer) messen", "")),
    ],
)
def test_a_label_s_closing_parenthesis_is_its_qualifier(label: str, parts: tuple[str, str]) -> None:
    assert parted_label(label) == parts
