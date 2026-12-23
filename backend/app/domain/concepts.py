"""What names a concept (plan M3b A2): the key its labels are compared by, a competency's label and the IRI
it gets when it is confirmed.

Two labels are one where they differ only as wordings do (app/domain/wording.py) or in an article before
them: "die Stromstärke" is "Stromstärke". One article goes, definite or not, in any case; an article alone is
the label's own word. A label that needs its article ("Eine Welt") shares the key of the one without; the
concept's qualifier tells such two apart.
"""

import re
from uuid import UUID

from app.domain.iris import checked_base
from app.domain.wording import folded

_ARTICLE = re.compile(r"(?:der|die|das|des|dem|den|ein|eine|eines|einer|einem|einen) ")


def label_key(label: str) -> str:
    """``label`` as labels are compared; ValueError where it holds no letter or digit."""
    key = folded(label)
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
