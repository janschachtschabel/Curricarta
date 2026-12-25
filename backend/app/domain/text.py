"""Text as the stores keep it: PostgreSQL's text and jsonb take no NUL, UTF-8 no lone surrogate."""

import re
import unicodedata

UNSTORABLE = re.compile(f"[{chr(0)}{chr(0xD800)}-{chr(0xDFFF)}]")
_UMLAUTS = str.maketrans({"\u00e4": "ae", "\u00f6": "oe", "\u00fc": "ue"})


def folded(text: str) -> str:
    """``text`` as names are compared by the rules of the map: in one case, its umlauts written out, its
    spaces one, without the hyphens that show at a line's end alone. Raised digits stay what they are:
    "5\u00b2" is no 52."""
    plain = unicodedata.normalize("NFC", text.replace("\u00ad", ""))
    return " ".join(plain.casefold().translate(_UMLAUTS).split())


def storable(value: str | None) -> str | None:
    """``value`` as it is, or ValueError where the stores would refuse it: the validator of an input that
    goes on to a query as it came (a filter, an IRI), so that it ends as a refusal, not as an error there."""
    if value is not None and UNSTORABLE.search(value):
        raise ValueError("a NUL or a lone surrogate is no text the database keeps")
    return value
