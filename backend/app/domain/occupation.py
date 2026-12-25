"""An occupation in the words of a document and of the KldB's directory (plan M3c F1): which of its
names a text says (``named_in``), and what the forms of one name have in common (``occupation_key``).

Compared are whole words. Either side writes a name for men and women in many ways - "Kauffrau/Kaufmann",
"Elektroniker/-in", "Elektroniker und Elektronikerin" -: each is read as its two forms (``occupation_keys``),
all of them one's or all the other's. The hyphens of a word do not count, but they make it one word:
"Elektroniker" is not in "Elektroniker-Ausbildung". The words between a name and its field (_BETWEEN) are left
out, as the directory writes "Kaufmann/-frau - Büromanagement".

A plural of another stem or ending ("Köche", "Kaufleute") names nothing by itself; beside a name it is the
sign of a second occupation. It is told by its last letters alone, so some are missed.
"""

import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

from app.domain.concepts import folded_label
from app.domain.iris import checked_base
from app.domain.title_words import HYPHENS, WORD, tells_more
from app.domain.wording import unbroken

SEARCHED_SIGNS: Final = 4  # of a word at least, to look names up by it: "der" is part of too many

_IN = "(?:in|IN)(?:nen|NEN)?"
_BOTH = re.compile(rf"(?:\s?/\s?[{HYPHENS}]|/|[*:_])(?:innen(?=[a-zäöüß])|{_IN}\b)|\({_IN}\)")
_REST = re.compile(rf"[a-zäöüß]*(?:[{HYPHENS}][^\W_]+)*")  # what makes both forms part of a longer word
_INNER = re.compile(r"(?<=[a-zäöüß])In(?:nen)?\Z")  # "ElektronikerIn"
_ADJECTIVE = re.compile(rf"\s?/\s?[{HYPHENS}]?r\b|\(r\)")  # "Technische/r"
_SPOUSE = re.compile(rf"\s?/\s?[{HYPHENS}]?(mann|frau)\b", re.IGNORECASE)
_AND = re.compile(r"\s?/\s?|,? (?:und|oder|bzw\.|beziehungsweise) |, ")
_BETWEEN: Final = frozenset({"für", "im", "fachrichtung", "schwerpunkt"})
# The endings a woman's name adds "in" to and nothing else; others ("Köchin") are told beside the man's alone
_WOMAN = re.compile(r"(?<=er|or|är)in\Z|(?<=ist|eur|ent|ant)in\Z", re.IGNORECASE)
_WIFE = re.compile(r"frau\Z", re.IGNORECASE)
_PLURALS: Final = ("nen", "en", "e", "n")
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
class Open:
    """That a text names an occupation, but not which: ``names`` are those in question."""

    names: tuple[OccupationName, ...]


@dataclass(frozen=True)
class NameIndex:
    """Names by each of their forms (``index_of``), with what the forms of one have in common; ``longest`` is
    the most words of any."""

    by_form: Mapping[str, Sequence[tuple[OccupationName, str]]]
    longest: int


@dataclass(frozen=True)
class _Word:
    """A word folded, in the man's form and the woman's, and where the text says it."""

    forms: tuple[str, str]
    start: int
    end: int


@dataclass(frozen=True)
class _Hit:
    """A name the words from ``start`` to before ``end`` say, or, ``plural``, more than one of it."""

    start: int
    end: int
    name: OccupationName
    key: str
    plural: bool


def occupation_keys(text: str) -> tuple[str, ...]:
    """The text's words as they are compared, in the man's form and, where that is another, the woman's; none
    where it has no word."""
    return _forms(list(_words(_line(text))))


def occupation_key(name: str) -> str:
    """What the forms of an occupation's name have in common, the man's form; "" for a name without a word."""
    return _key(_words(_line(name)))


def occupation_iri(base: str, occupation_id: UUID) -> str:
    """The occupation's IRI, ``<base>occupation/<uuid>``: of nothing a new release may change."""
    return f"{checked_base(base)}occupation/{occupation_id}"


def index_of(names: Iterable[OccupationName]) -> NameIndex:
    """The names as ``named_in`` looks them up: to be made once for all texts, as it costs the most."""
    by_form: dict[str, list[tuple[OccupationName, str]]] = {}
    for name in names:
        words = list(_words(_line(name.name)))
        key = _key(words)
        for form in _forms(words):
            by_form.setdefault(form, []).append((name, key))
    return NameIndex(by_form, max((form.count(" ") + 1 for form in by_form), default=0))


def named_in(text: str, names: NameIndex) -> Named | Open | None:
    """The occupation the text names, in what follows the word "Ausbildungsberuf", else in the whole; None
    where it names none. Of names within each other's words the longest counts. ``Open`` where another
    occupation is named beside it or by the same name, and where the text goes on with what the name has not,
    a field or an occupation the directory lacks: "Elektroniker für Geräte", "Tischler und Holzwerker"."""
    for passage in _passages(text):
        words = list(_words(passage))
        hits = _outermost(_hits(words, names))
        said = [hit for hit in hits if not hit.plural]
        if not said:
            continue
        occupations = {(hit.name.code, hit.key): hit.name for hit in reversed(hits)}
        spans = [(word.start, word.end) for word in words]
        places = [(hit.start, hit.end) for hit in hits]
        if len(occupations) > 1 or any(
            tells_more(passage, spans, hit.start, hit.end, places) for hit in said
        ):
            return Open(tuple(sorted(occupations.values(), key=lambda name: (name.code, name.name))))
        return Named(said[0].name, _mention(passage, words[said[0].start : said[0].end]))
    return None


