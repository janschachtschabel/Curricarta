"""What links a concept to authority data (plan M3c A1): the key an entry is found by whatever its qualifier.

Wikipedia and the GND tell homonyms apart by a closing parenthesis: "Folge (Mathematik)" is one "Folge" among
several. Whoever looks for "Folge" has to see them all, or a word of two meanings seems to have one.
"""

import re

from app.domain.concepts import label_key

# After a space: "Schüler(innen)" has a part of the word in parentheses, not a qualifier
_QUALIFIER = re.compile(r"\s\([^()]*\)\s*\Z")


def base_key(label: str) -> str:
    """The key (``label_key``) of ``label`` without the parenthesis it closes with; the label's own where it
    has none, or no letter or digit before it. ValueError where the label has no key."""
    key = label_key(label)
    if (qualifier := _QUALIFIER.search(label)) is None:
        return key
    try:
        return label_key(label[: qualifier.start()])
    except ValueError:
        return key
