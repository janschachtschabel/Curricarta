"""The word channel of the search for candidates (plan M3b E3; app/db/candidates.py): which concepts a text's
words name, or are like a part of. And what of the concepts a document may find at all (``OFFERED``).
"""

import re
import unicodedata
from collections.abc import Sequence
from typing import Any, Final
from uuid import UUID

from app.db.anchors import CV

MOST_WORDS: Final = 100  # of a text compared by their likeness; its other words are searched as they are
LONGEST_ENDING: Final = 30  # signs of a word's end looked up as a word of its own
_WORD: Final = re.compile(r"[^\W_]+")
_OPERATOR: Final = re.compile(r"[!-/:-@\[-`{-~]")  # the ASCII signs, among them all a pattern may be built of
# An ambiguous name too: whether its context holds is for whoever chooses among the candidates
_ROLES: Final = ["alt", "hidden", "ambiguous"]

# What may be seen, of the concept c, and of that what is searched for
SEEN = """c.merged_into_id IS NULL AND c.review_status_iri <> %(rejected)s
    AND (c.home_document_id IS NULL OR c.home_document_id = %(document)s)"""
OFFERED = f"c.concept_class = ANY(%(classes)s) AND {SEEN}"
# Whose labels are compared: a merged concept's too, which stand for what it was merged into. Of names that
# may come from a private document - a merged proposal's, and what a concept was called before (l) - without
# ``former`` only those of the document that asks
_NAMING = f"""((c.merged_into_id IS NOT NULL
        AND (%(former)s OR c.home_document_id IS NULL OR c.home_document_id = %(document)s))
    OR ({OFFERED}))"""
_CALLED = f"""l.role = ANY(%(roles)s) AND (%(former)s OR l.role = 'alt' OR c.home_document_id = %(document)s)
    AND {_NAMING}"""

# Each concept by the label that fits best, then by how many of its words the text says. A label fits by the
# share of its words the text says, in any form; by its likeness to one word of the text; or by the share of
# its words that a word of the text ends with, as "Primzahlen" is said of "Zahl", which it is too little
# like. That counts nearly as much as the word itself, more where the end is longer: a compound is what its
# end says, and is no kin to the many that begin as it does. Word by word, as a whole phrase is like none of
# its words, and each word once for all texts; a stop word only of a text that says nothing else. The words
# are split before (``words_of``): split here, the planner took them for a hundred times as many and read
# every label for each. The queries are written of lexemes, quoted: no sign of the text is an operator. A
# merged concept's fit counts for the one at its chain's end, if that is offered and none on the way was
# rejected: nothing is copied at a merge, so taking one back needs nothing here
BY_TEXT = rf"""
asked AS MATERIALIZED (
    SELECT a.n, said.lexemes, said.query
    FROM unnest(%(wordings)s::text[]) WITH ORDINALITY AS a (text, n) CROSS JOIN LATERAL (
        SELECT array_agg(lexeme) AS lexemes, string_agg(
            '''' || replace(replace(lexeme, '\', '\\'), '''', '''''') || '''', ' | '
        )::tsquery AS query
        FROM unnest(to_tsvector('german', a.text))
    ) AS said
), word AS MATERIALIZED (
    SELECT w.word, w.number, cardinality(ts_lexize('german_stem', w.word)) = 0 AS is_stop, ending.*
    FROM unnest(%(words)s::text[]) WITH ORDINALITY AS w (word, number) CROSS JOIN LATERAL (
        SELECT array_agg(stem) AS stems, array_agg(signs) AS signs,
            string_agg(quote_literal(stem), ' | ')::tsquery AS query
        FROM (
            SELECT stem, max(k) AS signs
            FROM generate_series(4, least(length(w.word) - 3, %(longest_ending)s)) AS k,
                unnest(ts_lexize('german_stem', right(w.word, k))) AS stem
            GROUP BY stem
        ) AS each
    ) AS ending
), saying AS MATERIALIZED (
    SELECT n, number FROM (
        SELECT s.n, number, w.is_stop, bool_and(w.is_stop) OVER (PARTITION BY s.n) AS only_stops
        FROM unnest(%(said_by)s::bigint[], %(said)s::bigint[]) AS s (n, number) JOIN word w USING (number)
    ) AS each
    WHERE only_stops OR NOT is_stop
), alike AS MATERIALIZED (
    SELECT w.number, c.id, similarity(c.pref_label, w.word) AS fit
    FROM word w JOIN concept c ON c.pref_label %% w.word
    WHERE w.number IN (SELECT number FROM saying) AND {_NAMING}
    UNION ALL
    SELECT w.number, c.id, similarity(l.label, w.word)
    FROM word w JOIN concept_label l ON l.label %% w.word JOIN concept c ON c.id = l.concept_id
    WHERE w.number IN (SELECT number FROM saying) AND {_CALLED}
), ending AS (
    SELECT w.number, c.id, c.pref_label AS label, w.word, w.stems, w.signs
    FROM word w JOIN concept c ON to_tsvector('german', c.pref_label) @@ w.query
    WHERE w.number IN (SELECT number FROM saying) AND {_NAMING}
    UNION ALL
    SELECT w.number, c.id, l.label, w.word, w.stems, w.signs
    FROM word w JOIN concept_label l ON to_tsvector('german', l.label) @@ w.query
        JOIN concept c ON c.id = l.concept_id
    WHERE w.number IN (SELECT number FROM saying) AND {_CALLED}
), parted AS MATERIALIZED (
    SELECT number, id, fit FROM alike
    UNION ALL
    SELECT e.number, e.id, said.share * (0.8 + 0.2 * said.signs / length(e.word))
    FROM ending e CROSS JOIN LATERAL (
        SELECT count(place)::real / count(*) AS share, max(e.signs[place]) AS signs
        FROM (
            SELECT array_position(e.stems, lexeme) AS place
            FROM unnest(tsvector_to_array(to_tsvector('german', e.label))) AS lexeme
        ) AS placed
    ) AS said
), sharing AS (
    SELECT a.n, c.id, c.pref_label AS label, a.lexemes
    FROM asked a JOIN concept c ON to_tsvector('german', c.pref_label) @@ a.query
    WHERE {_NAMING}
    UNION ALL
    SELECT a.n, c.id, l.label, a.lexemes
    FROM asked a JOIN concept_label l ON to_tsvector('german', l.label) @@ a.query
        JOIN concept c ON c.id = l.concept_id
    WHERE {_CALLED}
), fitting AS MATERIALIZED (
    SELECT s.n, s.id, said.words::real / said.of_all AS fit, said.words
    FROM sharing s CROSS JOIN LATERAL (
        SELECT count(*) FILTER (WHERE lexeme = ANY(s.lexemes)) AS words, count(*) AS of_all
        FROM unnest(tsvector_to_array(to_tsvector('german', s.label))) AS lexeme
    ) AS said
    UNION ALL
    SELECT s.n, a.id, a.fit, 0 FROM saying s JOIN parted a USING (number)
), standing (id, reached) AS (
    SELECT DISTINCT id, id FROM fitting
    UNION ALL
    SELECT s.id, c.merged_into_id FROM standing s JOIN concept c ON c.id = s.reached
    WHERE c.merged_into_id IS NOT NULL AND c.review_status_iri <> %(rejected)s
), by_text AS (
    SELECT n, id, 'text' AS channel, rank FROM (
        SELECT f.n, c.id,
            row_number() OVER (PARTITION BY f.n ORDER BY max(f.fit) DESC, max(f.words) DESC, c.id) AS rank
        FROM fitting f JOIN standing s ON s.id = f.id JOIN concept c ON c.id = s.reached
        WHERE {OFFERED} GROUP BY f.n, c.id
    ) AS ranked
    WHERE rank <= %(pool)s
)"""  # noqa: S608 - fixed parts

