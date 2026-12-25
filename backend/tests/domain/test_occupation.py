"""An occupation in the words of a document and of the directory (app/domain/occupation.py; plan M3c F1): the
forms of a name, the words that name one, and which it is. Every name and code is invented."""

from collections.abc import Sequence

import pytest

from app.domain import occupation
from app.domain.occupation import (
    Named,
    OccupationName,
    Open,
    index_of,
    mention_of,
    occupation_key,
    occupation_keys,
    said_words,
    search_words,
    still_said,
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


def named_in(text: str, some: Sequence[OccupationName]) -> Named | Open | None:
    return occupation.named_in(text, index_of(some))


def left_open(text: str, some: Sequence[OccupationName]) -> set[str]:
    """The codes in question; none where the text is not open."""
    found = named_in(text, some)
    return {name.code for name in found.names} if isinstance(found, Open) else set()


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

    assert left_open("Glimmerfalter/in", both) == {"99998", "99999"}
    # nor is a shorter name taken in its place
    funkel = names(("99998", "Glimmerfalter/in - Funkel"), ("99999", "Glimmerfalter/in - Funkel"))
    general = OccupationName("99990", "Glimmerfalter/in")
    assert left_open("Glimmerfalter/in Funkel", [general, *funkel]) == {"99998", "99999"}


# A trade of one word, one whose man's name is of another stem, two of one name and two fields, a general one
TRADES = names(
    ("99990", "Falter/in"), ("99991", "Knoch/Knöchin"), ("99992", "Glimmermann/-frau - Einzelfunkel"),
    ("99993", "Fachlampner/in - Flackerei"), ("99994", "Fachlampner/in - Schimmerei"),
    ("99995", "Funkler/in"), ("99996", "Lampenist/in"),
)  # fmt: skip


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("Falter und Funkler", {"99990", "99995"}),
        ("Falter/Funkler", {"99990", "99995"}),
        ("Ausbildungsberufe Knoch/Knöchin und Falter/Falterin", {"99990", "99991"}),
        ("Funkler/Glimmermann im Einzelfunkel", {"99992", "99995"}),
        # a plural is a sign of the second
        ("Berufsschule für Knöche und Falter", {"99990", "99991"}),
        ("Falter und Lampenisten", {"99990", "99996"}),
        ("Falter und Knöchinnen", {"99990", "99991"}),
        ("Falter und Glimmerleute im Einzelfunkel", {"99990", "99992"}),
        # a field the directory's name does not have
        ("Funkler für Geräte und Systeme", {"99995"}),
        ("Funkler/in im Betrieb", {"99995"}),
        ("Funkler in Teilzeit", {"99995"}),
        ("Funkler/-in, Fachrichtung Geräte", {"99995"}),
        ("Funkler (Schwerpunkt: Geräte)", {"99995"}),
        ("Funkler mit dem Schwerpunkt Geräte", {"99995"}),
        ("Glimmermann im Einzelfunkel, Fachrichtung Lampen", {"99992"}),
        # two fields of one name
        ("Fachlampner Flackerei und Schimmerei", {"99993"}),
        ("Fachlampner/in Flackerei/Schimmerei", {"99993"}),
        # a field it has not, set apart by a sign or by nothing
        ("Funkler - Garten- und Landschaftslicht", {"99995"}),
        ("Funkler/-in \N{EN DASH} Netztechnik", {"99995"}),
        ("Funkler (Energie- und Gebäudelicht)", {"99995"}),
        ("Funkler Netztechnik", {"99995"}),
        ("Staatlich geprüfter Funkler, Netztechnik", {"99995"}),
        ("Funkler: Netztechnik", {"99995"}),
        ("Funkler 3D-Licht", {"99995"}),
        ("Glimmermann im Einzelfunkel (Netztechnik)", {"99992"}),
        # an occupation the directory has not
        ("Funkler und Holzwerker", {"99995"}),
        ("Funkler bzw. Holzwerker", {"99995"}),
        ("Funkler, Holzwerker", {"99995"}),
        ("Funkler/Holzwerker", {"99995"}),
        ("Funkler + Beifunkler", {"99995"}),
        ("Funkler & Holzwerker", {"99995"}),
        # nor one before it
        ("Holzwerker und Funkler", {"99995"}),
        ("Holzwerker/Funkler", {"99995"}),
        ("Holz- oder Lichtwerker, Funkler", {"99995"}),
        ("Rahmenlehrplan Holzwerker/-in + Funkler/-in", {"99995"}),
        ("Ausbildungsberufe Holzwerker sowie Glimmermann im Einzelfunkel", {"99992"}),
        # also behind what says nothing
        ("Funkler, Lehrplan 2020, Netztechnik", {"99995"}),
        ("Funkler in Klasse 10 (Netztechnik)", {"99995"}),
    ],
)
def test_what_names_more_than_the_hit_is_left_open(text: str, codes: set[str]) -> None:
    assert left_open(text, TRADES) == codes


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Knoch/Knöchin", "99991"),
        ("Falter und Falterin", "99990"),
        ("Falter, Falterinnen", "99990"),
        ("Glimmermann im Einzelfunkel/Glimmerfrau im Einzelfunkel", "99992"),
        ("Glimmermann und Glimmerfrau im Einzelfunkel", "99992"),
        ("Fachlampner für Flackerei und Fachlampnerin für Flackerei", "99993"),
        # the end of a sentence ends what is said of it
        ("Der Falter. Für die Praxis", "99990"),
        ("Rahmenlehrplan Falter/in, Berufsschule", "99990"),
        # what the training is for goes before all else
        ("Für Falter und Funkler: Ausbildungsberuf Knoch/Knöchin", "99991"),
    ],
)
def test_one_occupation_in_all_its_forms_is_one_hit(text: str, code: str) -> None:
    found = named_in(text, TRADES)

    assert isinstance(found, Named)
    assert found.name.code == code


