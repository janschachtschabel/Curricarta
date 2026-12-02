"""Which IRIs the tables take as a MEM IRI (migration 0030): what the import keeps, and what the exports write
as an IRI and not as a literal - a module of its own, as the Kern graph's version holds it
(tests/exports/test_kern_versions.py) and not the import."""

import re

MAX_IRI = 2000  # as the tables take one (migration 0030)
# the CHECK of the tables' MEM IRIs (migration 0030) and the query client's IRI rule, whichever is stricter:
# [:cntrl:] holds the C1 controls too, Python's \s every Unicode space; no lone surrogate, which is no UTF-8
_STORABLE_IRI = re.compile(r'https?://[^\s\x00-\x1f\x7f-\x9f\ud800-\udfff<>"{}|\\^`]+')


def storable_iri(value: str) -> bool:
    """Whether the tables take ``value`` as a MEM IRI."""
    return len(value) <= MAX_IRI and _STORABLE_IRI.fullmatch(value) is not None
