"""Which concept a label finds once the one of the name is called otherwise (plan M3b F1; migration concept).

A concept keeps the label it had, so that a document that says it does not propose the concept anew: as a
hidden one (skos:hiddenLabel), which ``propose`` and ``by_label`` (app/db/concepts.py) follow. A label that
needed a qualifier names several, so it is kept as an ambiguous one, which only the search for candidates
shows. And a former label is one concept's: it goes where another is called so by now, and is ambiguous where
that needs a qualifier (``take_name``).
"""

from uuid import UUID

import psycopg

from app.db.concept_standing import Standing
from app.db.concepts import canonical
from app.db.decompositions import REJECTED

# Who else is called so: by itself, beside its label, or by what was merged into it - by its label alone, for
# the proposal of a homonym with a qualifier stands for no other
_CALLED = """
SELECT id, home_document_id IS NULL AND qualifier <> '' AS qualified
FROM concept WHERE concept_class = %(class)s AND language = %(language)s AND label_key = %(key)s
    AND (home_document_id IS NULL
        OR (merged_into_id IS NOT NULL AND qualifier = '' AND review_status_iri <> %(rejected)s))
UNION
SELECT c.id, false FROM concept_label l JOIN concept c ON c.id = l.concept_id
WHERE l.label_key = %(key)s AND l.language = %(language)s AND l.role IN ('alt', 'hidden')
    AND c.home_document_id IS NULL AND c.concept_class = %(class)s
"""
_CONFIRMED = "SELECT id FROM concept WHERE id = ANY(%s) AND home_document_id IS NULL AND id <> %s"
_OWN_NAME = """
DELETE FROM concept_label WHERE concept_id = %(concept)s AND role IN ('hidden', 'ambiguous')
    AND language = %(language)s AND label_key = %(key)s
"""
_KEEP = """
INSERT INTO concept_label (concept_id, label, language, label_key, role)
SELECT %(concept)s, %(label)s, %(language)s, %(key)s, %(role)s
WHERE NOT EXISTS (
    SELECT FROM concept_label WHERE concept_id = %(concept)s AND language = %(language)s
        AND label_key = %(key)s AND role IN ('alt', 'hidden', 'ambiguous')
)
"""
_FORMERLY = """
SELECT c.id FROM concept_label l JOIN concept c ON c.id = l.concept_id
WHERE l.label_key = %(key)s AND l.language = %(language)s AND l.role = 'hidden'
    AND c.concept_class = %(class)s
"""
# A name with a qualifier is not the label alone: that names two now, for the search to show both
_AMBIGUOUS = """
INSERT INTO concept_label (concept_id, label, language, label_key, role)
SELECT concept_id, label, language, label_key, 'ambiguous' FROM concept_label
WHERE concept_id = ANY(%(losing)s) AND role = 'hidden' AND language = %(language)s AND label_key = %(key)s
ON CONFLICT DO NOTHING
"""
_LOSE = """
DELETE FROM concept_label
WHERE concept_id = ANY(%(losing)s) AND role = 'hidden' AND language = %(language)s AND label_key = %(key)s
"""
# So whoever has it open is told; a merged one stays as it is, as its time is that of its merge
# (app/db/concept_merging.py)
_LOST = """
UPDATE concept SET revision = revision + 1, updated_at = clock_timestamp()
WHERE id = ANY(%s) AND merged_into_id IS NULL
"""


async def keep_former(connection: psycopg.AsyncConnection, row: Standing, key: str) -> None:
    """The label the concept had, ``row``, kept now that its key is ``key``. Not where another confirmed
    concept is called so: that is the one it names; as an ambiguous one where that needs a qualifier."""
    if key == row.label_key:
        return
    named = {"concept": row.id, "class": row.concept_class, "language": row.language}
    await connection.execute(_OWN_NAME, named | {"key": key})
    former = named | {"label": row.label, "key": row.label_key, "rejected": REJECTED}
    several = bool(row.qualifier)
    if not several:
        cursor = await connection.execute(_CALLED, former)
        called = await cursor.fetchall()
        ends = await canonical(connection, [each for each, _ in called])
        cursor = await connection.execute(_CONFIRMED, (list(ends.values()), row.id))
        others = {each for (each,) in await cursor.fetchall()}
        beside = [qualified for each, qualified in called if ends[each] in others]
        if not all(beside):
            return
        several = bool(beside)
    await connection.execute(_KEEP, former | {"role": "ambiguous" if several else "hidden"})


async def take_name(
    connection: psycopg.AsyncConnection, row: Standing, key: str, concept: UUID, *, qualifier: str = ""
) -> None:
    """The label ``key``, of the class and language of ``row``, names the confirmed ``concept`` from now on:
    it is no other's former label any more, or an ambiguous one where ``concept`` has it with a ``qualifier``.
    For good: a merge taken back later does not return it."""
    named = {"class": row.concept_class, "language": row.language, "key": key}
    cursor = await connection.execute(_FORMERLY, named)
    if not (called := [each for (each,) in await cursor.fetchall()]):
        return
    ends = await canonical(connection, [concept, *called])
    if losing := [each for each in called if ends[each] != ends[concept]]:
        if qualifier:
            await connection.execute(_AMBIGUOUS, named | {"losing": losing})
        await connection.execute(_LOSE, named | {"losing": losing})
        await connection.execute(_LOST, (losing,))