@pytest.mark.parametrize(
    "text",
    [
        "Rahmenlehrplan für den Ausbildungsberuf Funkler/Funklerin",
        "Funkler/in - Rahmenlehrplan",
        "Funkler/-in, Lehrplan für die Berufsschule, Klassen 10 bis 12",
        "Bildungsplan Funkler/in (Berufsschule, Fachklasse)",
        "Funkler, 1. Ausbildungsjahr",
        "Funklerin Lernfelder 1-4",
        "Funkler im 2. Ausbildungsjahr, Lernfeld 5",
        "Funkler/in in der Fassung vom 3. Mai 2019",
        "Funkler (Beschluss der Konferenz vom 01.02.2003)",
        "Funkler/in, Stand: August 2021",
        "FUNKLER/IN \N{EN DASH} RAHMENLEHRPLAN 2020/21",
        "Funkler Fachstufe II",
        "Funkler (m/w/d)",
        "Funkler, 3-jährig",
        "Lehrplan, Funkler/in",
        "Berufsschule und Fachschule: Klasse 10, Funkler",
        "Berufsfeld Licht. Und Funkler",
        "Handreichung Netztechnik Funkler",
        "Rahmenlehrplan Funkler Sachsen-Anhalt",
        "Bayern, Funkler/in, Fachstufe",
        "Funkler/in in Nordrhein-Westfalen",
        "Funkler, Thüringer Lehrplan",
        "Funkler (Sächsischer Lehrplan)",
    ],
)
def test_the_words_of_an_ordinary_title_say_nothing_of_the_occupation(text: str) -> None:
    found = named_in(text, TRADES)

    assert isinstance(found, Named)
    assert found.name.code == "99995"


def test_a_plural_alone_names_nothing() -> None:
    assert named_in("Berufsschule der Knöche", TRADES) is None


def test_the_words_a_name_is_searched_by() -> None:
    # in a form that is part of either, as it is written; the parts of a word with hyphens; none too short
    assert search_words("Die IT-Glimmer-Falterin für Funkel, die Glimmerfrau 2") == {
        "Glimmer", "Falte", "Falterin", "Funkel", "Glimmerfrau", "Glimmermann",
    }  # fmt: skip
    assert "Angestellte" in search_words("Angestellter")
    # and what its singular may have
    assert {"Knoch", "Knöch"} <= search_words("Knöche")
    assert {"Lampenist"} <= search_words("Lampenisten")
    assert {"Glimmermann"} <= search_words("Glimmerleute")


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Glimmerfalterin und Glimmerknicker", "Glimmerfalterin"),
        ("Glimmerfalter für Geräte", "Glimmerfalter"),
        ("Glimmerfalter/in, Glimmerknicker/in", "Glimmerfalter/in"),
        ("Lampenbau/Glimmerfalter(in)", "Glimmerfalter(in)"),
        ("Glimmerfalter und Glimmerfalterin", "Glimmerfalter und Glimmerfalterin"),
        ("Glimmerfalter im Ausbildungsberuf Glimmerfalterin", "Glimmerfalterin"),  # as named_in reads it
        ("Glimmerfalters Lampen", None),
        ("Glimmerfaltern Lampen geben", None),  # of more than one
        ("", None),
    ],
)
def test_the_words_a_text_has_for_one_name(text: str, words: str | None) -> None:
    assert mention_of(text, FALTER) == words


def test_the_words_for_a_name_are_no_longer_than_a_link_holds() -> None:
    said = mention_of(
        "Glimmerknicker " + "für " * 600 + "Lampen", OccupationName("9", "Glimmerknicker Lampen")
    )

    assert said is not None and len(said) == 2000


def test_the_words_of_a_text_as_written_with_both_forms_of_a_name_as_one() -> None:
    assert said_words("Glimmermann und Glimmerfrau für Lampen (m/w/d)") == [
        "Glimmermann und Glimmerfrau", "Lampen", "m", "w", "d",
    ]  # fmt: skip
    assert said_words("Falter /-in, Knicker(in) %") == ["Falter /-in", "Knicker(in)"]


@pytest.mark.parametrize(
    ("mention", "text", "stands"),
    [
        ("Glimmerfalterin", "Rahmenlehrplan  Glimmerfalterin, neu", True),
        ("Glimmerfalter für Lampen", "Glimmerfalter für\nLampen und Geräte", True),
        ("Glimmerfalter(in)", "Lampenbau/Glimmerfalter(in", True),  # closed as the mention was
        ("Glimmerfalterin", "Rahmenlehrplan Glimmerknickerin", False),
        ("Glimmerfalter", "Glimmerfalterin", False),  # a part of a word is none
        ("falter", "Glimmerfalter", False),
        ("Glimmerfalter für Lampen", "Glimmerfalter für Geräte und Lampen", False),
        ("Glimmerfalterin", "", False),
    ],
)
def test_whether_the_words_of_a_mention_still_stand(mention: str, text: str, stands: bool) -> None:
    assert still_said(mention, ["Lehrplan", text]) is stands


def test_a_mention_cut_to_its_length_still_stands() -> None:
    text = "Glimmerknicker " + "für " * 600 + "Lampen"
    said = mention_of(text, OccupationName("99999", "Glimmerknicker/in - Lampen"))

    assert said is not None and still_said(said, [text])


def test_a_mention_is_no_longer_than_a_link_holds() -> None:
    long = named_in(
        "Glimmerknicker " + "für " * 600 + "Lampen", names(("99999", "Glimmerknicker/in - Lampen"))
    )

    assert isinstance(long, Named) and len(long.mention) == 2000
