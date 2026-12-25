"""The only way authority data is read (plan M3c C2; migration authority): by the key of a title (``titled``),
by the item a GND record names (``of_items``), by words (``skills_like``; whether
any fits, ``any_skill_like``), as the editors ask (``entries_like``), and by id (``of_ids``). Occupations are
searched in app/db/occupation_search.py, the same way. Wikipedia's introductions are not found here: no search
offers them (``Searched``).

Each search is one statement and finds the active release by its pointer there (``authority_source``): a swap
between two leaves each whole, and every entry says of which ``version`` it is. The pointer is joined, not
read before and given as a value: so the planner takes the words' index before the server has counted a new
release's rows, too. An entry is found once, however many of its names fit; ties go by the id, so that one
question has one answer.
"""

from collections.abc import Collection, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Final

import psycopg
from psycopg.rows import dict_row

from app.db.authority import KINDS, Searched, SearchedKind
from app.db.candidate_words import SAID, words_of
from app.domain.alignment import base_key
from app.domain.concepts import label_key

Query = tuple[str, dict[str, Any]]
# The words of what an editor asks that are compared by their likeness, the longest: each is a search of its
# own, and somebody waits for the answer. The others are found as they are
LIKENED: Final = 12
# From how many signs on a name is found by its beginning, and how many of the names that begin so are read,
# the shortest, for each entry asked for: one may have several of them, and each is looked up
BEGINNING: Final = 3
_NAMES_READ: Final = 5
# What comes after all that a name goes on with: the last sign as glibc's locales, C and ICU order them; that
# of glibc, a letter, twice, as a name may go on with it and more. Right in German, English, C and ICU's root;
# a locale that sorts two letters as one (Czech "ch", Danish "aa", Hungarian "sz") may miss names whose
# beginning ends between the two
_LAST: Final = {"in_glibc": "\u9fa5" * 2, "in_c": "\U0010ffff", "in_icu": "\uffff"}

# The names in the source's active release that fit, as ``match`` says it of the label l. Joined LATERAL, and
# with OFFSET 0 a query of its own, so that each key and each word is looked up by itself: joined freely, the
# planner read every label for a few hundred keys
NAMES = """(
        SELECT l.release_id, l.entry_id, l.label, l.role, l.label_key
        FROM authority_source s JOIN authority_label l ON l.release_id = s.active_release_id
        WHERE s.source = %(source)s AND {match} OFFSET 0
    )"""
SHOWN = """e.id, e.kind, e.label, e.description, e.code, e.same_as, e.ambiguous, r.version"""
_ENTRY = """JOIN authority_entry e ON e.release_id = f.release_id AND e.id = f.entry_id
    JOIN authority_release r ON r.id = e.release_id"""