# The concepts with a word that begins as the words typed do, before the one still being typed is finished: a
# name that begins so itself goes first, then one that says the word whole, then the shorter. Followed through
# merges as above
BY_BEGINNING = rf"""
WITH RECURSIVE begun (id, label) AS (
    SELECT c.id, c.pref_label FROM concept c WHERE c.pref_label ~* %(typed)s AND {_NAMING}
    UNION ALL
    SELECT c.id, l.label FROM concept_label l JOIN concept c ON c.id = l.concept_id
    WHERE l.label ~* %(typed)s AND {_CALLED}
), standing (id, reached) AS (
    SELECT DISTINCT id, id FROM begun
    UNION ALL
    SELECT s.id, c.merged_into_id FROM standing s JOIN concept c ON c.id = s.reached
    WHERE c.merged_into_id IS NOT NULL AND c.review_status_iri <> %(rejected)s
)
SELECT c.id FROM begun b JOIN standing s ON s.id = b.id JOIN concept c ON c.id = s.reached
WHERE {OFFERED} GROUP BY c.id
ORDER BY bool_or(b.label ~* ('^' || %(typed)s)) DESC, bool_or(b.label ~* (%(typed)s || '\M')) DESC,
    min(length(b.label)), c.id
LIMIT %(pool)s
"""  # noqa: S608 - fixed parts


def beginning(typed: str) -> str | None:
    """The pattern of ``BY_BEGINNING`` for the words typed, none of whose signs is an operator; None where
    they begin no word."""
    words = " ".join(unicodedata.normalize("NFC", typed).split())
    if not words or not words[0].isalnum():
        return None
    return r"\m" + _OPERATOR.sub(r"\\\g<0>", words)


def words_of(texts: Sequence[str]) -> dict[str, Any]:
    """The values ``BY_TEXT`` reads of the texts: their wordings, their different words, and which text says
    which, both by their places from 1. A sign written in parts ("u" and its dots) is made one, as the
    labels have it; else it parts the word."""
    wordings = [unicodedata.normalize("NFC", text) for text in texts]
    places: dict[str, int] = {}
    said: list[tuple[int, int]] = []
    for n, wording in enumerate(wordings, 1):
        for word in list(dict.fromkeys(_WORD.findall(wording.lower())))[:MOST_WORDS]:
            said.append((n, places.setdefault(word, len(places) + 1)))
    return {
        "wordings": wordings, "words": list(places),
        "said_by": [n for n, _ in said], "said": [number for _, number in said],
        "longest_ending": LONGEST_ENDING,
    }  # fmt: skip


def offered_to(document_id: UUID | None, classes: Sequence[str], *, former: bool = True) -> dict[str, Any]:
    """The values ``OFFERED`` and ``BY_TEXT`` read beside the texts: the document that asks, if one does, and
    whether every concept is found by its former names too. The present label alone is shown, but whoever
    types the words could guess a private document's from what they find: not for anybody's search."""
    return {
        "document": document_id, "classes": list(classes), "roles": _ROLES, "former": former,
        "rejected": CV + "rev_rejected",
    }  # fmt: skip
