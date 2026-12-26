"""Which school forms a text names (plan M4 A1), by the eight kinds the KMK counts schools in. A certificate -
the register's "MSA" and "ESA" - is no school form. A name that is another form in another country
("Oberschule", "Mittelschule") is left to the editors; beside another it leaves the whole text open, since a
part would be told as all. So does a text that speaks of a way to a form or of all but one.

A new spelling: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

import re
from typing import Final

from app.domain.text import folded

# each form with what it is called, as patterns of a folded text
_NAMES: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("grundschule", ("grundschulen?",)),
    ("hauptschule", ("hauptschulen?",)),
    ("realschule", ("realschulen?",)),
    # schools of several courses of education under one name
    ("mehrere-bildungsgaenge", ("realschulen? plus", "regionale[nr]? schulen?", "regelschulen?",
                                "sekundarschulen?")),
    ("gesamtschule", ("gesamtschulen?", "gemeinschaftsschulen?", "stadtteilschulen?",
                      "integrierte[nr]? sekundarschulen?")),
    ("gymnasium", ("gymnasi(?:um|ums|en)",)),
    ("foerderschule", ("foerderschulen?", "sonderschulen?", "foerderzentr(?:um|en)",
                       "schulen? mit (?:dem )?foerderschwerpunkt")),
    ("berufliche", ("berufs(?:fach|ober)?schulen?", "fachschulen?", "wirtschaftsgymnasi(?:um|ums|en)",
                    "berufskollegs?", "fachoberschulen?",
                    "berufliche[nr]? schulen?", "fachgymnasi(?:um|ums|en)",
                    "(?:berufliche|technische|[a-z]+wissenschaftliche)[nrs]? gymnasi(?:um|ums|en)")),
)  # fmt: skip
SCHOOL_FORMS: Final = tuple(form for form, _ in _NAMES)
# the longest first: "realschule plus" is no "realschule"
_FORM_OF: Final = {
    name: form
    for form, name in sorted(
        ((form, name) for form, names in _NAMES for name in names), key=lambda x: -len(x[1])
    )
}
FORM_NAMES: Final = tuple(_FORM_OF)
# what a form is called where nothing more is said of it: a Fachoberschule is no Berufsfachschule, a
# Gemeinschaftsschule no Gesamtschule of the same Land. Of the schools of several courses each Land has one
# kind
OWN_NAMES: Final = {
    "grundschule": r"grundschulen?", "hauptschule": r"hauptschulen?", "realschule": r"realschulen?",
    "mehrere-bildungsgaenge": "|".join(dict(_NAMES)["mehrere-bildungsgaenge"]),
    "gesamtschule": r"gesamtschulen?", "gymnasium": r"gymnasi(?:um|ums|en)",
    "foerderschule": r"foerderschulen?|sonderschulen?", "berufliche": r"berufliche[nr]? schulen?",
}  # fmt: skip
_NAMED = re.compile(r"\b(?:" + "|".join(FORM_NAMES) + r")\b")
# "Haupt- und Realschule": the first is a school as well
_CUT = re.compile(r"\b([a-z]+)-(?=(?:\s*(?:,|/|und|u\.)\s*[a-z]+-)*\s*(?:,|/|und|u\.)\s*[a-z]*schule)")
_PLUS = re.compile(r"(?<=\brealschule)\+(?!\w)|(?<=\brealschulen)\+(?!\w)")  # the sign alone, between no two
_OTHER = re.compile(r"\b[a-z]+(?:schulen?|gymnasi(?:um|ums|en))\b")  # a school of a name we do not know
_ELSEWHERE = re.compile(
    r"\b(?:ohne|ausser|nicht|uebergang|uebergaenge|uebertritt|wechsel|vorbereitung|kooperation|zusammenarbeit"
    r"|(?:anschluss|anschliessend|anknuepfung|anknuepfend) an|aufbauend auf|(?:rueck|aus)blick auf"
    r"|fortfuehrung de[rs])\b"
)


def school_forms_of(text: str) -> tuple[str, ...]:
    """The forms the text names, in the order of ``SCHOOL_FORMS``; none where it leaves them in doubt."""
    plain = uncut(folded(text))
    if on_the_way(plain) or _OTHER.search(_NAMED.sub(" ", plain)):
        return ()
    found = forms_named(plain)
    return tuple(form for form in SCHOOL_FORMS if form in found)


def on_the_way(plain: str) -> bool:
    """Whether the folded text speaks of a way to a school or a stage, or of all but one."""
    return _ELSEWHERE.search(plain) is not None


def uncut(plain: str) -> str:
    """The folded text with "Haupt- und Realschule" as the two schools it names, and "Realschule+" as the
    Realschule plus it is."""
    return _PLUS.sub(" plus", _CUT.sub(r"\1schule ", plain))


def forms_named(plain: str) -> frozenset[str]:
    """The forms whose names stand in the folded text, whatever stands beside."""
    return frozenset(_form(name) for name in _NAMED.findall(plain))


def names_a_school(plain: str) -> bool:
    """Whether the folded text names a kind of school, one we know or not."""
    return _NAMED.search(plain) is not None or _OTHER.search(plain) is not None


def _form(name: str) -> str:
    return next(form for pattern, form in _FORM_OF.items() if re.fullmatch(pattern, name))
