"""The words a curriculum's title goes on with that say nothing of the occupation it names
(app/domain/occupation.py; plan M3c F1)."""

from typing import Final

# A kind of document, a kind of school or class, and what tells place in time or version, in small letters and
# in each form a title has. Nothing belongs here that may be a field, a part of an occupation's name or an
# occupation: where in doubt leave a word out, as a text left open costs less than a wrong link
SAYS_NOTHING: Final = frozenset({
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