# Those named so themselves before those of which it is a variant, then by the label: "Folge" is before
# "Folge (Mathematik)". In an order no server's locale changes
_BY_KEY = f"""
SELECT f.key AS asked, {SHOWN}, row_number() OVER (
    PARTITION BY f.key ORDER BY f.own DESC, e.label COLLATE "C", e.id COLLATE "C"
) AS rank
FROM (
    SELECT k.key, l.release_id, l.entry_id, bool_or(l.role = 'pref') AS own
    FROM unnest(%(keys)s::text[]) AS k (key)
        CROSS JOIN LATERAL {NAMES.format(match="l.base_key = k.key")} AS l
    GROUP BY k.key, l.release_id, l.entry_id
) AS f {_ENTRY}
ORDER BY asked, rank
"""  # noqa: S608 - fixed parts
_BY_ITEM = f"""
SELECT f.same_as AS asked, {SHOWN},
    row_number() OVER (PARTITION BY f.same_as ORDER BY e.id COLLATE "C") AS rank
FROM (
    SELECT g.release_id, g.id AS entry_id, g.same_as
    FROM unnest(%(items)s::text[]) AS i (item) CROSS JOIN LATERAL (
        SELECT g.release_id, g.id, g.same_as
        FROM authority_source s JOIN authority_entry g ON g.release_id = s.active_release_id
        WHERE s.source = 'gnd' AND g.same_as = i.item OFFSET 0
    ) AS g
) AS f {_ENTRY}
ORDER BY asked, rank
"""  # noqa: S608 - fixed parts
# Each id by itself (LATERAL, OFFSET 0), as each key above: joined freely, the whole release was read for
# twenty of them until the server had counted its rows
_BY_ID = f"""
SELECT e.id AS asked, {SHOWN}, 1 AS rank
FROM authority_source s
    JOIN authority_release r ON r.id = s.active_release_id
    CROSS JOIN unnest(%(ids)s::text[]) AS i (id)
    CROSS JOIN LATERAL (
        SELECT * FROM authority_entry g WHERE g.release_id = r.id AND g.id = i.id OFFSET 0
    ) AS e
WHERE s.source = %(source)s
"""  # noqa: S608 - fixed parts
# The names that begin with %(whole)s, the shortest first: read from the index alone, as there may be a
# hundred thousand. That has them in the order of the server's locale, which no LIKE is led by: hence a range,
# and of that what begins so to the letter. Two entries may have one name: it is looked up once, told from the
# one before it in their order, as to group them all first takes thrice as long. Of a kind, any number of
# names of another may come before
_BEGUN = """
SELECT l.release_id, l.entry_id, n.signs
FROM (SELECT *, lag(label_key) OVER (ORDER BY signs, label_key COLLATE "C") AS before FROM (
    SELECT l.release_id, l.label_key, length(l.label_key) AS signs
    FROM authority_source s JOIN authority_label l ON l.release_id = s.active_release_id
    WHERE s.source = %(source)s AND %(begins)s
        AND l.label_key >= %(whole)s::text AND l.label_key <= greatest(
            %(whole)s::text || %(in_glibc)s, %(whole)s::text || %(in_c)s, %(whole)s::text || %(in_icu)s
        ) AND starts_with(l.label_key, %(whole)s::text)
    ORDER BY signs, l.label_key COLLATE "C" LIMIT CASE WHEN %(kinds)s::text[] IS NULL THEN %(names)s END
) AS named) AS n CROSS JOIN LATERAL (
    SELECT l.release_id, l.entry_id FROM authority_label l
    WHERE l.release_id = n.release_id AND l.label_key = n.label_key OFFSET 0
) AS l
WHERE n.label_key IS DISTINCT FROM n.before AND (%(kinds)s::text[] IS NULL OR EXISTS (
    SELECT FROM authority_entry e
    WHERE e.release_id = l.release_id AND e.id = l.entry_id AND e.kind = ANY(%(kinds)s) OFFSET 0
))
ORDER BY n.signs, n.label_key COLLATE "C" LIMIT %(names)s
"""
# The entry whose id was typed, then the title typed whole, then the others of its key, then those with a name
# that begins so
_BY_WORDING = f"""
SELECT {SHOWN},
    row_number() OVER (ORDER BY f.place, f.signs, e.label COLLATE "C", e.id COLLATE "C") AS rank
FROM (
    SELECT DISTINCT ON (release_id, entry_id) release_id, entry_id, place, signs FROM (
        SELECT s.active_release_id AS release_id, %(id)s::text AS entry_id, 0 AS place, 0 AS signs
        FROM authority_source s WHERE s.source = %(source)s
        UNION ALL
        SELECT l.release_id, l.entry_id,
            CASE WHEN l.label_key = %(whole)s THEN 1 WHEN l.role = 'pref' THEN 2 ELSE 3 END, 0
        FROM {NAMES.format(match="l.base_key = %(key)s")} AS l
        UNION ALL
        SELECT release_id, entry_id, 4, signs FROM ({_BEGUN}) AS begun
    ) AS named ORDER BY release_id, entry_id, place, signs
) AS f {_ENTRY}
WHERE %(kinds)s::text[] IS NULL OR e.kind = ANY(%(kinds)s)
ORDER BY rank LIMIT %(limit)s
"""  # noqa: S608 - fixed parts

