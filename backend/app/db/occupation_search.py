"""Occupations in the authority data (plan M3c F1), read as app/db/authority_search.py reads: the names of the
KldB's directory a text may say (``directory_names``) or an editor may mean (``names_like``), and ESCO's
occupations for one of the KldB (``esco_occupations``).

The KldB's key leads from a code to groups of ISCO, in which ESCO has its occupations: those are the
candidates, the main group's first, in each as they fit the name by words. Where it leads to none - a code
without a key, a release without the code, or none loaded - all occupations are, as they fit.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from typing import Final

import psycopg

from app.db.authority import Searched
from app.db.authority_search import LIKENED, NAMES, NO_JIT, SHOWN, Found, found_by, worded
from app.domain.occupation import OccupationName, occupation_keys, said_words, search_words

_JOINING: Final = frozenset({"und", "oder", "bzw"})
ALIKE: Final = 1_000  # occupations whose place by words is asked for: more than any group of ISCO has
_SIGNS = re.compile(r"[%_\\]")  # what a pattern of LIKE reads as no letter

_HAVING = f"""
SELECT DISTINCT l.entry_id, l.label, r.version FROM unnest(%(parts)s::text[]) AS p (part)
    CROSS JOIN LATERAL {NAMES.format(match="l.source IN ('esco', 'kldb') AND l.label ILIKE p.part")} AS l
    JOIN authority_release r ON r.id = l.release_id
ORDER BY l.entry_id, l.label
"""  # noqa: S608 - fixed parts
# Those most like the words before the longer ones that have them, too
_LIKE = """
SELECT l.entry_id, l.label, r.version FROM {names} AS l JOIN authority_release r ON r.id = l.release_id
GROUP BY l.entry_id, l.label, r.version
ORDER BY similarity(l.label, %(words)s) DESC, l.label COLLATE "C", l.entry_id LIMIT %(limit)s
"""
_OF_GROUPS = f"""
SELECT a.n AS asked, {SHOWN}, k.rank
FROM unnest(%(codes)s::text[]) WITH ORDINALITY AS a (code, n)
    JOIN authority_source d ON d.source = 'kldb'
    JOIN authority_relation k ON k.release_id = d.active_release_id AND k.from_id = a.code
    JOIN authority_source s ON s.source = 'esco'
    JOIN authority_entry e ON e.release_id = s.active_release_id AND e.kind = 'occupation'
        AND e.code = k.to_id
    JOIN authority_release r ON r.id = e.release_id
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Directory:
    """Names of the KldB's release ``version``; "" where there is none."""

    names: tuple[OccupationName, ...]
    version: str


@dataclass(frozen=True)
class EscoOccupations:
    """The candidates for an occupation, the best first, and the ids of those ``named`` as it is: by their own
    name or an alternative, in any of its forms."""

    candidates: tuple[Found, ...]
    named: frozenset[str]


async def directory_names(connection: psycopg.AsyncConnection, texts: Collection[str]) -> Directory:
    """The names of the KldB that the texts may say, and more; none where it is not loaded."""
    having = await _having(connection, "kldb", texts)
    return Directory(
        tuple(OccupationName(code, name) for code, name, _ in having), having[0][2] if having else ""
    )


async def names_like(connection: psycopg.AsyncConnection, words: str, *, limit: int) -> Directory:
    """The names of the KldB that have every one of the words, as a part and in any of its forms - of many
    words the first LIKENED -, those most like them first. A name typed for men and women is one word; what
    joins words and a single letter ("(m/w/d)") count only where there is nothing else."""
    said = said_words(words)
    wanted = [word for word in said if len(word) > 1 and word.casefold() not in _JOINING] or said
    wanted = wanted[:LIKENED]
    if not wanted:
        return Directory((), "")
    match = " AND ".join(f"l.label ILIKE ANY(%(word{n})s)" for n in range(len(wanted)))
    query = _LIKE.format(names=NAMES.format(match=f"l.source IN ('esco', 'kldb') AND {match}"))
    values = {f"word{n}": _parts(word) for n, word in enumerate(wanted)}
    async with connection.transaction():
        await connection.execute(NO_JIT)
        cursor = await connection.execute(
            query.encode(), {"source": "kldb", "words": words, "limit": limit, **values}, prepare=False
        )
        found = await cursor.fetchall()
    return Directory(
        tuple(OccupationName(code, name) for code, name, _ in found), found[0][2] if found else ""
    )


async def esco_occupations(
    connection: psycopg.AsyncConnection, asked: Sequence[OccupationName]
) -> list[EscoOccupations]:
    """What ESCO has for each occupation of the KldB, by its code and name, in their order."""
    if not asked:
        return []
    names = [each.name for each in asked]
    of_groups = await found_by(connection, (_OF_GROUPS, {"codes": [each.code for each in asked]}))
    alike = await found_by(connection, worded("esco", names, ["occupation"], ALIKE))
    keys: dict[str, set[str]] = {}
    for entry, label, _ in await _having(connection, "esco", names):
        keys.setdefault(entry, set()).update(occupation_keys(label))
    made = []
    for n, name in enumerate(names, start=1):
        by_words = alike.get(n, [])
        if grouped := of_groups.get(n):
            place = {each.id: each.rank for each in by_words}
            grouped.sort(key=lambda each: (each.rank, place.get(each.id, ALIKE + 1), each.id))
            by_words = [replace(each, rank=rank) for rank, each in enumerate(grouped, start=1)]
        wanted = set(occupation_keys(name))
        named = frozenset(each.id for each in by_words if wanted & keys.get(each.id, set()))
        made.append(EscoOccupations(tuple(by_words), named))
    return made


def _parts(word: str) -> list[str]:
    """What a name may have that says the word."""
    return [f"%{_SIGNS.sub(r'\\\g<0>', part)}%" for part in sorted({word} | search_words(word))]


async def _having(
    connection: psycopg.AsyncConnection, source: Searched, texts: Collection[str]
) -> list[tuple[str, str, str]]:
    """The names in the source with a word of the texts as a part, each with its entry and release."""
    parts = sorted({f"%{word}%" for text in texts for word in search_words(text)})
    if not parts:
        return []
    async with connection.transaction():
        await connection.execute(NO_JIT)
        cursor = await connection.execute(_HAVING.encode(), {"source": source, "parts": parts}, prepare=False)
        return await cursor.fetchall()
