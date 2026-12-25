"""Which grades a text names, and which stages of schooling they are (plan M4 A1).

A number is a grade beside a word for one alone ("Klassen 5-10", "5. Jahrgangsstufe"): no hours, no section,
no year. Said twice alike it is said once; whatever leaves the span in doubt - an open end ("ab Klasse 7"), a
gap, two spans, a number that goes on - makes the whole text say nothing.

A change of these rules: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

import re
from collections.abc import Iterable
from typing import Final, Literal, get_args

from app.domain.text import folded

Stage = Literal[
    "early", "primary", "lower_secondary", "upper_secondary", "vocational", "higher", "continuing"
]  # as the check of specification_facet.stages, in the order they are told in
Grades = tuple[int, int]
STAGES: Final[tuple[Stage, ...]] = get_args(Stage)
FIRST, LAST = 0, 13  # the grades there are: 0 before the first
_CV: Final = "https://w3id.org/wlo/curriculum/vocab#"
SCHOOL_SECTOR: Final = _CV + "sec_school"
_OF_SECTOR: Final[dict[str, Stage]] = {
    _CV + "sec_elementary": "early",
    _CV + "sec_vocational": "vocational",
    _CV + "sec_higher": "higher",
    _CV + "sec_adult": "continuing",
}
_LONG_PRIMARY: Final = frozenset({"DE-BE", "DE-BB"})  # where primary school has six grades

_NOUN = (
    r"\b(?:klassen(?:stufen?)?|klasse|(?:schul)?jahrg(?:a|ae)ng(?:e|en|s|sstufen?)?|kl\.|jgst\.|jg\.)"
    r"(?![a-z])"
)
_NUMBER = r"(?<![0-9])[1-9][0-9]?(?![0-9])\.?"
_SPAN = r"\s*(?:-|\bbis\b)\s*"
_LIST = r"\s*(?:,\s*und\b|,|/|\+|&|\bund\b|\bu\.)\s*"
_NEXT = rf"(?:{_SPAN}|{_LIST})(?:{_NOUN}\s*)?{_NUMBER}"
_MENTION = re.compile(
    rf"{_NOUN}\s*(?P<after>{_NUMBER}(?:{_NEXT})*)"
    rf"|(?<![0-9.,§/-])(?P<before>{_NUMBER}(?:{_NEXT})*)(?<=\.)\s*(?:{_NOUN}|\bschuljahre?s?\b)"
)
_PART = re.compile(rf"(?P<span>{_SPAN})|(?P<list>{_LIST})|(?P<number>[0-9]+)")
_DASHES = re.compile("\\s*[\u2010-\u2015\u2212]\\s*")
# before a grade: it is an end or an exception, not the grades taught
_OPEN_BEFORE = re.compile(
    r"(?:§|\b(?:ab|bis|nach|vor|seit|ende|abschluss|ohne|ausser|nicht|ueber|unter|mindestens|hoechstens)\b"
    r"(?:\s+(?:de[rnms]|die|zu[rm]|einschliesslich))*)\s*$"
)
# after it: the number counts something else, goes on, or is left open
_OPEN_AFTER = re.compile(
    r"\s*(?:-\s*[0-9]|bis\b|oder\b|und\s+(?:hoeher|aelter|darueber)|aufwaerts|ff?\b|\+|%"
    r"|(?:u?std|stunden|wochenstunden|unterrichtsstunden|minuten|min|punkte|seiten|wochen|halbjahr)\b)"
    r"|\w|\.?[0-9]"
)


def grades_of(text: str) -> Grades | None:
    """The span of grades the text names, None for none and for one in doubt."""
    plain = _DASHES.sub("-", folded(text))
    found: set[Grades | None] = set()
    for mention in _MENTION.finditer(plain):
        open_end = _OPEN_BEFORE.search(plain[: mention.start()]) or (
            mention["after"] and _OPEN_AFTER.match(plain, mention.end())
        )
        found.add(None if open_end else _span(mention["after"] or mention["before"]))
    return found.pop() if len(found) == 1 else None


def _span(said: str) -> Grades | None:
    """The span "5-10", "7/8" or "5, 6 und 7" says; None where it says no one span."""
    numbers: list[int] = []
    links: set[str] = set()
    for part in _PART.finditer(said):
        if part["number"]:
            numbers.append(int(part["number"]))
        else:
            links.add(str(part.lastgroup))
    first, last = numbers[0], numbers[-1]
    if last > LAST:
        return None
    if links == {"span"}:
        return (first, last) if len(numbers) == 2 and first < last else None
    return (first, last) if numbers == list(range(first, last + 1)) and len(links) < 2 else None


def joined(spans: Iterable[Grades]) -> Grades | None:
    """The one span the spans make together; None for none, and where a gap stays between them."""
    whole: Grades | None = None
    for first, last in sorted(spans):
        if whole is None:
            whole = (first, last)
        elif first > whole[1] + 1:
            return None
        else:
            whole = (whole[0], max(whole[1], last))
    return whole


def stages_of(sector_iri: str, region: str | None, grades: Grades | None) -> tuple[Stage, ...]:
    """The stages a curriculum stands in, in the order of ``STAGES``: a school's by its grades, those of
    Germany alone - in ``region``, an ISO 3166 code, or in none known -; of another sector the one it is.

    Lower secondary ends with grade 10. A span that begins with 10 and goes on is an upper level that begins a
    year early (the seed's own word for 61 of its 63 such entries)."""
    if sector_iri != SCHOOL_SECTOR:
        stage = _OF_SECTOR.get(sector_iri)
        return () if stage is None else (stage,)
    if grades is None or (region is not None and region != "DE" and not region.startswith("DE-")):
        return ()
    first, last = grades
    primary_ends = 6 if region in _LONG_PRIMARY else 4
    stages: list[Stage] = []
    if first <= primary_ends:
        stages.append("primary")
    if first <= 10 and last > primary_ends and not (first == 10 and last > 10):
        stages.append("lower_secondary")
    if last > 10:
        stages.append("upper_secondary")
    return tuple(stages)
