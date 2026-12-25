"""What links a concept to authority data (plan M3c A1, C1): the systems it is linked to, the IRI of an entry
there, and the key an entry is found by whatever its qualifier.

Wikipedia and the GND tell homonyms apart by a closing parenthesis: "Folge (Mathematik)" is one "Folge" among
several. Whoever looks for "Folge" has to see them all, or a word of two meanings seems to have one.
"""

import hashlib
import re
import unicodedata
from decimal import Decimal
from typing import Final, Literal
from uuid import UUID

from app.domain.concepts import CLOSING, folded_label, label_key

System = Literal["wikidata", "gnd", "esco"]
# What is proposed: exact matches are transitive, an error in one spreads, so a person alone sets them
PROPOSED_RELATION: Final = "https://w3id.org/wlo/curriculum/vocab#rel_closeMatch"

# What stands before an entry's id in its system's IRIs; an ESCO entry's id is its IRI
_NAMESPACE: Final[dict[System, str]] = {
    "wikidata": "http://www.wikidata.org/entity/",
    "gnd": "https://d-nb.info/gnd/",
    "esco": "",
}
_ITEM = re.compile(re.escape(_NAMESPACE["wikidata"]) + r"(Q[1-9][0-9]{0,15})")
# The steps a link's confidence has (app/domain/interpretation.py, link_confidence), so that both are shown
# alike: assumed, not calibrated
_SURE: Final = Decimal("0.9")
_LIKELY: Final = Decimal("0.7")
_RULES: Final = frozenset({"n2.title", "n2.item", "n2.name", "n2.skill", "n2.occupation"})


def target_iri(system: System, entry_id: str) -> str:
    """The IRI the system itself gives its entry (app/db/authority.py, Entry.id)."""
    return _NAMESPACE[system] + entry_id


def item_id(iri: str) -> str | None:
    """The id of the Wikidata item of this IRI, as ``target_iri`` gives it; None where it is of none."""
    found = _ITEM.fullmatch(iri)
    return found and found[1]


def alignment_iri(concept: str, alignment_id: UUID) -> str:
    """The IRI of an alignment of the concept, or the occupation, of the IRI ``concept``
    (app/domain/concepts.py, concept_iri; app/domain/occupation.py, occupation_iri):
    ``<base>alignment/<uuid>`` under the base that one was given under, whatever the service's is now."""
    return f"{concept.rsplit('/', 2)[0]}/alignment/{alignment_id}"


def base_key(label: str) -> str:
    """The key (``label_key``) of ``label`` without the parenthesis it closes with; the label's own where it
    has none, or no letter or digit before it. ValueError where the label has no key."""
    key = label_key(label)
    # folded: what a key leaves out, as a zero width space at the end, would hide the qualifier
    text = folded_label(label)
    if (qualifier := CLOSING.search(text)) is None:
        return key
    try:
        return label_key(text[: qualifier.start()])
    except ValueError:
        return key


def same_name(one: str, other: str) -> bool:
    """Whether two names of one key are the same name: no article dropped, as "Die Welle" is not "Welle", and
    upper and lower case the same but for the first letter, as "ELAN" is not "Elan"."""
    return folded_label(one) == folded_label(other) and _letters(one)[1:] == _letters(other)[1:]


def _letters(name: str) -> str:
    """The letters and digits in their case, without what folding settles: spaces, dashes, format signs."""
    return "".join(sign for sign in unicodedata.normalize("NFC", name) if sign.isalnum())


def source_hash(label: str, qualifier: str) -> str:
    """The SHA-256 of what a concept is looked up by, as 64 hex digits; in SQL app/db/alignment_lookup.py,
    SOURCE_HASH. A NUL parts the two: no text of the database holds one."""
    return hashlib.sha256(f"{label}\0{qualifier}".encode()).hexdigest()


def alignment_confidence(rule_id: str, *, item_confirmed: bool = False) -> Decimal:
    """How sure what a rule links is: likely, and sure only for a GND record of the item a person confirmed.
    ValueError for a rule there is not."""
    if rule_id not in _RULES:
        raise ValueError(f"no rule of an alignment: {rule_id}")
    return _SURE if rule_id == "n2.item" and item_confirmed else _LIKELY
