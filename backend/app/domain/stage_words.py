"""Which stages of schooling the words of a curriculum say, for one that names no grades (plan M4 A2): the
stages a school's plan is named for (``STAGE_WORDS`` of app/domain/plan_words.py), and no part of one. A
school's own word for a part ("Mittelstufe", "Einführungsphase") says no stage by itself, but one beside a
stage it is no part of leaves the stage in doubt; so do an open end ("ab der Sekundarstufe I"), a way to a
stage, a Sekundarstufe that says not which, two texts that say two things, and a school that has no such
stage. No grades are guessed from a stage.

A change of these rules: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

import re
from collections.abc import Iterable
from typing import Final

from app.domain.grades import OPEN_BEFORE, STAGES, Stage
from app.domain.plan_words import BOTH_SECONDARY, SECONDARY, STAGE_WORDS, words
from app.domain.school_forms import on_the_way
from app.domain.subjects import plain_of

_LOWER, _UPPER = "lower_secondary", "upper_secondary"
_SAID: Final = tuple(  # the longest first: "Sekundarstufe I und II" is no Sekundarstufe I
    (words([pattern]), stages)
    for pattern, stages in (
        (BOTH_SECONDARY, {_LOWER, _UPPER}),
        *((pattern, {stage}) for stage, pattern in STAGE_WORDS.items()),
    )
)
_PARTS: Final = {  # what schools call a part of a stage, or its end
    "early": words(["elementar(?:stufe|bereichs?)"]),
    "primary": words(["grundstufe|schuleingangsphase|eingangsstufe"]),
    _LOWER: words(["unterstufe|mittelstufe|orientierungsstufe|foerderstufe|erprobungsstufe"
                   "|[a-z]*schulabschluss(?:es)?"]),
    _UPPER: words(["einfuehrungsphase|qualifikationsphase|kursstufe|studienstufe|eingangsklasse"
                   "|berufsbildungsstufe|(?:fach)?hochschulreife|abitur"]),
}  # fmt: skip
_UNNAMED: Final = words([SECONDARY])
# of the forms that have not every stage of a school those they have; the "Oberstufe" of a Förderschule is
# its upper grades
_OF_FORM: Final[dict[str, frozenset[str]]] = {
    "grundschule": frozenset({"primary"}),
    "hauptschule": frozenset({_LOWER}),
    "realschule": frozenset({_LOWER}),
    "gymnasium": frozenset({_LOWER, _UPPER}),
    "foerderschule": frozenset({"primary", _LOWER}),
}
# "Primar- und Sekundarstufe I": the first is a stage as well
_CUT = re.compile(r"\b([a-z]+)-(?=\s*(?:,|/|und|u\.)\s*[a-z]+(?:stufen?|bereichs?)\b)")


def uncut_stages(plain: str) -> str:
    """The folded text with "Primar- und Sekundarstufe" as the two stages it names."""
    return _CUT.sub(r"\1stufe ", plain)


def stages_said(texts: Iterable[str], forms: tuple[str, ...]) -> tuple[Stage, ...] | None:
    """The stages the texts of a curriculum for ``forms`` say, in the order of ``STAGES``: () for those they
    leave in doubt, None where none names any."""
    each: set[frozenset[str]] = set()
    parts: set[str] = set()
    for text in texts:
        plain = uncut_stages(plain_of(text))
        parts |= {stage for stage, pattern in _PARTS.items() if pattern.search(plain)}
        named = _named(plain)
        if named is None:
            return ()
        if named:
            each.add(named)
    if not each:
        return () if parts else None
    said = each.pop()
    if each or not parts <= said or not all(_has(forms, stage) for stage in said):
        return ()
    return tuple(stage for stage in STAGES if stage in said)


def names_a_part(text: str) -> bool:
    """Whether the text names a part of a stage by a school's own word."""
    plain = uncut_stages(plain_of(text))
    return any(pattern.search(plain) for pattern in _PARTS.values())


def _named(plain: str) -> frozenset[str] | None:
    """The stages named in the folded text, none for none; None where it leaves open which."""
    found: set[str] = set()
    for pattern, stages in _SAID:
        for mention in pattern.finditer(plain):
            if OPEN_BEFORE.search(plain[: mention.start()]):
                return None
            found |= stages
        plain = pattern.sub("|", plain)
    if _UNNAMED.search(plain) or (found and on_the_way(plain)):
        return None
    return frozenset(found)


def _has(forms: tuple[str, ...], stage: str) -> bool:
    """Whether one of the forms may have the stage; of none known any."""
    return not forms or any(stage in _OF_FORM.get(form, STAGES) for form in forms)
