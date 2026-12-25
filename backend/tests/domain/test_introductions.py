"""What Wikipedia says of an entry, as it is kept and shown (plan M3d B1): shortened, on one line, without
signs nobody sees, and the address of the article it is of. Every text here is invented."""

import pytest

from app.domain.introductions import INTRODUCTION_SIGNS, article_address, cleaned, introduction

SHORT = "Glimmern ist ein erfundenes Leuchten."


def filled(signs: int) -> str:
    """Words without a sentence's end, ``signs`` long."""
    return ("glimmer " * signs)[: signs - 1] + "x"


def test_a_short_text_stays_as_it_is_on_one_line() -> None:
    assert introduction(f"  {SHORT}\n\tEs\u00a0 ist selten. ") == f"{SHORT} Es ist selten."
    exact = filled(INTRODUCTION_SIGNS)
    assert introduction(exact) == exact


def test_an_introduction_ends_at_a_sentence_within_the_limit() -> None:
    first = filled(300) + "."
    second = "Das " + filled(200) + "."

    assert introduction(f"{first} {second} Danach {filled(300)}.") == f"{first} {second}"
    # its last sign may be the limit's
    whole = filled(INTRODUCTION_SIGNS - 1) + "."
    assert introduction(f"{whole} Danach mehr.") == whole
    assert introduction(f"{filled(INTRODUCTION_SIGNS)}. Danach mehr.") != f"{filled(INTRODUCTION_SIGNS)}."


@pytest.mark.parametrize("end", [".“", ".)", ".]", ".«"])
def test_a_sentence_ends_with_what_closes_it(end: str) -> None:
    opened = {".)": "(", ".]": "["}.get(end, "")
    first = f"{opened}{filled(100)}{end}"

    assert introduction(f"{first} Danach {filled(700)}") == first


@pytest.mark.parametrize(
    "dotted",
    ["z. B. Lampen", "am 3. Oktober", "im 19. Jahrhundert", "zum 100. Glimmerfest", "die 150. Ausgabe",
     "seit Glimmer XIV. Der", "von Dr. Glimmer", "und/oder (Glimmer. Und", "als Glanz [glims. X] und",
     "der sog. Glanz", "bzw. Lampen", "an A. Glimmer", "etwa 3.5 Meter", "das Glim. glimmt",
     "bei Glimmer & Co. KG", "bei Glimmer Inc. Der", "mit Glimmer Jr. Der", "seit dem 3. Sept. Und",
     "seit Jan. Und", "in Bd. Zwei", "von Glimmer (Hrsg.) Die", "von Hrsg. Glimmer", "bspw. Lampen",
     "mit Mr. Glimmer", "als Op. Glanz", "nach Dipl.-Ing. Glimmer", "nach Abb. 3 und", "nach Glimp. 3 und",
     "nach Xqrst. Und", "bei Glimmer Bros. Lampen", "bei Gebr. Glimmer", "bei Glimmer & Cie. Lampen",
     "bei Glimmer Nachf. Lampen", "nach Glimmer et al. Lampen", "von Joh. Glimmer", "von Wilh. Glimmer",
     "als Übers. Glimmer", "im Verl. Glimmer", "als Red. Glimmer", "von Präs. Glimmer", "der Fam. Glimmer",
     "von Rev. Glimmer", "von Col. Glimmer", "der Soc. Glimmer", "in Sta. Glimma", "in Glimma, Calif. Und",
     "in Glimma, Mass. Und", "im Gouv. Glimma",
     "und so weiter ... Der", "in Glimmert! Der", "in Wer glimmt? Der"],
)  # fmt: skip
def test_what_may_be_no_end_of_a_sentence_is_none(dotted: str) -> None:
    # a cut at a word says that something is left out; a wrong end says that nothing is
    assert introduction(f"{SHORT} Es leuchtet {dotted} {filled(700)}") == SHORT


def test_a_year_ends_a_sentence() -> None:
    first = "Erfunden wurde es im Jahr 1990."

    assert introduction(f"{first} Danach {filled(700)}") == first


