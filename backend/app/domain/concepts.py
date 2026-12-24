"""What names a concept (plan M3b A2): the key its labels are compared by, a competency's label and the IRI
it gets when it is confirmed.

Two labels are one where they differ only as wordings do (app/domain/wording.py) or in a definite article
before them: "die Stromstärke" is "Stromstärke". One article goes, in any case; an article alone is the
label's own word. Labels of one key are linked by rule, no model asked, so the key keeps what tells two
concepts apart: an indefinite article ("Eine Welt" is not "Welt") and, unlike a wording's hash, the "ß"
("Maße" is not "Masse"). "STRASSE" is therefore not "Straße".
"""

import re
from uuid import UUID

from app.domain.iris import checked_base
from app.domain.wording import folded

_ARTICLE = re.compile(r"(?:der|die|das|des|dem|den) ")
_SHARP_S = re.compile("[ß\N{LATIN CAPITAL LETTER SHARP S}]")
# stands for "ß" while the label is folded, which would make it "ss": a small letter folding leaves as it is,
# so that a word parted before it is still joined, and one no German label holds
_STAND_IN = "\N{LATIN LETTER WYNN}"


def folded_label(label: str) -> str:
    """``label`` folded as a wording is, its "ß" kept: its key but for the article."""
    return folded(_SHARP_S.sub(_STAND_IN, label)).replace(_STAND_IN, "ß")


def label_key(label: str) -> str:
    """``label`` as labels are compared; ValueError where it holds no letter or digit."""
    key = folded_label(label)
    if (article := _ARTICLE.match(key)) is not None:
        key = key[article.end() :]
    if not any(sign.isalnum() for sign in key):
        raise ValueError("no key for a label without a letter or digit")  # the label itself stays untold
    return key


def competency_label(content: str, lemma: str) -> str:
    """The label of the competency made of a content concept and an operator: "Ohmsches Gesetz anwenden"."""
    return f"{content} {lemma}"


def concept_iri(base: str, concept_id: UUID) -> str:
    """The concept's IRI: ``<base>concept/<uuid>``, of nothing its editors may change."""
    return f"{checked_base(base)}concept/{concept_id}"
