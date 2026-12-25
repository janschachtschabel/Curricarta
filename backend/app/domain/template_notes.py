"""The notes templates leave for Wikipedia's editors, which its search dump has in the text of an article:
"Vorlage:<name>/<part>/<label>", one directly behind another, and behind the last one a blank and the
article's own words. The label may be of several words, so where it ends the text does not say. What is not
certain is left out: a wrong beginning is worse than none."""

import re
from typing import Final

from app.domain.introductions import INTRODUCTION_SIGNS, last_sentence

_NOTE = re.compile(r"Vorlage:(?=\S)")
_PATH: Final = r"Vorlage:[^/.,:()]{1,60}/(?:[^/.,:\s]+/)*"  # all of a note but its label
_HEAD = re.compile(_PATH)
# Notes whose label is one word, up to the sign that closes what they stand in
_CLOSED = re.compile(rf"(?:{_PATH}[^\s()\[\]/.,;:]+?)+(?=[)\]]|[.,;](?: |\Z))")
_LABEL_SIGNS: Final = 80  # of a label at most
_ARTICLES: Final = ("Der", "Die", "Das", "Eine", "Ein")
_ARTICLE = re.compile(rf"\b(?:{'|'.join(_ARTICLES)})\b")
# A word of a label behind its first: a small one, or one that labels have and no text starts with. Any other
# with a capital may be the text's own first ("Als", a forename), which nothing in the text tells apart
_LABEL_WORD = re.compile(
    r"[a-zäöüß][\w-]*|[A-ZÄÖÜ]+(?:-[A-ZÄÖÜ]+)+"
    r"|(?:[A-ZÄÖÜ]+-)?(?:Angaben?|Bild|Code|Datei|Koordinaten?|Nachweis|Parameter|Wappen|Werte?|Wikidata)"
)
# The small words that a label does not end in, and that a name may start with
_BEFORE_A_NAME: Final = frozenset(
    ("am", "da", "de", "der", "di", "im", "in", "la", "le", "van", "vom", "von", "zu", "zum")
)
_RUN_TOGETHER = re.compile(r"[a-zäöüß][A-ZÄÖÜ]|[A-ZÄÖÜ]{2}[a-zäöüß]")  # "fehltAls", "GLANZAls"
_LOOSE: Final = " ,;:"  # what parts a note from the words beside it
_SAYS = re.compile(r"\(|\b(?:ist|sind|war|waren)\b")
_BRACKET = re.compile(r" \([^()]*\)\Z")


def own_words(text: str, title: str) -> str | None:
    """``text``, on one line, of the article ``title`` without the notes in it. It starts at the title's first
    word, with an article before that, where notes stand before it; one within is cut out where its end is
    certain, else the text ends with the last sentence before it. None where neither can be told for
    certain."""
    start = _beginning(text, title) if _NOTE.match(text) else 0
    return None if start is None else _without_notes(text[start:])


def _beginning(text: str, title: str) -> int | None:
    """Where the article's own words start behind the notes ``text`` starts with; None where that is not
    certain."""
    word = _first_word(title)
    notes = [found.start() for found in _NOTE.finditer(text)]
    for note, following in zip(notes, [*notes[1:], None], strict=True):
        head = _HEAD.match(text, note)
        if head is None:
            return None
        said = text[head.end() : following]
        start = _start(said, word)
        # with a note behind it, it may be a word of the label
        if start is not None and (following is None or _SAYS.search(said, start)):
            return head.end() + start
        if len(said) > _LABEL_SIGNS or ". " in said:  # no label: the article's own words began unseen
            return None
    return None


def _start(said: str, word: str) -> int | None:
    """Where in ``said``, a label and what follows it, the text starts with ``word``."""
    at = said.find(word)
    if at < 0 or said[at + len(word) : at + len(word) + 1].isalnum():
        return None
    article = next((each for each in _ARTICLES if said.endswith(f"{each} ", 0, at)), None)
    start = at if article is None else at - len(article) - 1
    label = said[:start]
    if article is None and not label.endswith(" "):  # its first word hangs at the label
        return None
    again = said.find(word, at + len(word))
    if again >= 0 and not _SAYS.search(said, start, again):  # the first may be a word of the label
        return None
    if not label.strip() or len(label) > _LABEL_SIGNS or ". " in label or _ARTICLE.search(label):
        return None
    return start if article is not None or _is_label(label) else None


def _is_label(label: str) -> bool:
    """Whether all of ``label``, which the title's first word follows, is the note's for certain."""
    _, *others = label.split(" ")
    return (
        label.split()[-1] not in _BEFORE_A_NAME
        and not _RUN_TOGETHER.search(label)
        and all(_LABEL_WORD.fullmatch(word) for word in others if word)
    )


def _first_word(title: str) -> str:
    """The title's first word, without its bracket; two where the first is an article."""
    words = _BRACKET.sub("", title).split()
    return " ".join(words[: 2 if words[0] in _ARTICLES else 1]).rstrip(",")


def _without_notes(text: str) -> str | None:
    while (note := _NOTE.search(text)) is not None:
        before = text[: note.start()].rstrip()
        if (closed := _CLOSED.match(text, note.start())) is None:
            return before[: last_sentence(before)] or (before if len(before) > INTRODUCTION_SIGNS else None)
        behind = text[closed.end() :]
        if before.endswith(("(", "[")):
            behind = behind.lstrip(_LOOSE)
        else:
            before = before.rstrip(_LOOSE)
        text = before + behind
    return text
