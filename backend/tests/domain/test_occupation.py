"""An occupation in the words of a document and of the directory (app/domain/occupation.py; plan M3c F1): the
forms of a name, the words that name one, and which it is. Every name and code is invented."""

import pytest

from app.domain.occupation import (
    Named,
    OccupationName,
    named_in,
    occupation_key,
    occupation_keys,
    search_words,
)

FALTER = OccupationName("99998", "Glimmerfalter/in")
KNICKER = OccupationName("99999", "Glimmerknicker/in")


def names(*named: tuple[str, str]) -> list[OccupationName]:
    return [OccupationName(code, name) for code, name in named]


@pytest.mark.parametrize(
    ("text", "forms"),
    [
        ("Glimmerfalter/in", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfalter/-in", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfalter(in)", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfalter*in", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfalter:in", ("glimmerfalter", "glimmerfalterin")),
        ("GlimmerfalterIn", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfalter/Glimmerfalterin", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfalter und Glimmerfalterin", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfalterin / Glimmerfalter", ("glimmerfalter", "glimmerfalterin")),
        ("Glimmerfrau/Glimmermann", ("glimmermann", "glimmerfrau")),
        ("Glimmermann/-frau", ("glimmermann", "glimmerfrau")),
        ("Glimmermann/frau", ("glimmermann", "glimmerfrau")),
        ("Glimmerfrau/-mann", ("glimmermann", "glimmerfrau")),
        ("Glimmerkoch/Glimmerköchin", ("glimmerkoch", "glimmerköchin")),
        ("Glimmergehilfe/Glimmergehilfin", ("glimmergehilfe", "glimmergehilfin")),
        ("Glimmernde/r Falter/in", ("glimmernder falter", "glimmernde falterin")),
        ("Glimmerkraft", ("glimmerkraft",)),
        # what stands between a name and its field says nothing, nor how the field is set apart
        ("Glimmermann/-frau für Funkel", ("glimmermann funkel", "glimmerfrau funkel")),
        ("Glimmermann/-frau - Funkel", ("glimmermann funkel", "glimmerfrau funkel")),
        ("Glimmerfalter/Glimmerfalterin Fachrichtung Funkel",
         ("glimmerfalter funkel", "glimmerfalterin funkel")),
        ("Glimmerfalter/in (Funkel)", ("glimmerfalter funkel", "glimmerfalterin funkel")),
        # a hyphen is the word's own, whichever way it is written, also over a line's end
        ("IT-Glimmer-Falter/in", ("itglimmerfalter", "itglimmerfalterin")),
        ("Glimmer-\nfalter/in", ("glimmerfalter", "glimmerfalterin")),
        ("IT-\nGlimmerfalter/in", ("itglimmerfalter", "itglimmerfalterin")),
        # two that are no forms of one name are two names
        ("Falter und Knicker", ("falter und knicker",)),
        ("\N{EN DASH} (1)", ("1",)),
        ("\N{EN DASH}", ()),
    ],
)  # fmt: skip
def test_the_forms_of_a_name(text: str, forms: tuple[str, ...]) -> None:
    assert occupation_keys(text) == forms


def test_the_forms_of_a_name_are_one_key() -> None:
    written = ["Glimmerfalter/in", "Glimmerfalterin", "Glimmerfalter", "Glimmerfalterin/Glimmerfalter"]

    assert {occupation_key(each) for each in written} == {"glimmerfalter"}
    assert {occupation_key(each) for each in ("Glimmermann/-frau", "Glimmerfrau")} == {"glimmermann"}
    assert occupation_key("Glimmerkraft") == "glimmerkraft"
    assert occupation_key("\N{EN DASH}") == ""


@pytest.mark.parametrize(
    "text",
    ["Glimmerfalter/-in", "Glimmerfalterin", "Beruf: GLIMMERFALTER", "Glimmerfalter und Glimmerfalterin"],
)
def test_both_forms_of_a_name_are_one_occupation(text: str) -> None:
    found = named_in(text, [KNICKER, FALTER])

    assert isinstance(found, Named)
    assert found.name == FALTER


def test_the_two_forms_as_names_of_their_own_are_one_occupation() -> None:
    both = names(("99998", "Glimmermann"), ("99998", "Glimmerfrau"))

    found = named_in("Glimmermann/Glimmerfrau", both)

    assert isinstance(found, Named)
    assert occupation_key(found.name.name) == "glimmermann"


def test_the_longest_name_wins() -> None:
    longer = OccupationName("99997", "Glimmerfalter/in - Funkel")

    found = named_in("Rahmenlehrplan Glimmerfalter und Glimmerfalterin für Funkel", [FALTER, longer])

    assert found == Named(longer, "Glimmerfalter und Glimmerfalterin für Funkel")


def test_a_name_within_a_word_is_none() -> None:
    for text in ("Glimmerfaltermeister", "Oberglimmerfalter", "Glimmerfalter-Ausbildung", "IT-Glimmerfalter",
                 "Glimmerfalter/in-Ausbildung", "Glimmerfalter/-innenausbildung"):  # fmt: skip
        assert named_in(text, [FALTER]) is None, text
    assert named_in("Glimmermann/-frau-Ausbildung", names(("99998", "Glimmermann/-frau"))) is None
    # but another word behind the stroke is one of its own
    for text in ("Glimmerfalter/Innenausbauer", "GLIMMERFALTER/INDUSTRIEFALTER", "Glimmerfalter/-innen"):
        assert named_in(text, [FALTER]) is not None, text
    assert named_in("", [FALTER]) is None


def test_what_follows_the_training_occupation_counts_before_the_whole_text() -> None:
    text = "Für Glimmerknickerinnen und lange Glimmerknicker/in: Ausbildungsberuf Glimmerfalter/in"

    assert named_in(text, [KNICKER, FALTER]) == Named(FALTER, "Glimmerfalter/in")
    # nothing named behind it: the whole text
    assert named_in("Glimmerknicker/in, anerkannter Ausbildungsberuf seit 1999", [KNICKER, FALTER]) == Named(
        KNICKER, "Glimmerknicker/in"
    )


def test_a_name_of_two_codes_is_left_open() -> None:
    both = names(("99998", "Glimmerfalter/in"), ("99999", "Glimmerfalter/in"))

    assert named_in("Glimmerfalter/in", both) == "open"
    # nor is a shorter name taken in its place
    assert named_in("Glimmerfalter/in Funkel", [
        OccupationName("99990", "Glimmerfalter/in"),
        *names(("99998", "Glimmerfalter/in - Funkel"), ("99999", "Glimmerfalter/in - Funkel")),
    ]) == "open"  # fmt: skip


def test_two_names_of_one_length_are_left_open() -> None:
    text = "Falter und Kniffe"

    assert named_in(text, names(("99998", "Falter"), ("99999", "Kniffe"))) == "open"


def test_the_words_a_name_is_searched_by() -> None:
    # in a form that is part of either, as it is written; the parts of a word with hyphens; none too short
    assert search_words("Die IT-Glimmer-Falterin für Funkel, die Glimmerfrau 2") == {
        "Glimmer", "Falte", "Falterin", "Funkel", "Glimmerfrau", "Glimmermann",
    }  # fmt: skip
    assert "Angestellte" in search_words("Angestellter")


def test_a_mention_is_no_longer_than_a_link_holds() -> None:
    long = named_in(
        "Glimmerknicker " + "für " * 600 + "Lampen", names(("99999", "Glimmerknicker/in - Lampen"))
    )

    assert isinstance(long, Named) and len(long.mention) == 2000
