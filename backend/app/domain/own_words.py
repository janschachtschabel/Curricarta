"""An article's own words, without what its templates left in them: at the beginning the remains of infoboxes
(app/domain/infobox_remains.py), and here the notes for Wikipedia's editors, which its search dump has in the
text: "Vorlage:<name>/<part>/<label>", one directly behind another, and behind the last one a blank and the
article's own words. The label may be of several words, so where it ends the text does not say. What is not
certain is left out: a wrong beginning is worse than none."""

import re
from typing import Final

from app.domain.infobox_remains import ARTICLES, MAP_SIGNS, name_of, without_remains
from app.domain.introductions import INTRODUCTION_SIGNS, last_sentence

_NOTE = re.compile(r"Vorlage:(?=\S)")
_PATH: Final = r"Vorlage:[^/.,:()]{1,60}/(?:[^/.,:\s]+/)*"  # all of a note but its label
_HEAD = re.compile(_PATH)
# Notes whose label is one word, up to the sign that closes what they stand in
_CLOSED = re.compile(rf"(?:{_PATH}[^\s()\[\]/.,;:]+?)+(?=[)\]]|[.,;](?: |\Z))")
_LABEL_SIGNS: Final = 80  # of a label at most
_OPENING = re.compile(
    rf"(?:{'|'.join(ARTICLES)}|Als|Unter) "
)  # what no label has, and many a text starts with
_STEM: Final = 4  # signs of the title's word that are looked for behind it, where it may be inflected
# A word of a label behind its first: a small one, or one that labels have and no text starts with. Any other
# with a capital may be the text's own first ("Als", a forename), which nothing in the text tells apart
_LABEL_WORD = re.compile(
    r"[a-zäöüß][\w-]*|[A-ZÄÖÜ]+(?:-[A-ZÄÖÜ]+)+"
    r"|(?:[A-ZÄÖÜ]+-)?(?:Angaben?|Begründung|Bild|Code|Datei|Gebiet|Gemeinde|Hinten|Koordinaten?|Nachweis"
    r"|Parameter|Patrozinium|Titel|Wappen|Werte?|Wikidata|Zahl)|BW"
)
# The small words that a label does not end in, and that a name may start with
_BEFORE_A_NAME: Final = frozenset(
    ("am", "da", "de", "der", "di", "im", "in", "la", "le", "van", "vom", "von", "zu", "zum")
)
_PARAMETER = re.compile(r"Para [0-9]{2}\b")
_LOOSE: Final = " ,;:"  # what parts a note from the words beside it
_SAYS = re.compile(r"\(|\b(?:ist|sind|war|waren)\b")


def own_words(text: str, title: str) -> str | None:
    """``text``, on one line, of the article ``title`` without what infoboxes left before it and without the
    notes in it. Behind notes it starts with an article, "Als" or "Unter" that the title soon follows, or with
    the title's first word; a note within is cut out where its end is certain, else the text ends with the
    last sentence before it. None where that is not certain."""
    own = without_remains(text, title)
    if own is None or (start := _beginning(own, title) if _NOTE.match(own) else 0) is None:
        return None
    return _without_notes(own[start:])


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
    """Where the text starts in ``said``, a label and what follows it; ``word`` is the title's first."""
    stem = word.split()[-1][:_STEM].casefold()
    for opening in _OPENING.finditer(said, 0, _LABEL_SIGNS):
        near = said[opening.end() : opening.end() + _LABEL_SIGNS]
        if stem in near.casefold():
            return opening.start() if _is_label(said[: opening.start()]) else None
    at = said.find(word)
    if at < 0 or said[at + len(word) : at + len(word) + 1].isalnum():
        return None
    again = said.find(word, at + len(word))
    if again >= 0 and not _SAYS.search(said, at, again):  # the first may be a word of the label
        return None
    return at if said[:at].endswith(" ") and _is_label(said[:at]) else None


def _is_label(label: str) -> bool:
    """Whether all of ``label``, behind which the text may start, is the note's for certain."""
    if not label.strip() or len(label) > _LABEL_SIGNS:
        return False
    first, *others = MAP_SIGNS.sub("", _PARAMETER.sub("Para", label)).split(" ")
    return ([first, *filter(None, others)][-1] not in _BEFORE_A_NAME) and all(
        _LABEL_WORD.fullmatch(word) for word in others if word
    )


def _first_word(title: str) -> str:
    """The title's first word, without its bracket; two where the first is an article."""
    words = name_of(title).split()
    return " ".join(words[: 2 if words[0] in ARTICLES else 1]).rstrip(",")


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
