"""What infoboxes, maps and charts leave at the beginning of a text (app/domain/infobox_remains.py). Every
text is invented."""
# ruff: noqa: RUF001 - the signs of minutes and the dashes the texts have

import time

import pytest

from app.domain.own_words import own_words

COORDINATES = "46.159722222222134.65305555556Koordinaten: 46° 9′ 35″ N, 134° 39′ 11″ O "
NOTICE = (
    "Bild gesucht Die Wikipedia wünscht sich an dieser Stelle ein Bild vom hier behandelten Ort. {}Falls du "
    "dabei helfen möchtest, erklärt die Anleitung, wie das geht. "
)
ASKED = NOTICE.format("Motiv: Glimm ").replace("Die Wikipedia", "Der Benutzer Flirr 7 (Diskussion)")


@pytest.mark.parametrize(
    ("title", "remains", "own"),
    [
        ("Glimm", "f0 f0 179 BW ", "Glimm ist erfunden."),
        ("Glimm", "f1 p1 p3 p5 ", "Das Glimm ist erfunden."),
        ("Glimm", "i7 i11 i13 ", "Der Glimm ist erfunden."),
        ("Glimm", "i16i16i18 ", "Der Glimm ist erfunden."),
        ("Glimm", "dep1 i7.2 f1 ", "Der Glimm ist erfunden."),
        ("Glimmtal", "f ", "Das Glimmtal ist erfunden."),
        ("Glimm", "pd1 fd2 ", "Der Glimm ist erfunden."),
        ("Glimm", "f9f10f8 ", "Die flirrende Insel Glimm ist erfunden."),
        ("Glimm", "f2 ", "Das ehemalige Glimm ist erfunden."),
        ("Glimm", "f2 ", "Als Glimm bezeichnet man Erfundenes."),
        ("Glimm", "f2 ", "„Glimm“ ist erfunden."),
        ("Glimm", "BW REGION1-BEZ=REGION2-BEZ ", "Das Glimm ist erfunden."),
        ("Glimm", "REGION1-BEZ=REGION2-BEZ ", "Das Glimm ist erfunden."),
        ("Glimm", "REGION1-BEZ=REGION2-BEZ ", "Zum Glimm führt nichts."),
        ("Glimm", "BW " + NOTICE.format(""), "Zum Glimm führt nichts."),
        ("Glimm", "BW ", "Der Glimm ist erfunden."),
        ("Glimm (Ort)", "BW ", "Glimm ist erfunden."),
        ("Glimm", "BW BW BW ", "Der Glimm ist erfunden."),
        ("Glimm", "BW BW f0 ", "Glimm ist erfunden."),
        ("BW Glimmbank", "BW BW ", "BW Glimmbank ist erfunden."),
        ("Glimm", "f0 353 ", "Glimm, flirrisch Glimo, ist erfunden."),
        ("Glimm", COORDINATES, "Glimm (flirrisch Glimo) ist erfunden."),
        ("Glimm", "-7.176373-76.688517Koordinaten: 7° 11′ S, 76° 41′ W ", "Der Glimm ist erfunden."),
        ("Glimm", "56.166667-3.2Koordinaten: 56° 10′ 0″ N, 3° 12′ 0,5″ W", "Der Glimm ist erfunden."),
        ("Glimm", "33.35374744.202369 ", "Glimm liegt nirgends."),
        ("Glimm (Krater)", "16.99 ", "Glimm ist ein erfundener Krater."),
        ("NGC 9999", "Datenbanklinks zu NGC 9999 ", "NGC 9999 ist erfunden."),
        ("Glimmspiele 1900/Teilnehmer (Glimmland)", "GLI ", "Glimmland nahm mit niemandem teil."),
        ("Glimm", NOTICE.format(""), "Das Glimm ist erfunden."),
        ("Glimm", NOTICE.format("Motiv: Rückseite ") + "BW ", "Das Glimm ist erfunden."),
        ("Glimm", ASKED, "Zum Glimm führt nichts."),
        ("Glimm", ASKED + ASKED + "BW ", "Das Glimm ist erfunden."),
        ("Glimm", "f" + COORDINATES, "Der Glimm ist erfunden."),
        ("Glimm", "Flirrmond" + COORDINATES, "Glimm ist erfunden."),
        ("Glimm", COORDINATES + NOTICE.format("") + "BW ", "Glimm ist erfunden."),
        ("Glimm", "fd2 Vorlage:Infobox Glanz/Wartung/Alte Parameter ", "Der Glimm ist erfunden."),
        ("Glimm", "f0 254 f0BW ", "Glimm ist erfunden."),
        (
            "Glimm",
            "46.6242910.06053Koordinaten: 46° 37′ N, 10° 3′ O; CH1903: 800772 / 167027 ",
            "Der Glimm ist es.",
        ),
        ("Glimm", "Wikipedia:WikiProjekt Flirr/Vergangenheit/fehlend ", "Die Liste der Glimm ist erfunden."),
        ("Glimm", "Karte mit allen Koordinaten: OSM | WikiMap ", "Der Glimm ist erfunden."),
        ("Glimm", "lwlflblelslh ", "Glimm ist erfunden."),
        ("Glimm", "f ", "Glimm ist erfunden."),
        ("Glimm (Mondkrater)", "400 ", "Glimm ist erfunden."),
        ("Olympische Geschichte Glimmlands", "GLI ", "Glimmland ist erfunden."),
        ("Medaillen aus Glimmland", "GLI ", "Das glimmende Komitee ist erfunden."),
        ("Gamma Glimm", "Datenbanklinks zu Gamma Glimm ", "γ Glimm ist erfunden."),
        # what follows a code is the title's own number
        ("100 Glimmer", "f1 ", "100 Glimmer ist erfunden."),
        ("1. FC Glimm", "f1 ", "1. FC Glimm ist erfunden."),
        ("orf.glimm", "f1 ", "orf.glimm ist erfunden."),
    ],
)
def test_what_was_left_there_is_cut_and_the_beginning_stays_whole(title: str, remains: str, own: str) -> None:
    assert own_words(remains + own, title) == own
    assert own_words(own, title) == own


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("F1 (Glimm)", "f1 Glimm ist erfunden."),
        ("P3", "P3 ist erfunden."),
        ("BW", "BW ist erfunden."),
        ("BW Glimmbank", "BW Glimmbank ist erfunden."),
        ("Glimmbank", "BW Bank ist ihr erfundener Name."),
        ("3sat", "3sat ist ein erfundener Sender."),
        ("46 Glimmer", "46 Glimmer ist erfunden."),
        ("1. FC Glimm", "1. FC Glimm ist erfunden."),
        ("9.9.9.9", "9.9.9.9 ist erfunden."),
        ("Glimmheller", "100 Glimmheller sind ein erfundener Flirr."),
        ("Glimm", "GLIM Glimm ist erfunden."),
        ("4.50 von Glimm", "4.50 von Glimm ist erfunden."),
        ("Glimmpreis", "3.50 Taler kostet der Glimm."),
        ("Glimm (Geschlecht)", "von Glimm war ein erfundener Name."),
        ("Glimmgeld", "3.50 Das ist sein erfundener Wert."),
        ("Glimmarmee", "GLI Truppen sind erfunden."),
        # three capitals that are no nation's
        ("Glimmland bei Olympischen Spielen", "NOK Glimmland ist das erfundene Komitee."),
        ("Olympische Tagung", "IOC Tagung ist ihr erfundener Name."),
        ("Bild gesucht", "Bild gesucht ist ein erfundener Film."),
        ("← (Zeichen)", "← ist ein Zeichen."),
        ("Glimmbahn", "Die Strecke Glimm – Flirr – Schimmer – Schein – Glanz – Funkel ist erfunden."),
        ("Glimmweg", "Im Glimm ist der Weg A – B – C – D – E – F erfunden."),
        ("Betrag", "Der Betrag |x| ist eine Zahl."),
        ("Schlachten bei Glimm", "Schlachten bei Glimm gab es nie."),
    ],
)
def test_a_real_beginning_stays(title: str, text: str) -> None:
    assert own_words(text, title) == text


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("Glimm", "f0 f0 flirrend ist es."),
        ("Glimm", "f1 1900 ist es erfunden."),
        ("Glimm", COORDINATES + "siehe dort."),
        ("Glimm", COORDINATES),
        # the notice without its end, and nothing behind it
        (
            "Glimm",
            "Bild gesucht Die Wikipedia wünscht sich an dieser Stelle ein Bild. Der Glimm ist erfunden.",
        ),
        ("Glimm", NOTICE.format("")),
        ("Glimm", ASKED[:90]),
        # the title went with its brackets, or before the comma
        ("Glimm", "[] bezeichnet eine erfundene Speise."),
        ("Glimm", "ist eine erfundene Gemeinde."),
        ("Glimm", ", kurz GLI, ist erfunden."),
        # navigation, charts, lists of names
        (
            "Glimmdorf",
            "Ortsratswahl 2021 Beteiligung: 74,42 % (+9,9 %p) % 40 30 20 10 0 33,73 % 24,69 % Glimm",
        ),
        (
            "Glimmwahl 1954",
            "Glimmwahl 1954 abgegebene Stimmen (in %) % 30 20 10 0 28,4 26,5 21,0 Glimm Flirr",
        ),
        ("Herrscher 1101", "Übersicht ◄◄ | ◄ | 1099 | 1100 | Herrscher 1101 | 1102 | ► | ►► Weitere"),
        ("1101", "Portal Glimm | Portal Flirr | Aktuelles | Kalender Der Glimm ist erfunden."),
        ("Glimm", "f1 Portal Glimm | Portal Flirr | Aktuelles | Kalender"),
        ("Glimmwahl 2003", "← 1998Glimmwahl 20032008 → (in %) % 60 50 40 Glimm Flirr"),
        (
            "Kampf um Glimm",
            "Schlachten des Glimmkriegs (1–2) 1. Phase: Glimm – Flirr – Schein – Glanz – Funkel",
        ),
        (
            "Glimmkrieg",
            "Schlachten des Glimmkriegs Glimm · Flirr · Schein · Glanz · Funkel Der Glimmkrieg ist",
        ),
    ],
)
def test_what_is_not_certain_has_no_introduction(title: str, text: str) -> None:
    assert own_words(text, title) is None


@pytest.mark.parametrize(
    ("many", "own"),
    [
        ("BW " * 20_000, "Der Glimm ist erfunden."),
        ("f0 " * 20_000, "Der Glimm ist erfunden."),
        ("f0" * 20_000 + " ", "Der Glimm ist erfunden."),
        ("BW " * 20_000, None),
        ("7" * 20_000, None),
        ("7." * 10_000, None),
    ],
    ids=["BW", "codes", "one word", "BW alone", "digits", "digits and points"],
)
def test_a_remain_many_times_over_takes_no_time(many: str, own: str | None) -> None:
    started = time.perf_counter()
    said = own_words(many + (own or "flirrt es."), "Glimm")

    assert said == (own or many + "flirrt es.")
    assert time.perf_counter() - started < 0.5
