"""What the title of a curriculum says beside its subject (plan M4 A1), as closed lists: the kind of plan, the
school, the stage, the grades, the course, the Land, the edition. ``parts_of`` takes them off a text; what is
left of each of its parts is a subject's whole name, or a word no list knows, and then the text names none
(app/domain/subjects.py). A word is listed here only if a plan for the same subject may bear it or not: "als
Zweitsprache", "Schwerpunkt", "Handreichung", "in der Schule" are left standing.

A new word: raise ``MAP_RULES`` (app/domain/map_rules.py).
"""

import re
from typing import Final

from app.domain.school_forms import FORM_NAMES

_KINDS: Final = (
    r"(?:gemeinsame[rn]? |schulinterne[rs]? )?(?:lehrplan plus|lehrplanplus"
    r"|(?:kern|fach|rahmen|teilrahmen|kernrahmen)?(?:lehr)?pl(?:an|ans|anes|aene|aenen)"
    r"|bildungspl(?:an|ans|anes|aene|aenen)|(?:kern|fach)?curricul(?:um|ums|a)|rahmenrichtlinien?|richtlinien?"
    r"|fachanforderungen|curriculare vorgaben|kerninhalte|arbeitspl(?:an|aene)"
    r"|bildungsstandards und inhaltsfelder)",
    r"unterricht und erziehung|kultusministeriums?",
    r"teil [a-d]",
    r"(?:teil|band|heft)(?: nr\.?)? [0-9]+",
)
_CUT_FORM: Final = (
    r"(?:(?:haupt|real|grund|gesamt|foerder|berufs|mittel|ober|werkreal|gemeinschafts)-"
    r"\s*(?:,|/|und|u\.)\s*)*"
)
_SCHOOLS: Final = (
    r"(?:schulen? mit (?:dem )?)?foerderschwerpunkte? (?:lernen"
    r"|sprache|sehen|hoeren|geistige entwicklung|emotionale und soziale entwicklung"
    r"|koerperliche und motorische entwicklung)",
    rf"{_CUT_FORM}(?:integrierten? |kooperativen? )?"
    rf"(?:{'|'.join(FORM_NAMES)}|mittelschulen?|oberschulen?|werkrealschulen?|abendgymnasi(?:um|ums|en))",
    r"(?:allgemein ?bildende|weiterfuehrende)[nr]? schulen?|(?:alle[nr]? )?schulformen",
    r"kolleg|(?:mit dem )?bildungsgang|gymnasialer bildungsgang",
    r"(?:zum|fuer den) erwerb de[rs] (?:allgemeinen hochschulreife|fachhochschulreife|hauptschulabschlusses"
    r"|realschulabschlusses|haupt(?:schul)?- und (?:des )?realschulabschlusses)",
    r"g ?[89]|(?:acht|neun)jaehrige[ns]?|ntg",  # NTG: a branch of the Gymnasium in Bavaria
)
_STAGES: Final = (
    r"primar(?:stufe|bereichs?)|grundstufe|schuleingangsphase",
    r"(?:sekundar(?:stufen?|bereichs?)|sek\.?)(?: (?:ii?|[12])(?:\s*(?:/|\+|und|u\.)\s*(?:ii|2))?)?",
    r"orientierungsstufe|foerderstufe|erprobungsstufe|unterstufe|mittelstufe|(?:gymnasiale[nr]? )?oberstufe",
    r"einfuehrungsphase|qualifikationsphase|hauptphase|kursstufe|eingangsklasse|(?:mainzer )?studienstufe",
)
_GRADES: Final = (
    r"(?:klassen(?:stufen?)?|klasse|(?:doppel|schul)?jahrg(?:a|ae)ng(?:e|en|s|sstufen?)?|schuljahre?|kl\.?|jgst\.?"
    r"|jg\.?)",
    r"(?:[1-9]|1[0-3])\.?(?:\s*(?:-|/|,|und|bis)\s*(?:[1-9]|1[0-3])\.?)*",
    r"[mr] ?(?:[5-9]|10)|[5-9]g(?:(?: bis |\s*-\s*)(?:[5-9]|10)g)?",  # Bavaria's M8; 5G to 9G
)
_COURSES: Final = (
    r"(?:grund|leistungs)kurse?s?|grund- (?:und|/) ?leistungs(?:kurse?|fach)"
    r"|gk|lk|(?:grund|leistungs|basis|kern|pflicht"
    r"|wahl|wahlpflicht|profil|neigungs)f(?:ach|achs|aches|aecher)|wahlpflichtbereich",
    r"(?:auf )?(?:grundlegende[ms]?|erhoehte[ms]?)(?: und (?:grundlegende[ms]?|erhoehte[ms]?))?"
    r" (?:anforderungs)?niveau",
    r"bilingual(?:er|e|es)?(?: unterricht)?(?: (?:deutsch-)?(?:englisch|franzoesisch|spanisch|italienisch))?",
)
_LANGUAGE: Final = (
    r"(?:als )?(?:(?:[1-4]\.|erste|zweite|dritte|vierte|neu einsetzende|neu beginnende|spaet beginnende"
    r"|fortgefuehrte|weitergefuehrte|(?<=als)))\s?"
    r"(?:(?:und|oder|/) ?(?:[1-4]\.|zweite|dritte|vierte) )?fremdsprache"
)
_FOREIGN: Final = (  # a heading over the one language it is for, or an account of what it stands for
    r"(?:neuere|moderne) fremdsprachen(?=[ :,-]+(?:chinesisch|englisch|franzoesisch|italienisch|polnisch"
    r"|portugiesisch|russisch|spanisch|tuerkisch)\b)",
    r"als ersatzfach fuer (?:die )?religion(?:slehre|sunterricht)?",
)
# "Geschichte des Landes Hessen" is a topic, "Mathematik des Landes Hessen" a plan
_TOPIC: Final = (
    "".join(
        rf"(?<!\b{subject} des )"
        for subject in ("geschichte", "geographie", "erdkunde", "politik", "wirtschaft")
    )
    + r"(?<!\bgeschichte in )(?<!\bgeschichte im )"
)
_LAENDER: Final = (
    rf"{_TOPIC}(?:land |landes |freistaat |freistaats |freistaates |freie hansestadt |freie und hansestadt )?"
    r"(?:baden-wuerttemberg|bayern|berlin(?:[/-]brandenburg)?|berlin und brandenburg|brandenburg|bremen"
    r"|hamburg|hessen|mecklenburg-vorpommern|niedersachsen|nordrhein-westfalen|nrw|rheinland-pfalz|saarland|saarlandes"
    r"|sachsen-anhalt|sachsen|schleswig-holstein|thueringen)",
    r"(?:bayerisch|hessisch|niedersaechsisch|saechsisch|saarlaendisch)e[nrs]?"
    r"|thueringer|berliner|hamburger|bremer",
)
_EDITIONS: Final = (
    r"[0-9]{1,2}\. ?[0-9]{1,2}\. ?(?:19|20)[0-9]{2}",
    r"(?:19|20)[0-9]{2}(?:/(?:[0-9]{4}|[0-9]{2}))?",
    r"(?:(?:[1-9][0-9]?\.|erste|zweite|dritte) )?(?:ueberarbeitete |aktualisierte )?auflage|ausgabe",
    r"januar|februar|maerz|april|mai|juni|juli|august|september|oktober|november|dezember",
    r"(?:(?:ueberarbeitete|gueltige|geaenderte|aktuelle|aktualisierte)[nr]? )?fassung|neufassung"
    r"|vorlaeufige[rn]?|in kraft(?: seit)?"
    r"|(?:entwurfs|erprobungs|anhoerungs)fassung|entwurf|stand|gueltig|aufwachsend|auslaufend",
)
# a space of a pattern is any space of the text: folded makes them one
_NOISE = re.compile(
    r"(?<![\w-])(?:"
    + "|".join(
        (*_EDITIONS, _LANGUAGE, *_FOREIGN, *_KINDS, *_SCHOOLS, *_STAGES, *_COURSES, *_LAENDER, *_GRADES)
    )
    + r")(?![\w-])"
)
FOREIGN_LANGUAGE = re.compile(r"\bfremdsprache\b")
_BREAKS = re.compile(r"[()\[\]|,:;]|\.(?=\s|$)|(?:^|\s)-(?=\s|$)")
_FILLER = (
    r"(?:fuer|das|die|neue|der|des|dem|den|in|im|an|am"
    r"|fach|fachs|faches|unterrichtsfach|und|sowie|ab|bis|von|vom|bzw)"
)
_ENDS = re.compile(rf"^(?:{_FILLER}(?![\w-])|[\s/.+-])+|(?:(?<![\w-]){_FILLER}|[\s/.+-])+$")


def parts_of(plain: str) -> list[str]:
    """What is left of each part of the folded text once the words of the lists are off, and the small words
    at its ends; a word taken from the middle parts it too."""
    left = (_ENDS.sub("", part) for part in _BREAKS.split(_NOISE.sub("|", plain)))
    return [part for part in left if part]
