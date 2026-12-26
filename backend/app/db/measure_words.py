"""Invented words for the measure of the candidate search (plan M3b I1; app/db/measure_candidates.py):
concepts of labels that read like German ones, and texts that speak of them, the same of one seed. But for
``COMMON`` no word is anybody's.

What makes the search by words work is imitated: a few words stand in many labels, compounds begin and end
alike, words share their derivations ("ung", "keit"), and short words are the end of others by accident, as
"rand" is of "Brand" - of the thousands of syllables many end as a shorter one reads.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from app.domain.concepts import label_key

# Said in very many labels and texts, whatever the subject
COMMON: Final = ("Aufbau", "Grundlagen", "Beispiel", "Eigenschaften", "Zusammenhang", "Bedeutung")
# Few enough that their joinings meet: "Brand" ends as "Rand" reads, "Schelle" as "Elle"
_ONSETS: Final = (
    *"bdfghklmnrstwz",
    *("bl", "br", "fl", "gr", "kl", "kr", "sch", "schl", "st", "str", "tr"),
    "",
    "",
)
_NUCLEI: Final = (*"aeiouäöü", "au", "ei")
_CODAS: Final = (
    *"bdglmnrt",
    *("ch", "cht", "ck", "ft", "ll", "mm", "nd", "ng", "nk", "rk", "rm", "ss", "st", "tz"),
)
_ENDS: Final = ("", "", "", "e", "el", "er", "ung", "heit", "keit", "schaft", "ion", "ität")
_TEXTS: Final = (
    "{said}",
    "{common} von {said}",
    "{common} und {other} von {said} an einem {common2}",
    "{said} im {common2} mit {other}",
    "die {said} sowie die {other} und ihre {common}",
)
PROPOSALS_A_DOCUMENT: Final = 500
# What the link stage asks for: an object or a title, and a content statement as a whole, of so many words
KINDS: Final = {"short": 0, "30": 30, "100": 100}


@dataclass(frozen=True)
class Label:
    """A label, or a text, and the words it is made of, by their places in ``Words.words``."""

    text: str
    words: tuple[int, ...]


@dataclass(frozen=True)
class Asked:
    """A text to search for, and the concept - its place in ``Words.concepts`` - whose label the text says as
    the end of a compound, in its first words."""

    text: Label
    concept: int


@dataclass(frozen=True)
class Words:
    words: Sequence[str]
    concepts: Sequence[Label]  # no two of one label
    others: Sequence[Label | None]  # another name of each concept; every second has one
    # what other documents propose, by document, no two of one label there; every second has another name
    proposals: Sequence[Sequence[tuple[Label, Label | None]]]
    asked: Mapping[str, Sequence[Asked]]  # by KINDS


def invented(concepts: int, proposals: int, texts: int, seed: int) -> Words:
    """``concepts`` concepts, ``proposals`` of other documents and ``texts`` texts of each kind, of one
    vocabulary that grows with the concepts."""
    chance = random.Random(seed)  # noqa: S311 - to be drawn alike again, not to be secret
    words = vocabulary(chance, max(300, concepts // 5))
    made = _labels(chance, words, concepts)
    bare = [place for place, label in enumerate(made) if len(label.words) == 1]
    return Words(
        words,
        made,
        _other_names(chance, words, concepts),
        [
            list(zip(_labels(chance, words, count), _other_names(chance, words, count), strict=True))
            for start in range(0, proposals, PROPOSALS_A_DOCUMENT)
            for count in [min(PROPOSALS_A_DOCUMENT, proposals - start)]
        ],
        {
            kind: [_asked(chance, words, made, bare, length) for _ in range(texts)]
            for kind, length in KINDS.items()
        },
    )


def _labels(chance: random.Random, words: Sequence[str], count: int) -> list[Label]:
    labels: dict[str, Label] = {}
    while len(labels) < count:
        label = _label(chance, words)
        labels.setdefault(label_key(label.text), label)
    return list(labels.values())


def _other_names(chance: random.Random, words: Sequence[str], count: int) -> list[Label | None]:
    return [_label(chance, words) if place % 2 else None for place in range(count)]


def vocabulary(chance: random.Random, count: int) -> list[str]:
    """``COMMON``, and behind it words no two of which are one."""
    words = dict.fromkeys(COMMON)
    while len(words) < count:
        syllable = chance.choice(_ONSETS) + chance.choice(_NUCLEI) + chance.choice(_CODAS)
        words[(syllable + chance.choice(_ENDS)).capitalize()] = None
    return list(words)


def _drawn(chance: random.Random, words: Sequence[str]) -> tuple[str, int]:
    """A word and its place, the first ones far more often than the last."""
    place = int(len(words) * chance.random() ** 2)
    return words[place], place


def _label(chance: random.Random, words: Sequence[str]) -> Label:
    (one, first), (two, second) = _drawn(chance, words), _drawn(chance, words)
    kind = chance.random()
    if kind < 0.25:
        return Label(one, (first,))
    if kind < 0.70:
        return Label(_compound(chance, one, two), (first, second))
    if kind < 0.90:
        return Label(f"{one}ische {two}", (first, second))
    return Label(f"{one} der {two}", (first, second))


def _compound(chance: random.Random, one: str, two: str) -> str:
    return one + chance.choice(("", "", "s", "en")) + two.lower()


def _asked(
    chance: random.Random, words: Sequence[str], concepts: Sequence[Label], bare: Sequence[int], length: int
) -> Asked:
    """A phrase of a concept, and others behind it until there are ``length`` words."""
    concept = chance.choice(bare)
    said = _phrase(chance, words, concepts[concept])
    while len(said.text.split()) < length:
        more = _phrase(chance, words, _label(chance, words))
        said = Label(f"{said.text}, {more.text}", said.words + more.words)
    return Asked(said, concept)


def _phrase(chance: random.Random, words: Sequence[str], of: Label) -> Label:
    (before, first), (other, second) = _drawn(chance, words), _drawn(chance, words)
    (common, third), (common2, fourth) = chance.sample(
        [(word, place) for place, word in enumerate(COMMON)], 2
    )
    template = chance.choice(_TEXTS)
    beside = {"{other}": second, "{common}": third, "{common2}": fourth}
    spoken = [first, *of.words, *(place for name, place in beside.items() if name in template)]
    said = _compound(chance, before, of.text)
    return Label(template.format(said=said, other=other, common=common, common2=common2), tuple(spoken))
