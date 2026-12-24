"""What stands beside an occupation's name in a curriculum's title (app/domain/occupation.py; plan M3c F1):
whether it tells of more than the name does (``tells_more``), or nothing of the occupation."""

import re
from collections.abc import Collection, Sequence
from typing import Final

HYPHENS: Final = "-\N{HYPHEN}\N{NON-BREAKING HYPHEN}"
WORD: Final = re.compile(rf"[^\W_]+(?:[{HYPHENS}][^\W_]+)*")
_NUMBER = re.compile(r"[0-9]+[a-z]?|[IVX]+")
_BESIDE = re.compile(r"[^\w.!?]*(?:(?:und|oder|bzw\.|beziehungsweise|sowie)(?=\W)[^\w.!?]*)?", re.IGNORECASE)
_JOINT = re.compile(r"[/+&,]|\b(?:und|oder|bzw|beziehungsweise|sowie)\b", re.IGNORECASE)
_SENTENCE_ENDS = re.compile(r"(?<!bzw)\.|[!?]", re.IGNORECASE)
_WHERE = re.compile(r"(?:für|im|in) (?:(?:der|die|das|den|dem) )?", re.IGNORECASE)
# Behind a name: a field it has not
_FIELD = re.compile(
    r"(?:mit |in )?(?:der |dem |den )?(?:für|im|in|Fachrichtung(?:en)?|Schwerpunkt(?:en?)?)\b\W*\w",
    re.IGNORECASE,
)

# A kind of document, a kind of school or class, and what tells place in time or version, in small letters and
# in each form a title has. Nothing belongs here that may be a field, a part of an occupation's name or an
# occupation: where in doubt leave a word out, as a text left open costs less than a wrong link
_OF_TITLES: Final = frozenset({
    "rahmenlehrplan", "rahmenlehrpläne", "rahmenlehrplans", "lehrplan", "lehrpläne", "lehrplans",
    "bildungsplan", "bildungspläne", "rahmenplan", "kernlehrplan", "ausbildungsrahmenplan",
    "ausbildungsordnung", "handreichung", "handreichungen", "kmk", "ausbildung", "berufsausbildung",
    "ausbildungsberuf", "berufsschule", "berufsschulen", "berufskolleg", "berufsfachschule", "fachschule",
    "fachklasse", "fachklassen", "klasse", "klassen", "klassenstufe", "jahrgangsstufe", "grundstufe",
    "fachstufe", "lernfeld", "lernfelder", "ausbildungsjahr", "ausbildungsjahre", "lehrjahr", "schuljahr",
    "halbjahr", "erste", "ersten", "zweite", "zweiten", "dritte", "dritten", "beschluss", "fassung",
    "stand", "version", "entwurf", "ausgabe", "auflage", "januar", "februar", "märz", "april", "mai",
    "juni", "juli", "august", "september", "oktober", "november", "dezember",
})  # fmt: skip
# The Länder, a closed set, and what is said to be theirs
_PLACES: Final = frozenset({
    "deutschland", "baden-württemberg", "bayern", "berlin", "brandenburg", "bremen", "hamburg", "hessen",
    "mecklenburg-vorpommern", "niedersachsen", "nordrhein-westfalen", "rheinland-pfalz", "saarland",
    "sachsen", "sachsen-anhalt", "schleswig-holstein", "thüringen",
    "berliner", "bremer", "hamburger", "thüringer",
})  # fmt: skip
_OF_PLACES: Final = (
    "baden-württembergisch", "bayerisch", "brandenburgisch", "hessisch", "niedersächsisch",
    "nordrhein-westfälisch", "saarländisch", "sächsisch",
)  # fmt: skip
SAYS_NOTHING: Final = (
    _OF_TITLES | _PLACES | {stem + ending for stem in _OF_PLACES for ending in ("e", "em", "en", "er", "es")}
)


def tells_more(
    line: str, words: Sequence[tuple[int, int]], start: int, end: int, names: Collection[tuple[int, int]]
) -> bool:
    """Whether the name that is the words from ``start`` to before ``end`` has beside it what it does not say
    itself: a word joined to its front, a field behind it, or any other word that tells something there.
    ``words`` are places in the line, ``names`` those of all names among the words."""
    return _joined_before(line, words, start, names) or _goes_on(
        line, words[end - 1][1], {words[first][0] for first, _ in names}
    )


def _joined_before(
    line: str, words: Sequence[tuple[int, int]], start: int, names: Collection[tuple[int, int]]
) -> bool:
    before = start - 1
    if before > 0 and _JOINT.fullmatch(line, *words[before]):  # "und" is a word as others are
        before -= 1
    if before < 0 or any(first <= before < end for first, end in names):
        return False
    joint = line[words[before][1] : words[start][0]]
    return (
        _JOINT.search(joint) is not None
        and _SENTENCE_ENDS.search(joint) is None
        and _tells(line[slice(*words[before])])
    )


def _goes_on(line: str, at: int, names: Collection[int]) -> bool:
    """Whether from ``at`` on a field follows, or a word that tells something, where none of the ``names``
    begins; what says nothing of the occupation is passed over."""
    while (beside := _BESIDE.match(line, at)) is not None:
        at = beside.end()
        if field := _FIELD.match(line, at):
            where = _WHERE.match(line, at)
            at = at if where is None else where.end()
        if (word := WORD.match(line, at)) is None or at in names:
            return field is not None
        if _counts(word.group()):
            return field is not None or _tells(word.group())
        at = word.end() + line.startswith(".", word.end())  # "1. Ausbildungsjahr"
    return False


def _counts(said: str) -> bool:
    """Whether the word is none that says nothing of an occupation."""
    return said.casefold() not in SAYS_NOTHING and _NUMBER.fullmatch(said) is None


def _tells(said: str) -> bool:
    """Whether the word may be of an occupation: it has a capital letter, and is none that says nothing."""
    return _counts(said) and any(sign.isupper() for sign in said)
