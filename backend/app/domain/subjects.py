"""The school subjects a curriculum is counted by, and which of them a text names (plan M4 A1): by its whole
name, without a "Fach" before it or an addition in brackets. A text of two subjects names none.

The list is that of the register's seed, its spellings of one subject brought together (``SEED_KEYS``). Where
the seed itself files two subjects under one key - plans for Ethik and for Philosophie, for Sozialkunde,
Politik and Wirtschaft - they are one here: which of them a plan is, its entry does not say.

A new spelling, a new subject: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

import re
from dataclasses import dataclass
from typing import Final

from app.domain.text import folded


@dataclass(frozen=True)
class Subject:
    key: str  # what is stored: [a-z-], for good
    name: str
    names: tuple[str, ...] = ()  # what else it is called, whole


SUBJECTS: Final[tuple[Subject, ...]] = (
    Subject("astronomie", "Astronomie"),
    Subject("biologie", "Biologie"),
    Subject("chemie", "Chemie"),
    Subject("deutsch", "Deutsch"),
    Subject("englisch", "Englisch"),
    Subject("franzoesisch", "Französisch"),
    Subject("geographie", "Erdkunde/Geographie", ("Erdkunde", "Geographie", "Geografie")),
    Subject("geschichte", "Geschichte"),
    Subject("griechisch", "Griechisch", ("Altgriechisch",)),
    Subject("informatik", "Informatik"),
    Subject("italienisch", "Italienisch"),
    Subject("kunst", "Kunst", ("Kunsterziehung", "Bildende Kunst")),
    Subject("latein", "Latein"),
    Subject("mathematik", "Mathematik"),
    Subject("musik", "Musik"),
    Subject("naturwissenschaften", "Naturwissenschaften"),
    Subject("naturwissenschaften-technik", "NaWi/Technik",
            ("Naturwissenschaften/Technik", "Naturwissenschaften und Technik")),
    Subject("neuere-sprachen", "Neuere Sprachen"),
    Subject("philosophie-ethik", "Philosophie/Ethik", ("Philosophie", "Ethik", "Ethik/Lebenskunde")),
    Subject("physik", "Physik"),
    Subject("politik-wirtschaft", "Wirtschaft/Politik/Sozialkunde",
            ("Sozialkunde", "Politik", "Wirtschaft", "Politik/Wirtschaft", "Wirtschaft/Politik",
             "Politik und Wirtschaft", "Wirtschaft und Politik")),
    Subject("portugiesisch", "Portugiesisch"),
    Subject("psychologie", "Psychologie"),
    Subject("rechtskunde", "Rechtskunde"),
    Subject("religion", "Religion",
            ("Religionslehre", "Evangelische Religion", "Evangelische Religionslehre",
             "Katholische Religion", "Katholische Religionslehre")),
    Subject("russisch", "Russisch"),
    Subject("sachunterricht", "Sachunterricht", ("Sachkunde",)),
    Subject("spanisch", "Spanisch"),
    Subject("sport", "Sport"),
    Subject("technik", "Technik"),
    Subject("theater", "Theater/Darstellendes Spiel", ("Theater", "Darstellendes Spiel")),
    Subject("werken", "Werken/Technik", ("Werken",)),
    Subject("wirtschaftslehre", "Wirtschaftslehre"),
)  # fmt: skip
# the subject of each key the seed gives an entry (source_seed.subject_key), as it is written there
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
    "wirtschaftslehre": "wirtschaftslehre",
}  # fmt: skip
SUBJECT_KEYS: Final[frozenset[str]] = frozenset(subject.key for subject in SUBJECTS)

_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_FACH = re.compile(r"^fach\b\s*:?\s*")
_SIGNS = re.compile(r"\s*/\s*")


def _plain(text: str) -> str:
    return _SIGNS.sub("/", folded(text).replace("&", "und"))


_BY_NAME: Final = {
    _plain(name): subject.key for subject in SUBJECTS for name in (subject.name, *subject.names)
}
_NAMED = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(_BY_NAME, key=len, reverse=True))) + r")\b")


def subjects_named(text: str) -> frozenset[str]:
    """The subjects whose names stand in the text, as words of their own; of a name within a longer one the
    longer alone."""
    return frozenset(_BY_NAME[found] for found in _NAMED.findall(_plain(text)))


def subject_of(text: str) -> str | None:
    """The key of the subject the text is the name of; None for any other text, and for one that names a
    second subject beside, in brackets too."""
    name = _FACH.sub("", _plain(_BRACKETS.sub(" ", text)))
    found = _BY_NAME.get(name)
    return found if found is not None and subjects_named(text) == {found} else None
