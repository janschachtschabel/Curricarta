"""The school subjects a curriculum is counted by, and which of them a text names (plan M4 A1): the one whose
whole name is left once the words of a plan's title are off (app/domain/plan_words.py). A text of two subjects
names none, and so does one with any other word left, in brackets too.

The list is that of the register's seed, its spellings of one subject brought together (``SEED_KEYS``), and
what an editor may need beside. Where the seed files two subjects under one key - Ethik and Philosophie;
Sozialkunde, Politik and Wirtschaft -, and some Länder teach them as one, the finer subjects belong to a
``group``, a subject of the list too: the words of a plan or a hand say the finer one, the register the group
alone. A row of the map is a group: ``group_of`` leads to it from any key.

A new spelling, a new subject: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

import re
from dataclasses import dataclass
from typing import Final

from app.domain.plan_words import FOREIGN_LANGUAGE, parts_of
from app.domain.school_forms import forms_named
from app.domain.text import folded


@dataclass(frozen=True)
class Subject:
    key: str  # what is stored: [a-z-], for good
    name: str
    names: tuple[str, ...] = ()  # what else it is called, whole
    group: str | None = None  # the key of the subject in whose row it stands; None for its own
    apart: tuple[
        str, ...
    ] = ()  # names of one of several subjects taught beside each other, each its own plan


SUBJECTS: Final[tuple[Subject, ...]] = (
    Subject("arbeitslehre", "Arbeitslehre"),
    Subject("astronomie", "Astronomie"),
    Subject("biologie", "Biologie"),
    Subject("chemie", "Chemie"),
    Subject("chinesisch", "Chinesisch"),
    Subject("deutsch", "Deutsch"),
    Subject("englisch", "Englisch"),
    Subject("ethik", "Ethik", ("Ethik/Lebenskunde",), "philosophie-ethik"),
    Subject("franzoesisch", "Französisch"),
    Subject("geographie", "Erdkunde/Geographie", ("Erdkunde", "Geographie", "Geografie")),
    Subject("geschichte", "Geschichte"),
    Subject("gesellschaftslehre", "Gesellschaftslehre"),
    Subject("griechisch", "Griechisch", ("Altgriechisch",)),
    Subject("informatik", "Informatik"),
    Subject("italienisch", "Italienisch"),
    Subject("kunst", "Kunst", ("Kunsterziehung", "Bildende Kunst")),
    Subject("latein", "Latein"),
    Subject("mathematik", "Mathematik"),
    Subject("musik", "Musik"),
    Subject("naturwissenschaften", "Naturwissenschaften"),
    Subject("naturwissenschaften-technik", "NaWi/Technik",
            ("Naturwissenschaften/Technik", "Naturwissenschaften und Technik",
             "Naturwissenschaft und Technik", "NwT")),
    Subject("neuere-sprachen", "Neuere Sprachen"),
    Subject("paedagogik", "Pädagogik", ("Erziehungswissenschaft", "Erziehungswissenschaften")),
    Subject("philosophie", "Philosophie", (), "philosophie-ethik"),
    Subject("philosophie-ethik", "Philosophie/Ethik",
            ("Ethik/Philosophie", "Philosophie und Ethik", "Ethik und Philosophie")),
    Subject("physik", "Physik"),
    Subject("politik", "Politik/Sozialkunde",
            ("Politik", "Sozialkunde", "Sozialkunde/Politik", "Politische Bildung", "Politikwissenschaft",
             "Politik und Gesellschaft", "Gemeinschaftskunde"), "politik-wirtschaft"),
    Subject("politik-wirtschaft", "Wirtschaft/Politik/Sozialkunde",
            ("Politik/Wirtschaft", "Wirtschaft/Politik", "Politik-Wirtschaft", "Wirtschaft-Politik",
             "Politik und Wirtschaft", "Wirtschaft und Politik")),
    Subject("polnisch", "Polnisch"),
    Subject("portugiesisch", "Portugiesisch"),
    Subject("psychologie", "Psychologie"),
    Subject("rechtskunde", "Rechtskunde"),
    Subject("religion", "Religion",
            ("Religionslehre",), apart=
            ("Evangelische Religion", "Evangelische Religionslehre",
             "Katholische Religion", "Katholische Religionslehre",
             "Evangelische und Katholische Religion", "Evangelische und Katholische Religionslehre",
             "Evangelischer Religionsunterricht", "Katholischer Religionsunterricht")),
    Subject("russisch", "Russisch"),
    Subject("sachunterricht", "Sachunterricht",
            ("Sachkunde", "Heimat- und Sachunterricht", "Heimat- und Sachkunde")),
    Subject("sorbisch", "Sorbisch", ("Sorbisch/Wendisch",)),
    Subject("spanisch", "Spanisch"),
    Subject("sport", "Sport"),
    Subject("technik", "Technik"),
    Subject("theater", "Theater/Darstellendes Spiel", ("Theater", "Darstellendes Spiel")),
    Subject("tuerkisch", "Türkisch"),
    Subject("werken", "Werken/Technik", ("Werken",)),
    Subject("wirtschaft", "Wirtschaft", ("Wirtschaft/Berufs- und Studienorientierung", "WBS"),
            "politik-wirtschaft"),
    Subject("wirtschaftslehre", "Wirtschaftslehre", (), "politik-wirtschaft"),
)  # fmt: skip
# the row of each key the seed gives an entry (source_seed.subject_key), as it is written there
SEED_KEYS: Final[dict[str, str]] = {
    "Biologie": "biologie", "Chemie": "chemie", "Deutsch": "deutsch", "Englisch": "englisch",
    "Erdkunde": "geographie", "Ethik": "philosophie-ethik", "Französisch": "franzoesisch",
    "Geschichte": "geschichte", "Informatik": "informatik", "Kunst": "kunst", "Latein": "latein",
    "Musik": "musik", "Physik": "physik", "Religion": "religion", "Spanisch": "spanisch",
    "Sport": "sport", "Wirtschaft und Politik": "politik-wirtschaft", "astronomie": "astronomie",
    "biologie": "biologie", "chemie": "chemie", "deutsch": "deutsch", "englisch": "englisch",
    "erdkunde": "geographie", "ethik": "philosophie-ethik", "franzoesisch": "franzoesisch",
    "französisch": "franzoesisch", "geographie": "geographie", "geschichte": "geschichte",
    "griechisch": "griechisch", "informatik": "informatik", "italienisch": "italienisch",
    "kunst": "kunst", "mathematik": "mathematik", "musik": "musik",
    "naturwissenschaften": "naturwissenschaften",
    "naturwissenschaften-technik": "naturwissenschaften-technik", "neuere-sprachen": "neuere-sprachen",
    "philosophie": "philosophie-ethik", "physik": "physik", "portugiesisch": "portugiesisch",
    "psychologie": "psychologie", "rechtskunde": "rechtskunde", "religion": "religion",
    "russisch": "russisch", "sachkunde": "sachunterricht", "sozialkunde": "politik-wirtschaft",
    "sport": "sport", "technik": "technik", "theater": "theater", "werken": "werken",
    "wipo": "politik-wirtschaft", "wirtschaft": "politik-wirtschaft",
    "wirtschaftslehre": "politik-wirtschaft",
}  # fmt: skip
SUBJECT_KEYS: Final[frozenset[str]] = frozenset(subject.key for subject in SUBJECTS)

_GROUPS: Final = {subject.key: subject.group or subject.key for subject in SUBJECTS}
# what a subject is made of: named in brackets behind it, it is no second one
_MADE_OF: Final = {"naturwissenschaften": frozenset({"biologie", "chemie", "physik"})}
# what a vocational school is named for as well as a subject taught there: "Fachoberschule Wirtschaft"; the
# Eingangsklasse is the first of a vocational Gymnasium
_DIRECTIONS: Final = frozenset({
    "arbeitslehre", "informatik", "kunst", "musik", "naturwissenschaften", "naturwissenschaften-technik",
    "paedagogik", "psychologie", "sport", "technik", "wirtschaft", "wirtschaftslehre",
})  # fmt: skip
_VOCATIONAL_CLASS = re.compile(r"\b(?:eingangsklasse|fachhochschulreife)\b")
_KOLLEG = re.compile(r"\bkolleg\b")
_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_SIGNS = re.compile(r"\s*/\s*")
_DASHES = re.compile("[\u2010-\u2015\u2212]")


def plain_of(text: str) -> str:
    """The text as the names of subjects are looked for in it."""
    return _SIGNS.sub("/", _DASHES.sub("-", folded(text)).replace("&", "und"))


_BY_NAME: Final = {
    plain_of(name): subject.key
    for subject in SUBJECTS
    for name in (subject.name, *subject.names, *subject.apart)
}
_APART: Final = frozenset(plain_of(name) for subject in SUBJECTS for name in subject.apart)
_NAMED = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(_BY_NAME, key=len, reverse=True))) + r")\b")


def subjects_named(text: str) -> frozenset[str]:
    """The subjects whose names stand in the text, as words of their own; of a name within a longer one the
    longer alone."""
    return frozenset(_BY_NAME[found] for found in _NAMED.findall(plain_of(text)))


def subject_of(text: str) -> str | None:
    """The key of the one subject the text is for; None for a text with a word beside that no list knows, and
    for one that names a second subject."""
    plain = plain_of(text)
    if plain in _BY_NAME:
        return _BY_NAME[plain]
    outside = {_BY_NAME.get(part) for part in parts_of(_BRACKETS.sub("|", plain))}
    inside = {_BY_NAME.get(part) for bracket in _BRACKETS.findall(plain) for part in parts_of(bracket)}
    found = outside or inside
    if len(found) != 1:
        return None
    [subject] = found
    if subject is None or not (inside <= found or _made_of(subject, inside)):
        return None
    if subject == "deutsch" and FOREIGN_LANGUAGE.search(plain):  # another subject than the mother tongue's
        return None
    return None if subject in _DIRECTIONS and _for_a_vocational_school(plain) else subject


def _for_a_vocational_school(plain: str) -> bool:
    """Whether the text is for such a school alone; one in a list of schools is taught as the others are."""
    forms = forms_named(plain)
    return (
        forms == {"berufliche"}
        or _VOCATIONAL_CLASS.search(plain) is not None
        or (not forms and _KOLLEG.search(plain) is not None)
    )


def just_the_subject(plain: str, subject: str) -> bool:
    """Whether the folded text is a name of the subject that stands for all of it."""
    return _BY_NAME.get(plain) == subject and plain not in _APART


def _made_of(subject: str, parts: set[str | None]) -> bool:
    return len(parts) > 1 and parts <= _MADE_OF.get(subject, frozenset())


def group_of(key: str) -> str:
    """The key of the row of the map a subject stands in: its group's, or its own; another key stays."""
    return _GROUPS.get(key, key)


def subjects_under(key: str) -> list[str]:
    """The subject and, where it is a group, the finer ones that stand in its row."""
    return [subject.key for subject in SUBJECTS if key in (subject.key, subject.group)]


def meet(one: str, other: str) -> bool:
    """Whether two keys do not speak against each other: alike, or a subject and the group it belongs to."""
    return one == other or group_of(one) == other or group_of(other) == one
