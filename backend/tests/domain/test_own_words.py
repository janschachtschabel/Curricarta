"""The notes templates leave in the text of an article (app/domain/own_words.py), taken out only where
it is certain where they end. Every text and every template here is invented."""

import pytest

from app.domain.introductions import introduction
from app.domain.own_words import own_words

NOTE = "Vorlage:Infobox Glanz/Wartung/"


@pytest.mark.parametrize(
    ("title", "text", "own"),
    [
        (
            "Glimm",
            f"{NOTE}NACHWEIS-GLANZ{NOTE}NACHWEIS-MAX-SCHEIN Der Glimm (auch Glim) ist erfunden.",
            "Der Glimm (auch Glim) ist erfunden.",
        ),
        (
            "Schimmerfeld",
            "Vorlage:Ort_in_Glimma/Wartung/ungültiger GLIM-Code Schimmerfeld ist ein Ort.",
            "Schimmerfeld ist ein Ort.",
        ),
        (
            "Lavara (Glimmer)",
            f"{NOTE}abweichendes Bild in Wikidata Lavara ist ein Ort.",
            "Lavara ist ein Ort.",
        ),
        (
            "Glimmo G188",
            f"{NOTE}Alte Parameter Der Glimmo G188B war ein Wagen.",
            "Der Glimmo G188B war ein Wagen.",
        ),
        ("Schein", "Vorlage:QS-GL/Schein Eine Schein ist erfunden.", "Eine Schein ist erfunden."),
        ("Glimm", "Vorlage:Panorama/Breite Glimm ist ein Berg.", "Glimm ist ein Berg."),
        ("Das Glimmen", f"{NOTE}Bild fehlt Das Glimmen ist ein Film.", "Das Glimmen ist ein Film."),
        (
            "1. GC Glimm",
            f"{NOTE}Alte Parameter Der 1. GC Glimm ist ein Verein.",
            "Der 1. GC Glimm ist ein Verein.",
        ),
        # the title is in the template's own name too
        ("Glanz (Band)", f"{NOTE}Bild fehlt Glanz ist eine Band.", "Glanz ist eine Band."),
        # its first word is in a label too, which another note follows
        ("Glimm", f"{NOTE}Bild Glimm{NOTE}X Der Glimm ist erfunden.", "Der Glimm ist erfunden."),
        ("Das Glimmen", f"{NOTE}Bild fehlt Das Andere ist erfunden.", None),
        # the words labels have with a capital
        ("Glimm", f"{NOTE}fehlender GLIM-Code Glimm ist erfunden.", "Glimm ist erfunden."),
        ("Glimm", f"{NOTE}siehe MAX-GLANZ Glimm ist erfunden.", "Glimm ist erfunden."),
        (
            "Glimmkirche",
            f"{NOTE}Widmung oder Patrozinium fehlt Die Glimmkirche ist erfunden.",
            "Die Glimmkirche ist erfunden.",
        ),
        ("Glimm", "Vorlage:QS-GL/Keine Begründung angegeben Glimm ist erfunden.", "Glimm ist erfunden."),
        ("Glimm", f"{NOTE}Federung Hinten Der Glimm ist erfunden.", "Der Glimm ist erfunden."),
        ("Glimm", f"{NOTE}GLIM_ID keine Zahl Glimm ist erfunden.", "Glimm ist erfunden."),
        # the words an article opens with, some way before the title and that inflected
        ("Glimm", f"{NOTE}Bild fehlt Der Große Glimm ist erfunden.", "Der Große Glimm ist erfunden."),
        ("Glimm", f"{NOTE}Bild fehlt Als Glimm bezeichnet man es.", "Als Glimm bezeichnet man es."),
        ("Glimm", f"{NOTE}NACHWEIS-GLANZAls Glimm bezeichnet man es.", "Als Glimm bezeichnet man es."),
        (
            "Glimm",
            f"{NOTE}Alte Parameter Unter einem Glimm versteht man es.",
            "Unter einem Glimm versteht man es.",
        ),
        ("Kleiner Glimm", f"{NOTE}BILD1 Der Kleine Glimm ist erfunden.", "Der Kleine Glimm ist erfunden."),
        (
            "Glimm",
            f"{NOTE}Funktion und Titel fehlt{NOTE}Gemeindefreies Gebiet Glimm ist es.",
            "Glimm ist es.",
        ),
        # a label run together, one with a number, and a map's codes behind it
        ("Glimm", f"{NOTE}KreisOhneFläche Glimm ist erfunden.", "Glimm ist erfunden."),
        ("Glimm", f"{NOTE}Para 11{NOTE}Para 05 Glimm ist erfunden.", "Glimm ist erfunden."),
        (
            "Glimm",
            f"{NOTE}Nebenbox f0 7357 BW Die Stadt Glimm ist erfunden.",
            "Die Stadt Glimm ist erfunden.",
        ),
        ("Glimm", f"{NOTE}Nebenbox f0 f0 2 Glimm ist erfunden.", "Glimm ist erfunden."),
        # the article hangs at the note
        ("Glimm", f"{NOTE}NACHWEIS-GLANZDer Glimm ist erfunden.", "Der Glimm ist erfunden."),
    ],
)
def test_a_text_starts_at_the_article_s_own_first_words(title: str, text: str, own: str | None) -> None:
    assert own_words(text, title) == own


