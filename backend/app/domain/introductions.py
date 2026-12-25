"""What Wikipedia says of an entry (plan M3d B1): the introduction of the article about it, shortened to
an excerpt, and the article's address. It explains an entry beside a link; it is no definition, and no export
has it."""

import re
from typing import Final
from urllib.parse import quote

import regex

INTRODUCTION_SIGNS: Final = 600  # of an introduction at most, the sign for what is left out among them

_ARTICLES: Final = "https://de.wikipedia.org/wiki/"
_LEFT_OUT: Final = " …"
# Signs nobody sees: control signs, those that turn the direction of a text, and others of format; and lone
# surrogates, which no store takes. Not spaces, which part words, nor the two joiners, which are spelling
_UNSEEN = regex.compile(r"(?![\s\x1c-\x1f\u200c\u200d])[\p{Cc}\p{Cf}\p{Cs}]")
_END = re.compile(r"[.!?][\"“”»«’')\]]*(?= )")  # noqa: RUF001 - the quotation marks texts have
_BEFORE = re.compile(r"\w+\Z")
# A dot after one of these, a single letter ("z. B.") or a number of a day or a century ends no sentence.
# Those an encyclopaedia's first lines have; one that is missing makes an excerpt end early, no more
_SHORTENED: Final = frozenset(
    "abk altgr altgriech amtl bzw ca chem chr dr dt ehem eigtl einschl engl etc evtl fa franz frz geb gegr"  # noqa: SIM905
    " gest ggf griech hl inkl insb insbes ital jh jhd kath lat lt max min mind mio mrd nr österr poln prof"
    " russ schweiz sog span st std str tschech türk ugs usw vgl zz zzt".split()
)


def introduction(text: str) -> str | None:
    """``text`` on one line, without signs nobody sees: whole, or up to the last sentence that ends within
    INTRODUCTION_SIGNS; where none does up to a word, and " …" says so. None where it says nothing. What
    came out of it goes in and comes out as it is."""
    text = " ".join(_UNSEEN.sub("", text).split())
    if len(text) <= INTRODUCTION_SIGNS:
        return text or None
    for end in reversed([*_END.finditer(text, 0, INTRODUCTION_SIGNS + 1)]):
        if _is_end(text, end):
            return text[: end.end()]
    most = INTRODUCTION_SIGNS - len(_LEFT_OUT)
    head, _, _ = text[: most + 1].rpartition(" ")
    return (head.rstrip(" ,;:–-(") or text[:most]) + _LEFT_OUT  # noqa: RUF001 - a dash


def article_address(title: str) -> str:
    """Where the German Wikipedia has its article ``title``."""
    return _ARTICLES + quote(title.replace(" ", "_"), safe="")


def _is_end(text: str, end: re.Match[str]) -> bool:
    """Whether a sentence ends there: not in an open parenthesis, nor before a small letter, nor with a dot
    that shortens a word or makes a number an ordinal."""
    if text[end.end() + 1].islower() or text.count("(", 0, end.end()) > text.count(")", 0, end.end()):
        return False
    if text[end.start()] != ".":
        return True
    # the last signs alone: from the text's start each of its words would be tried, for each dot
    if (found := _BEFORE.search(text, max(0, end.start() - 20), end.start())) is None:
        return True
    word = found[0]
    return not (len(word) == 1 or (word.isdigit() and len(word) == 2) or word.casefold() in _SHORTENED)
