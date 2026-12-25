"""What infoboxes, maps and charts leave at the beginning of an article's text in the search dump, told by its
shape: the codes of a map's signs ("f0 f0 179 BW"), coordinates, the code of a nation, the notice that an
image is wanted; and the rows of names and figures of a navigation or a chart, whose end nobody can tell."""
# ruff: noqa: RUF001 - the quotation marks, the sign of minutes and the dashes the texts have

import re
from typing import Final

ARTICLES: Final = ("Der", "Die", "Das", "Eine", "Ein")
_BRACKET = re.compile(r" \([^()]*\)\Z")
_OPENING: Final = "„“\"«»‚'’(["
_GREEK: Final = "α"
_REGIONS = r"REGION1-BEZ=REGION2-BEZ "
_CODES_SHAPE = r"(?:(?:[a-z]{1,3}[0-9]{1,2}(?:\.[0-9])?)+(?: |(?=BW )))+"
_CODES = re.compile(_CODES_SHAPE)
MAP_SIGNS = re.compile(rf"(?:(?<= )|\A){_CODES_SHAPE}(?:[0-9]{{1,5}} )?(?:BW )?")
_HEIGHT = re.compile(r"[0-9]{1,5} ")
_BW = re.compile(rf"((?:BW )+)(?:{_REGIONS})?|{_REGIONS}")
_ANGLE = r"[0-9]+°(?: [0-9]+′)?(?: [0-9,]+″)? "
_COORDINATES = re.compile(
    r"[A-Z]?[a-z]{0,12}-?[0-9.]{1,40}-?[0-9.]{0,40}"
    rf"Koordinaten: {_ANGLE}[NS], {_ANGLE}[OW](?:; CH1903: [0-9]+ / [0-9]+)? ?"
    r"|-?[0-9]{1,3}\.[0-9]+-?[0-9]{0,3}\.[0-9]+ "
)
_NUMBER = re.compile(r"[0-9]{1,3}\.[0-9]+ ")  # of the numbers of a crater the first alone
_NATION = re.compile(r"(?!NOK |IOC )[A-Z]{3} (?=[A-ZÄÖÜ][a-zäöü])")
_NATION_AND_ARTICLE = re.compile(rf"[A-Z]{{3}} (?=(?:{'|'.join(ARTICLES)}) )")
_LINKS = re.compile(r"Wikipedia:WikiProjekt [^ /]+/\S+ |Karte mit allen Koordinaten: OSM \| WikiMap ")
_LETTERS = re.compile(r"(?:l[a-z]){3,} |[a-z] ")  # the languages of a place in Belgium; one of a map's
_WANTED = r"Bild gesucht (?:Die Wikipedia|Der Benutzer .{1,80}?) wünscht sich an dieser Stelle ein Bild"
_NOTICE = re.compile(rf"{_WANTED}.{{0,400}}?erklärt die Anleitung, wie das geht\.(?: |\Z)")
_ROWS = re.compile(
    r"←|[^(◄►|]{0,80}(?:[◄►]|\| [^|]{1,60} \|)|[,;.:)\]]|\[\] [a-zäöüß]|(?:ist|sind|war|waren) "
)
_AXIS = re.compile(r".{0,200}% (?:[0-9]{1,3} ){2,}0 ")  # of a chart, also behind the title
_PARTED = re.compile(r" [–·•] ")
_MANY: Final = 4
_VERB = re.compile(r"\b(?:ist|sind|war|waren|wird|werden|wurde|wurden)\b")


def name_of(title: str) -> str:
    """The title without its bracket."""
    return _BRACKET.sub("", title)


def without_remains(text: str, title: str) -> str | None:
    """``text`` from the article's own first words on, or from a template's note on. None where what is left
    there has no certain end."""
    left = text
    while left and not starts_with(left, name_of(title)):
        cut = _remains(left, title)
        if cut == 0:
            break
        left = left[cut:]
    if left == text:
        return None if _is_rows(text, title) else text
    return left if _may_start(left, title) and not _is_rows(left, title) else None


def starts_with(text: str, name: str) -> bool:
    return text[: len(name)].casefold() == name.casefold() and not text[len(name) : len(name) + 1].isalnum()


def _remains(text: str, title: str) -> int:
    """How many signs at the beginning are no words of the article; 0 where none are."""
    name = name_of(title)
    if codes := _CODES.match(text):
        end = codes.end()
        if not _starts_with_title(text[end:], name) and (height := _HEIGHT.match(text, end)):
            end = height.end()
        return end
    if (found := _COORDINATES.match(text) or _NOTICE.match(text)) is not None:
        return found.end()
    if (found := _BW.match(text)) is not None:
        # "BW" may be a name's beginning, and the last of several the title's own
        if found[0] == found[1] != "BW " and _starts_with_title(text, name):
            return found.end() - len("BW ")
        behind = text[found.end() :]
        certain = found[0] != found[1] or _starts_with_title(behind, name) or _with_article(behind)
        return found.end() if certain or _remains(behind, title) else 0
    found = (
        _NUMBER.match(text) or (_HEIGHT.match(text) if "krater)" in title else None) or _LETTERS.match(text)
    )
    if found is not None:
        behind = text[found.end() :]
        by_article = found[0][0].isalpha()  # a number may count what follows
        return found.end() if starts_with(behind, name) or (by_article and _with_article(behind)) else 0
    if (found := _LINKS.match(text) or _NATION_AND_ARTICLE.match(text)) is not None:
        return found.end()
    if text.startswith(f"Datenbanklinks zu {name} "):
        return len(f"Datenbanklinks zu {name} ")
    if ("/Teilnehmer (" in title or "lympisch" in title) and (found := _NATION.match(text)) is not None:
        return found.end()
    return 0


def _may_start(text: str, title: str) -> bool:
    first = text.lstrip(_OPENING)[:1]
    return _starts_with_title(text, name_of(title)) or (
        first.isalpha() and (not first.islower() or first >= _GREEK)
    )


def _starts_with_title(text: str, name: str) -> bool:
    return starts_with(text, name.split()[0])


def _with_article(text: str) -> bool:
    return text.split(" ", 1)[0] in ARTICLES


def _is_rows(text: str, title: str) -> bool:
    if _AXIS.match(text) is not None:
        return True
    if starts_with(text, name_of(title)):
        return False
    if re.match(_WANTED, text) is not None or _ROWS.match(text) is not None:
        return True
    if _with_article(text):
        return False
    verb = _VERB.search(text)
    return len(_PARTED.findall(text, 0, len(text) if verb is None else verb.start())) >= _MANY