@pytest.mark.parametrize(
    "text",
    [
        f"{NOTE}Bild fehlt Hier steht etwas anderes.",  # no title
        f"{NOTE}Bild fehlt",
        "Vorlage:Glanz Glimm ist erfunden.",  # no end of the template's name
        f"{NOTE}Bild fehlt Am Glimm liegt ein Ort.",
        f"{NOTE}Bild fehlt Südlich vom Glimm liegt ein Ort.",
        # the text's own first words, which nothing tells from a label's
        f"{NOTE}Bild fehlt Er heißt Glimm und ist erfunden.",
        f"{NOTE}Alte Parameter Flirra Glimm (geboren 1900) ist erfunden.",
        f"{NOTE}NACHWEIS-GLANZ Sir Glimm ist erfunden.",
        f"{NOTE}NACHWEIS-GLANZ Flirr-Schimmer Glimm ist erfunden.",
        f"{NOTE}NACHWEIS-GLANZ USS Glimm ist ein Schiff.",
        f"{NOTE}Bild fehlt 1900 Glimm ist erfunden.",
        f"{NOTE}NACHWEIS-GLANZ von Glimm ist ein erfundener Name.",
        "Vorlage:Panorama/ Sir Glimm ist erfunden.",
        # an article, and nothing of the title near
        f"{NOTE}Bild fehlt Der Flirr ist erfunden.",
        f"{NOTE}Zuschnitt Karat Der Glimm ist erfunden.",
        f"{NOTE}CodeGlimm ist erfunden, wie Glimm sagt.",  # its first words hang at the note
        f"{NOTE}Bild fehlt Hier steht etwas. Der Glimm ist erfunden.",
        f"{NOTE}Bild fehlt {'glanz ' * 20}Glimm ist erfunden.",  # so far behind it is no beginning
        f"{NOTE}Bild fehlt Glimmerberg ist erfunden.",
        f"{NOTE}Alt-Glimm ist erfunden.",
        f"{NOTE}Bild von Alt Glimm fehlt Der Glimm ist erfunden.",  # which of the two it is
        f"{NOTE}Bild zu altem Glimm fehlt Der Glimm ist erfunden.",
        f"{NOTE}Bild zu altem Glimm fehlt Glimm ist erfunden.",
        f"{NOTE}Bild fehlt Hier steht etwas. Dann {NOTE}X Glimm ist erfunden.",
        "Vorlage:Panorama/Der Glimm ist erfunden.",  # no label
        # the title within a note, which another follows
        f"{NOTE}der alte Glimm fehlt{NOTE}Bild Hier steht etwas anderes.",
    ],
)
def test_where_the_beginning_is_not_certain_there_is_none(text: str) -> None:
    assert own_words(text, "Glimm") is None


@pytest.mark.parametrize(
    ("text", "own"),
    [
        (f"Der Glimm ({NOTE}NACHWEIS-GLANZ) ist erfunden.", "Der Glimm ist erfunden."),
        (f"Der Glimm (alt {NOTE}A{NOTE}B-C) ist erfunden.", "Der Glimm (alt) ist erfunden."),
        (f"Der Glimm ist erfunden. {NOTE}NACHWEIS-GLANZ", "Der Glimm ist erfunden."),
        # and what parted it from the words beside it
        (f"Der Glimm, {NOTE}A, ist erfunden.", "Der Glimm, ist erfunden."),
        (f"Der Glimm ({NOTE}A; alt Glim) ist erfunden.", "Der Glimm (alt Glim) ist erfunden."),
        (f"Der Glimm (alt: {NOTE}A) ist erfunden.", "Der Glimm (alt) ist erfunden."),
        (f"Der Glimm ist erfunden: {NOTE}A. Er glänzt.", "Der Glimm ist erfunden. Er glänzt."),
        # where it ends nobody can say
        (f"Der Glimm ist erfunden. Er hat {NOTE}Alte Werte 300 Glanz.", "Der Glimm ist erfunden."),
        (f"Der Glimm ist erfunden.{NOTE}Alte Werte Er glänzt.", "Der Glimm ist erfunden."),
        (f"Der Glimm hat {NOTE}Alte Werte 300 Glanz. Er ist erfunden.", None),
        # behind one at the beginning
        (f"{NOTE}Bild fehlt Der Glimm ({NOTE}X) ist erfunden.", "Der Glimm ist erfunden."),
        # another's note is told as a word of the text
        ("Der Glimm hat die Vorlage: eine Zeichnung.", "Der Glimm hat die Vorlage: eine Zeichnung."),
        ("Der Glimm ist erfunden.", "Der Glimm ist erfunden."),
    ],
)
def test_a_note_within_goes_or_the_text_ends_before_it(text: str, own: str | None) -> None:
    said = own_words(text, "Glimm")

    assert (None if said is None else introduction(said)) == own
    assert said is None or own_words(said, "Glimm") == said


def test_a_note_behind_what_is_shown_costs_nothing() -> None:
    text = "Der Glimm " + "glänzt " * 100
    said = own_words(f"{text}{NOTE}Alte Werte 300 Glanz.", "Glimm")

    assert said is not None
    assert introduction(said) == introduction(text)