def first_named(texts: Iterable[str], names: NameIndex) -> Named | Open | None:
    """What the first of the texts that names anything names."""
    return next((said for text in texts if (said := named_in(text, names)) is not None), None)


def mention_of(text: str, name: OccupationName) -> str | None:
    """The text's words for the one name, where it first says it as ``named_in`` reads, whatever stands
    beside it; None where it does not, or says a plural alone."""
    names = index_of([name])
    for passage in _passages(text):
        words = list(_words(passage))
        for hit in _outermost(_hits(words, names)):
            if not hit.plural:
                return _mention(passage, words[hit.start : hit.end])
    return None


def still_said(mention: str, texts: Iterable[str]) -> bool:
    """Whether one of the texts has the words of a mention made as above, word for word: an edit may have
    taken them out since."""
    for passage in (passage for text in texts for passage in _passages(text)):
        words = list(_words(passage))
        for start, word in enumerate(words):
            if passage.startswith(mention.rstrip(")"), word.start) and any(
                _mention(passage, words[start:end]) == mention for end in range(start + 1, len(words) + 1)
            ):
                return True
    return False


def said_words(text: str) -> list[str]:
    """The text's words as it writes them, a name written in both forms as one; what stands between a name
    and its field is left out."""
    line = _line(text)
    return [line[word.start : word.end] for word in _words(line)]


def search_words(text: str) -> set[str]:
    """Words, as they are written, of which every name the text says has one as a part: a woman's form stands
    for the man's, too, and "Angestellter" for "Angestellte/r"."""
    found = set()
    for word in WORD.findall(_line(text)):
        for part in re.split(f"[{HYPHENS}]", word):
            if part.casefold() in _BETWEEN or _TRAINING.fullmatch(part):
                continue
            if part[:1].isupper():
                found |= _singulars(part)
            short = _WIFE.sub("mann", _WOMAN.sub("", _INNER.sub("", part)))
            found |= {part, short[:-1] if short.casefold().endswith("ter") else short}
    return {word for word in found if len(word) >= SEARCHED_SIGNS}


def _passages(text: str) -> tuple[str, ...]:
    """Where the text is read for a name: what follows the word "Ausbildungsberuf", then the whole."""
    line = _line(text)
    return (*[line[found.end() :] for found in _TRAINING.finditer(line)][:1], line)


def _mention(passage: str, words: Sequence[_Word]) -> str:
    said = passage[words[0].start : words[-1].end]
    return (said + ")" * (said.count("(") > said.count(")")))[:MOST_MENTIONED]


def _line(text: str) -> str:
    return " ".join(unbroken(text).replace("\N{SOFT HYPHEN}", "").split())


def _said(words: Sequence[_Word], form: int) -> str:
    return " ".join(word.forms[form] for word in words)


def _forms(words: Sequence[_Word]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(filter(None, (_said(words, form) for form in (0, 1)))))


def _key(words: Iterable[_Word]) -> str:
    return " ".join(_WIFE.sub("mann", _WOMAN.sub("", word.forms[0])) for word in words)


def _hits(words: Sequence[_Word], names: NameIndex) -> Iterator[_Hit]:
    """Every name the words say, wherever it stands."""
    for start, first in enumerate(words):
        some = words[start : start + names.longest]
        for form in (0, 1):
            begun = {first.forms[form]: False} | dict.fromkeys(_singulars(first.forms[form]), True)
            for end in range(1, len(some) + 1):
                rest = "".join(f" {word.forms[form]}" for word in some[1:end])
                for begin, plural in begun.items():
                    for name, key in names.by_form.get(begin + rest, ()):
                        yield _Hit(start, start + end, name, key, plural)


def _outermost(hits: Iterable[_Hit]) -> list[_Hit]:
    """The hits that lie within the words of no longer one, in their order; those of the same words all."""
    kept: list[_Hit] = []
    for hit in sorted(hits, key=lambda hit: (hit.start, -hit.end, hit.plural)):
        # what was kept begins no later than this one, and the last of it ends the latest
        if not kept or hit.end > kept[-1].end or (hit.start, hit.end) == (kept[-1].start, kept[-1].end):
            kept.append(hit)
    return kept


def _singulars(word: str) -> set[str]:
    """What the word may be the plural of."""
    if word.endswith("leute"):
        return {word.removesuffix("leute") + "mann"}
    if word.endswith("in"):
        return set()
    ones = {word.removesuffix(ending) for ending in _PLURALS} - {word}
    return ones | {_plain(one) for one in ones}


def _words(line: str) -> Iterator[_Word]:
    """The line's words, a name written in both forms as one."""
    at = 0
    while (found := WORD.search(line, at)) is not None:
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
            and (other := WORD.match(line, joined.end())) is not None
            and (pair := _pair(one, _folded(other.group()))) is not None
        ):
            forms, at = pair, other.end()
        if rest := (longer := _REST.match(line, at)) and longer.group():
            forms, at = (forms[0] + _folded(rest), forms[1] + _folded(rest)), at + len(rest)
        yield _Word(forms, found.start(), at)


def _folded(word: str) -> str:
    return folded_label(re.sub(f"[{HYPHENS}]", "", word))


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
