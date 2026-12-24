"""An occupation in the words of a document and of the KldB's directory (plan M3c F1): which of its
names a text says (``named_in``), and what the forms of one name have in common (``occupation_key``).

Compared are whole words. Either side writes a name for men and women in many ways - "Kauffrau/Kaufmann",
"Elektroniker/-in", "Elektroniker und Elektronikerin" -: each is read as its two forms (``occupation_keys``),
all of them one's or all the other's. The hyphens of a word do not count, but they make it one word:
"Elektroniker" is not in "Elektroniker-Ausbildung". The words between a name and its field (_BETWEEN) are left
out, as the directory writes "Kaufmann/-frau - Büromanagement".
"""

import re
import unicodedata
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from typing import Final, Literal
from uuid import UUID

from app.domain.concepts import folded_label
from app.domain.iris import checked_base
from app.domain.wording import unbroken

SEARCHED_SIGNS: Final = 4  # of a word at least, to look names up by it: "der" is part of too many

_HYPHENS = "-\N{HYPHEN}\N{NON-BREAKING HYPHEN}"
_WORD = re.compile(rf"[^\W_]+(?:[{_HYPHENS}][^\W_]+)*")
_IN = "(?:in|IN)(?:nen|NEN)?"
_BOTH = re.compile(rf"(?:\s?/\s?[{_HYPHENS}]|/|[*:_])(?:innen(?=[a-zäöüß])|{_IN}\b)|\({_IN}\)")
_REST = re.compile(rf"[a-zäöüß]*(?:[{_HYPHENS}][^\W_]+)*")  # what makes both forms part of a longer word
_INNER = re.compile(r"(?<=[a-zäöüß])In(?:nen)?\Z")  # "ElektronikerIn"
_ADJECTIVE = re.compile(rf"\s?/\s?[{_HYPHENS}]?r\b|\(r\)")  # "Technische/r"
_SPOUSE = re.compile(rf"\s?/\s?[{_HYPHENS}]?(mann|frau)\b", re.IGNORECASE)
_AND = re.compile(r"\s?/\s?|,? (?:und|oder|bzw\.|beziehungsweise) |, ")
_BETWEEN: Final = frozenset({"für", "im", "fachrichtung", "schwerpunkt"})
# The endings a woman's name adds "in" to and nothing else; others ("Köchin") are told beside the man's alone
_WOMAN = re.compile(r"(?<=er|or|är)in\Z|(?<=ist|eur|ent|ant)in\Z", re.IGNORECASE)
_WIFE = re.compile(r"frau\Z", re.IGNORECASE)
_TRAINING = re.compile(r"\bAusbildungsberuf(?:e?s|e)?\b", re.IGNORECASE)


@dataclass(frozen=True)
class OccupationName:
    """A name the directory has for the code."""

    code: str
    name: str


MOST_MENTIONED: Final = 2_000  # signs of a mention: occupation_link holds no more


@dataclass(frozen=True)
class Named:
    """The name a text says, and the ``mention``, its words for it."""

    name: OccupationName
    mention: str


@dataclass(frozen=True)
class _Word:
    """A word folded, in the man's form and the woman's, and where the text says it."""

    forms: tuple[str, str]
    start: int
    end: int


def occupation_keys(text: str) -> tuple[str, ...]:
    """The text's words as they are compared, in the man's form and, where that is another, the woman's; none
    where it has no word."""
    words = list(_words(_line(text)))
    return tuple(dict.fromkeys(filter(None, (_said(words, form) for form in (0, 1)))))


def occupation_key(name: str) -> str:
    """What the forms of an occupation's name have in common, the man's form; "" for a name without a word."""
    return " ".join(_WIFE.sub("mann", _WOMAN.sub("", word.forms[0])) for word in _words(_line(name)))


def occupation_iri(base: str, occupation_id: UUID) -> str:
    """The occupation's IRI, ``<base>occupation/<uuid>``: of nothing a new release may change."""
    return f"{checked_base(base)}occupation/{occupation_id}"