def test_without_a_sentence_it_ends_at_a_word_and_says_so() -> None:
    cut = introduction(filled(5000))

    assert cut is not None
    assert cut.endswith("glimmer …")
    assert INTRODUCTION_SIGNS - 10 < len(cut) <= INTRODUCTION_SIGNS
    # a comma before what is left out says nothing
    assert introduction(f"{'a' * 500}, {'b' * 200}") == f"{'a' * 500} …"
    # one word alone is cut within it
    assert introduction("a" * 700) == "a" * (INTRODUCTION_SIGNS - 2) + " …"


def test_what_is_shortened_is_not_shortened_again() -> None:
    # the extract holds it shortened, and the load asks once more
    for text in (filled(5000), f"{SHORT} Es {filled(700)}", "a" * 700, f"{'a' * 598} {'b' * 200}"):
        once = introduction(text)

        assert once is not None
        assert len(once) <= INTRODUCTION_SIGNS
        assert introduction(once) == once


def test_control_and_direction_signs_go() -> None:
    signs = "\x00\x07\x9f\u200b\u200e\u200f\u202a\u202e\u2066\u2069\u061c\ufeff\ud800"

    assert introduction(f"Glim{signs}mern {signs} ist\x85selten\u2028.") == "Glimmern ist selten ."
    # what joins letters is spelling, in Persian among others
    persian = "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"
    assert introduction(persian) == persian


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("Glimm [] (alt Glim) ist", "Glimm (alt Glim) ist"), ("Glimm () ist", "Glimm ist"),
        ("Glimm ( , ) ist", "Glimm ist"), ("Glimm ( ; [ ]) ist", "Glimm ist"),
        ("Glimm [], ein Ort", "Glimm, ein Ort"),
        ("Glimm ([] alt Glim) ist", "Glimm (alt Glim) ist"),
        ("Glimm ([], alt Glim) ist", "Glimm (alt Glim) ist"),
        ("Glimm (alt Glim []) ist", "Glimm (alt Glim) ist"), ("[] Glimm ist", "Glimm ist"),
        ("Glimm [] () [] ist", "Glimm ist"),
        # a name with its brackets, and brackets that hold something
        ("glimm() ist", "glimm() ist"),
        ("Glimm (-) ist", "Glimm (-) ist"), ("Glimm [g] ist", "Glimm [g] ist"),
    ],
)  # fmt: skip
def test_brackets_left_empty_go(text: str, left: str) -> None:
    assert introduction(text) == left
    assert introduction(left) == left


def test_only_so_many_brackets_in_one_another_are_looked_into() -> None:
    # each takes a pass over the text: a hostile one would hold the load
    assert introduction("Glimm " + "[" * 10 + "]" * 10) == "Glimm"
    assert introduction("Glimm " + "[" * 12 + "]" * 12) == "Glimm [[]]"


def test_empty_brackets_alone_say_nothing() -> None:
    assert introduction(" [] ( , )") is None


def test_a_text_is_cleaned_and_not_shortened() -> None:
    # as the extract holds it
    long = filled(5000)

    assert cleaned(f" {long}\n\u200b{long} ") == f"{long} {long}"


@pytest.mark.parametrize("text", ["", " \n\t ", "\u200e\x00 \u202c", "\u200d \u200c"])
def test_a_text_that_says_nothing_is_none(text: str) -> None:
    assert introduction(text) is None


@pytest.mark.parametrize(
    ("title", "path"),
    [
        ("C#", "C%23"), ("Was ist Was?", "Was_ist_Was%3F"), ("100 %", "100_%25"),
        ("Größe", "Gr%C3%B6%C3%9Fe"), ("Folge (Mathematik)", "Folge_%28Mathematik%29"),
        ("A/B & C+D", "A%2FB_%26_C%2BD"), ('"><b>', "%22%3E%3Cb%3E"),
    ],
)  # fmt: skip
def test_an_address_takes_every_title(title: str, path: str) -> None:
    assert article_address(title) == f"https://de.wikipedia.org/wiki/{path}"