# The condition on the source is the indexes' own, to the letter
_WORDED = NAMES.replace("{match}", "l.source IN ('esco', 'kldb') AND {match}")
# Each entry by the name that fits best, weighed as concepts are for a text (app/db/candidate_words.py,
# BY_TEXT): by the share of the name's words the text says, in any form; by the name's likeness to one word of
# the text; or by the share of its words that a word of the text ends with, which counts a little less
_BY_WORDS = f"""
WITH {SAID}, alike AS MATERIALIZED (
    SELECT w.number, l.release_id, l.entry_id, similarity(l.label, w.word) AS fit
    FROM word w CROSS JOIN LATERAL {_WORDED.format(match="l.label %% w.word")} AS l
    WHERE w.number IN (SELECT number FROM saying)
), ending AS MATERIALIZED (
    SELECT w.number, l.release_id, l.entry_id, said.share * (0.8 + 0.2 * said.signs / length(w.word)) AS fit
    FROM word w
        CROSS JOIN LATERAL {_WORDED.format(match="to_tsvector('german', l.label) @@ w.query")} AS l
        CROSS JOIN LATERAL (
            SELECT count(place)::real / count(*) AS share, max(w.signs[place]) AS signs
            FROM (
                SELECT array_position(w.stems, lexeme) AS place
                FROM unnest(tsvector_to_array(to_tsvector('german', l.label))) AS lexeme
            ) AS placed
        ) AS said
    WHERE w.number IN (SELECT number FROM saying)
), fitting AS (
    SELECT a.n, l.release_id, l.entry_id, said.words::real / said.of_all AS fit, said.words
    FROM asked a
        CROSS JOIN LATERAL {_WORDED.format(match="to_tsvector('german', l.label) @@ a.query")} AS l
        CROSS JOIN LATERAL (
            SELECT count(*) FILTER (WHERE lexeme = ANY(a.lexemes)) AS words, count(*) AS of_all
            FROM unnest(tsvector_to_array(to_tsvector('german', l.label))) AS lexeme
        ) AS said
    UNION ALL
    SELECT s.n, p.release_id, p.entry_id, p.fit, 0
    FROM saying s JOIN (SELECT * FROM alike UNION ALL SELECT * FROM ending) AS p USING (number)
), best AS MATERIALIZED (
    SELECT n, release_id, entry_id, max(fit) AS fit, max(words) AS words
    FROM fitting GROUP BY n, release_id, entry_id
)
SELECT * FROM (
    SELECT f.n AS asked, {SHOWN},
        row_number() OVER (PARTITION BY f.n ORDER BY f.fit DESC, f.words DESC, e.id COLLATE "C") AS rank
    FROM best f {_ENTRY}
    WHERE %(kinds)s::text[] IS NULL OR e.kind = ANY(%(kinds)s)
) AS ranked
WHERE rank <= %(limit)s ORDER BY asked, rank
"""  # noqa: S608 - fixed parts
# The texts that say a word, in any form, of a name of an entry of these kinds: what the first part of
# ``fitting`` finds
_SHARED = f"""
WITH {SAID}
SELECT a.n FROM asked a WHERE EXISTS (
    SELECT FROM {_WORDED.format(match="to_tsvector('german', l.label) @@ a.query")} AS l
        JOIN authority_entry e ON e.release_id = l.release_id AND e.id = l.entry_id
    WHERE e.kind = ANY(%(kinds)s)
)
"""  # noqa: S608 - fixed parts
# Compiling a query of so many parts takes longer than running it
NO_JIT = "SET LOCAL jit = off"


@dataclass(frozen=True)
class Found:
    """An entry of the release ``version``; ``rank`` is its place from 1 among those found with it. ``label``
    is its own name, whichever of its names it was found by."""

    id: str
    kind: str
    label: str
    description: str | None
    code: str | None
    same_as: str | None
    ambiguous: bool
    version: str
    rank: int
    introduction: str | None = None  # of an item's article, where who shows it adds it; no search has it


async def titled(
    connection: psycopg.AsyncConnection, source: Searched, keys: Collection[str]
) -> dict[str, list[Found]]:
    """The entries with a name of each key, whatever qualifier that has: ``keys`` as ``base_key``
    (app/domain/alignment.py) makes them, each of them in the answer."""
    found = await found_by(connection, keyed(source, keys))
    return {key: found.get(key, []) for key in keys}


async def of_items(connection: psycopg.AsyncConnection, items: Collection[str]) -> dict[str, list[Found]]:
    """The GND's records that name each of these Wikidata items, by QID, each of them in the answer."""
    found = await found_by(connection, recorded(items))
    return {item: found.get(item, []) for item in items}


async def of_ids(
    connection: psycopg.AsyncConnection, source: Searched, ids: Collection[str]
) -> dict[str, Found]:
    """The entries with these ids; one the active release does not know is left out."""
    values = {"source": source, "ids": list(dict.fromkeys(ids))}
    return {id: entry for id, [entry] in (await found_by(connection, (_BY_ID, values))).items()}