def named_in(text: str, names: Collection[OccupationName]) -> Named | Literal["open"] | None:
    """The occupation the text names: the longest of ``names`` it says, in what follows the word
    "Ausbildungsberuf", else in the whole. ``open`` where that is two occupations - by two names of one
    length, or a name of two codes -, None where it says none."""
    line = _line(text)
    follows = [line[found.end() :] for found in _TRAINING.finditer(line)][:1]
    forms = [(name, occupation_keys(name.name)) for name in names]
    for passage in (*follows, line):
        words = list(_words(passage))
        said = [f" {_said(words, form)} " for form in (0, 1)]
        hits = [
            (max(map(len, fitting)), name, fitting)
            for name, keys in forms
            if (fitting := [key for key in keys if any(f" {key} " in each for each in said)])
        ]
        if not hits:
            continue
        most = max(length for length, _, _ in hits)
        longest = [(name, fitting) for length, name, fitting in hits if length == most]
        if len({(name.code, occupation_key(name.name)) for name, _ in longest}) > 1:
            return "open"
        name, fitting = longest[0]
        return Named(name, _mention(passage, words, max(fitting, key=len)))
    return None


def search_words(text: str) -> set[str]:
    """Words, as they are written, of which every name the text says has one as a part: a woman's form stands
    for the man's, too, and "Angestellter" for "Angestellte/r"."""
    found = set()
    for word in _WORD.findall(_line(text)):
        for part in re.split(f"[{_HYPHENS}]", word):
            if part.casefold() in _BETWEEN or _TRAINING.fullmatch(part):
                continue
            short = _WIFE.sub("mann", _WOMAN.sub("", _INNER.sub("", part)))
            found |= {part, short[:-1] if short.casefold().endswith("ter") else short}
    return {word for word in found if len(word) >= SEARCHED_SIGNS}


def _line(text: str) -> str:
    return " ".join(unbroken(text).replace("\N{SOFT HYPHEN}", "").split())


def _said(words: list[_Word], form: int) -> str:
    return " ".join(word.forms[form] for word in words)


def _words(line: str) -> Iterator[_Word]:
    """The line's words, a name written in both forms as one."""
    at = 0
    while (found := _WORD.search(line, at)) is not None:
        said, at = found.group(), found.end()
        one = _folded(said)
        if one in _BETWEEN:
            continue
        forms = (one, one)
        if (inner := _INNER.search(said)) is not None:
            forms = _woman_too(_folded(said[: inner.start()]))
        elif (both := _BOTH.match(line, at)) is not None:
            forms, at = _woman_too(one), both.end()
        elif one.endswith("e") and (ending := _ADJECTIVE.match(line, at)) is not None:
            forms, at = (one + "r", one), ending.end()
        elif one.endswith(("mann", "frau")) and (spouse := _SPOUSE.match(line, at)) is not None:
            forms, at = (one[:-4] + "mann", one[:-4] + "frau"), spouse.end()
        elif (
            (joined := _AND.match(line, at)) is not None
            and (other := _WORD.match(line, joined.end())) is not None
            and (pair := _pair(one, _folded(other.group()))) is not None
        ):
            forms, at = pair, other.end()
        if rest := (longer := _REST.match(line, at)) and longer.group():
            forms, at = (forms[0] + _folded(rest), forms[1] + _folded(rest)), at + len(rest)
        yield _Word(forms, found.start(), at)


def _folded(word: str) -> str:
    return folded_label(re.sub(f"[{_HYPHENS}]", "", word))


def _woman_too(man: str) -> tuple[str, str]:
    return man, man + "in"


def _pair(one: str, other: str) -> tuple[str, str] | None:
    """The two words as the man's form and the woman's of one name; None where they are none."""
    for man, woman in ((one, other), (other, one)):
        if man.endswith("mann") and woman == man[:-4] + "frau":
            return man, woman
        if man.endswith("er") and woman == man[:-1]:  # "Technischer", "Technische"
            return man, woman
        stem = _plain(woman.removesuffix("in"))
        if woman.endswith("in") and _plain(man) in (stem, stem + "e", stem + "er"):
            return man, woman
    return None


def _plain(word: str) -> str:
    """The word without the marks of its vowels: "Köchin" is of "Koch"."""
    return "".join(sign for sign in unicodedata.normalize("NFD", word) if not unicodedata.combining(sign))


def _mention(line: str, words: list[_Word], key: str) -> str:
    """The words of the line that say ``key``, the first time."""
    wanted = key.split(" ")
    for form in (0, 1):
        said = [word.forms[form] for word in words]
        for start in range(len(said) - len(wanted) + 1):
            if said[start : start + len(wanted)] == wanted:
                mention = line[words[start].start : words[start + len(wanted) - 1].end]
                return (mention + ")" * (mention.count("(") > mention.count(")")))[:MOST_MENTIONED]
    raise ValueError("the text does not say the name")
