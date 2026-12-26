"""The words a section of a document is searched by (plan M4 A5; table section_words): the stems of its title,
and of its title and its statements, by the search configuration ``german`` of PostgreSQL.

They are told of what others are shown (app/db/access.py, ``row_shown``): no rejected row, nor what lies
under a rejected node. Of a frozen document they are stored, whatever the rights of its entry, and nothing
they were told from changes after; who may be told that a word stands there is asked at each search, before
the word (app/db/wording_search.py). A draft's are told as it is searched. They are wording: they go into no
log line, no error, no audit entry.

A text and a term typed go through one rule, ``as_searched``: one spelling (app/db/searched.py), a word
parted at a line's end whole again, and words that a sign alone joins apart ("Strom/Spannung", "z.B.", "5-6"),
which PostgreSQL's parser would else take for one path, host or negative number. What is not found by it: a
word within a compound ("Optik" in "Strahlenoptik").

A change of these rules, or of the stems a new major version of PostgreSQL tells: raise ``MAP_RULES``
(app/domain/map_rules.py); python -m app.db.map_rules then writes the words anew.
"""

from typing import Final
from uuid import UUID

import psycopg

from app.db.access import content_shown, row_shown
from app.db.searched import one_spelling
from app.domain.l1 import WORDING_FIELDS
from app.domain.wording import SUPPLEMENTING

# stands beside a sign that parts two words, for the parser alone; one spelling leaves none in a text
APART: Final = "\x01"
# a word parted at a line's end goes on with a small letter (app/domain/wording.py, ``unparted``), but
# before "und" and its like the hyphen is the word's own: an excerpt shows it
_PARTED = (
    r"(?<=[[:alpha:]])[-\u00AD\u2010\u2011][ \t\u00A0]*[\r\n]\s*(?=[[:lower:]])"
    rf"(?!({SUPPLEMENTING})\M)"
)
# the signs by which the parser takes words for one path, address, tag, entity or number; of some of these it
# keeps no word, and an excerpt none of their text. Between digits a point stays: "1.5" is one word
_JOINING = (
    r"[/\\@_<>&~+]|(?<=[[:alpha:]])\.(?=[[:alnum:]])|(?<=[[:digit:]])\.(?=[[:alpha:]])|-(?=[[:digit:]])"
)
# the signs of a section that are looked at: a vector holds 1 MB, and one too large would refuse the freeze.
# Some hundred pages under one title; what stands after is not found
_MOST_SIGNS: Final = 250_000
_FIELDS = ", ".join(f"({at}, s.details ->> '{name}')" for at, name in enumerate(WORDING_FIELDS, start=3))
# the texts of the statement ``s``, each a passage of its own, the wording first
PASSAGES: Final = f"(VALUES (1, s.verbatim), (2, s.lead_in), {_FIELDS})"


def as_searched(text: str) -> str:
    """The SQL text expression ``text`` as it is searched, and as an excerpt is cut from it."""
    whole = f"regexp_replace({text}, '{_PARTED}', '', 'g')"
    spelt = f"translate({one_spelling(whole)}, U&'\\2010\\2011', '--')"
    return f"regexp_replace({spelt}, '{_JOINING}', chr(1) || '\\&' || chr(1), 'g')"


def sections_of(documents: str) -> str:
    """The query of the sections of ``documents``, an SQL array of ids: document_id, node_id, title_words,
    words."""
    return f"""SELECT n.document_id, n.id AS node_id,
    strip(to_tsvector('german', named.title)) AS title_words,
    strip(to_tsvector('german', left(concat_ws(E'\\n', named.title, said.text), {_MOST_SIGNS}))) AS words
FROM node n CROSS JOIN LATERAL (SELECT coalesce({as_searched("n.original_title")}, '') AS title) named
CROSS JOIN LATERAL (
    SELECT string_agg({as_searched("passage.said")}, E'\\n') AS text
    FROM statement s CROSS JOIN LATERAL {PASSAGES} AS passage (place, said)
    WHERE s.node_id = n.id AND {content_shown("s")} AND passage.said IS NOT NULL
) said
WHERE n.document_id = ANY({documents}) AND {row_shown("n", "id")}"""  # noqa: S608 - fixed parts


def no_words(alias: str) -> str:
    """Whether the words of the frozen document ``alias`` were never written; one that is counted and holds no
    section has none to write."""
    return f"""(NOT EXISTS (SELECT FROM section_words section WHERE section.document_id = {alias}.id)
    AND NOT EXISTS (SELECT FROM document_measure number WHERE number.document_id = {alias}.id
        AND number.measure = 'nodes' AND number.value = 0))"""  # noqa: S608 - fixed parts


_WRITE = f"""
INSERT INTO section_words (document_id, node_id, title_words, words)
{sections_of("ARRAY[%(document)s::uuid]")}
"""


async def write_section_words(connection: psycopg.AsyncConnection, document_id: UUID) -> None:
    """Store the words of the document's sections in place of those it had; under the tree's lock, which the
    caller holds."""
    await connection.execute("DELETE FROM section_words WHERE document_id = %s", (document_id,))
    await connection.execute(_WRITE, {"document": document_id})