async def entries_like(
    connection: psycopg.AsyncConnection,
    source: Searched,
    words: str,
    *,
    kind: SearchedKind | None = None,
    limit: int = 20,
) -> list[Found]:
    """The entries an editor may mean, of ``kind`` or any: of ESCO and the KldB by ``words``, as
    ``skills_like``, but only the LIKENED longest of them by a part or a word alike; of
    Wikidata and the GND, whose words no index has, the one whose id it is, those called so to the letter but
    for case and qualifier, and then, from BEGINNING signs on, those with a name that begins so."""
    kinds = None if kind is None else [kind]
    if source in ("esco", "kldb"):
        found = await found_by(connection, worded(source, [words], kinds, limit, longest=LIKENED))
        return found.get(1, [])
    if kinds == list(KINDS[source]):  # its only one: to tell it costs a look at each entry
        kinds = None
    return (await found_by(connection, phrased(source, words, kinds, limit))).get(None, [])


async def skills_like(
    connection: psycopg.AsyncConnection, texts: Sequence[str], *, limit: int = 40
) -> list[list[Found]]:
    """The skills of ESCO that share words, or parts of them, with each text, the best fitting first, in the
    texts' order. No sign of a text is an operator."""
    if not texts:
        return []
    found = await found_by(connection, worded("esco", texts, ["skill"], limit))
    return [found.get(n, []) for n in range(1, len(texts) + 1)]


async def any_skill_like(connection: psycopg.AsyncConnection, texts: Sequence[str]) -> list[bool]:
    """Whether ``skills_like`` finds any for each text, in the texts' order. A word shared is one it would
    find and is looked up at once; only the other texts are compared by parts and likeness, which is dear.
    Two statements: a swap of the release between them may answer some texts by the new one, for
    which align.run looks every concept up again."""
    if not texts:
        return []
    query, values = shared(texts)
    async with connection.transaction(), connection.cursor() as rows:
        await rows.execute(NO_JIT)
        await rows.execute(query.encode(), values, prepare=False)
        sharing = {n for (n,) in await rows.fetchall()}
    others = [n for n in range(1, len(texts) + 1) if n not in sharing]
    alike = await skills_like(connection, [texts[n - 1] for n in others], limit=1)
    found = sharing | {n for n, some in zip(others, alike, strict=True) if some}
    return [n in found for n in range(1, len(texts) + 1)]


def shared(texts: Sequence[str]) -> Query:
    """The first query of ``any_skill_like``."""
    return _SHARED, words_of(texts) | {"source": "esco", "kinds": ["skill"]}


def keyed(source: Searched, keys: Collection[str]) -> Query:
    """The query of ``titled``."""
    return _BY_KEY, {"source": source, "keys": list(dict.fromkeys(keys))}


def recorded(items: Collection[str]) -> Query:
    """The query of ``of_items``."""
    return _BY_ITEM, {"items": list(dict.fromkeys(items))}


def phrased(source: Searched, words: str, kinds: Sequence[str] | None, limit: int) -> Query:
    """The query of ``entries_like`` by wording. The ids of both sources are written with capitals."""
    values: dict[str, Any] = {
        "source": source, "id": words.strip().upper(), "whole": None, "key": None,
        "kinds": None if kinds is None else list(kinds), "limit": limit, "names": limit * _NAMES_READ,
        "begins": False,
    } | _LAST  # fmt: skip
    with suppress(ValueError):  # signs alone: no name
        whole = label_key(words)
        values |= {"whole": whole, "key": base_key(words), "begins": len(whole) >= BEGINNING}
    return _BY_WORDING, values


def worded(
    source: Searched, texts: Sequence[str], kinds: Sequence[str] | None, limit: int, *,
    longest: int | None = None,
) -> Query:  # fmt: skip
    """The query of ``skills_like``, for entries of ``kinds``, or of all, by the ``longest`` words
    alone (app/db/candidate_words.py, words_of)."""
    return _BY_WORDS, words_of(texts, longest=longest) | {
        "source": source, "kinds": None if kinds is None else list(kinds), "limit": limit,
    }  # fmt: skip


async def found_by(connection: psycopg.AsyncConnection, query: Query) -> dict[Any, list[Found]]:
    """What the query finds, by what was ``asked``. Never prepared: after some uses the server keeps one plan
    for any number of keys and words. In a transaction of the caller's jit stays off to its end."""
    found: dict[Any, list[Found]] = {}
    text, values = query
    async with connection.transaction(), connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(NO_JIT)
        await rows.execute(text.encode(), values, prepare=False)
        for row in await rows.fetchall():
            found.setdefault(row.pop("asked", None), []).append(Found(**row))
    return found
