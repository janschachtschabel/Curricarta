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
_JOINERS: Final = "\u200c\u200d "
# Brackets that hold nothing any more, as where the dump took a pronunciation out of them: with the blank
# before them, or behind another's opening with what parted them from its content. "main()" keeps its own
_EMPTY = r"(?:\([\s,;:]*\)|\[[\s,;:]*\])"
_LEFT_EMPTY = re.compile(rf"(?: |\A){_EMPTY}|(?<=[(\[]){_EMPTY}[\s,;:]*")
_WITHIN_ONE_ANOTHER: Final = 10  # brackets that held nothing but others: each takes a pass over the text
_END = re.compile(r"\.[\"“”»«’')\]]*(?= )")  # noqa: RUF001 - the quotation marks texts have
_WORD = re.compile(r"\w+\Z")
_NUMERAL = re.compile(r"[IVXLC]+|[0-9]{1,3}")  # "Friedrich III.", "zum 100. Geburtstag"
_VOWEL = re.compile(r"[aeiouyäöü0-9]", re.IGNORECASE)
# A dot after one of these ends no sentence. One without a vowel ("Hrsg.") is told by that
_SHORTENED: Final = frozenset(
    "abb abk abs abt afrik ahd akad al alb allg altgr altgriech amer amtl anm apr arab"  # noqa: SIM905
    " arch art aufl aug ausg bes bez biol bot bros bulg ca calif chem chin cie co col corp"
    " dän dez dipl ehem eigtl einschl eng engl etc etw ev evang evtl exkl fa fam feb finn"
    " franz geb gebr gegr gem gen geogr geol germ ges gesch gest ggü gouv griech habil"
    " hebr hist hon hpts idg inc incl ing inkl insb insbes inv ital jan jap joh jun kap"
    " kath kgl kor kroat lat lit mag mär masch mass math med mex mhd min mind mio nachf"
    " nat niederl no norw nov okt op orig österr pers phil pl plur pol poln port präs prof"
    " red ref rev röm rum rumän russ schwed schweiz sen sept serb sing slaw slow soc sog"
    " sozial span spätlat sta sup tel theol tschech türk übers ugs ukr ungar univ urspr"
    " usf usw ver verh verl vietnam vol vorm wilh wiss wörtl zool zus".split()
)


def cleaned(text: str) -> str:
    """``text`` on one line, without signs nobody sees; "" where it says nothing."""
    text = " ".join(_UNSEEN.sub("", text).split())
    return text if text.strip(_JOINERS) else ""


def last_sentence(text: str, most: int | None = None) -> int:
    """Where the last sentence ends that ends for certain within the first ``most`` signs of ``text``, or at
    its end; 0 where none does."""
    whole = f"{text} X"  # one that ends the text is followed by nothing that could deny it
    for end in reversed([*_END.finditer(whole, 0, (len(text) if most is None else most) + 1)]):
        if _is_end(whole, end):
            return end.end()
    return 0


def introduction(text: str) -> str | None:
    """``text``, ``cleaned`` and without empty brackets: whole, or up to the last sentence that ends within
    INTRODUCTION_SIGNS; where none does up to a word, and " …" says so. None where it says nothing. What came
    out of it goes in and comes out as it is."""
    text = _without_empty_brackets(cleaned(text))
    if len(text) <= INTRODUCTION_SIGNS:
        return text or None
    if end := last_sentence(text, INTRODUCTION_SIGNS):
        return text[:end]
    most = INTRODUCTION_SIGNS - len(_LEFT_OUT)
    head, _, _ = text[: most + 1].rpartition(" ")
    return (head.rstrip(" ,;:–-(") or text[:most]) + _LEFT_OUT  # noqa: RUF001 - a dash


def article_address(title: str) -> str:
    """Where the German Wikipedia has its article ``title``."""
    return _ARTICLES + quote(title.replace(" ", "_"), safe="")


def _without_empty_brackets(text: str) -> str:
    for _ in range(_WITHIN_ONE_ANOTHER):
        text = _LEFT_EMPTY.sub("", text)
    return text.strip()


def _is_end(text: str, end: re.Match[str]) -> bool:
    """Whether a sentence ends with the dot there, for certain. In doubt it does not: that costs a sentence,
    while one broken off would pass for whole. So no end is in an open bracket, before a small letter or a
    digit ("Sept. 1900"), after another dot, or after a word that may be shortened or a number that may be an
    ordinal; nor is "!" or "?" one, which names have ("Wer glimmt?")."""
    after = text[end.end() + 1]
    if after.islower() or after.isdigit():
        return False
    if any(text.count(one, 0, end.end()) > text.count(other, 0, end.end()) for one, other in ("()", "[]")):
        return False
    # the last signs alone: from the text's start each of its words would be tried, for each dot
    if (found := _WORD.search(text, max(0, end.start() - 20), end.start())) is None:
        return text[end.start() - 1] not in " ."
    word = found[0]
    return not (
        len(word) == 1
        or _NUMERAL.fullmatch(word)
        or _VOWEL.search(word) is None
        or word.casefold() in _SHORTENED
    )
