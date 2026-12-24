"""What a person's decision on an alignment makes due to be looked up again (plan M3c D1; migration
alignment_lookup): a system whose entry was let go, as beside one confirmed as the concept itself - exact or
close - the rules propose nothing; and the GND where the Wikidata items it goes by are others.
"""

from collections.abc import Collection
from typing import Final
from uuid import UUID

import psycopg

from app.db.alignments import AlignmentRow, alignments_of
from app.db.anchors import CV
from app.db.concept_standing import CONFIRMED, Standing
from app.db.decompositions import PROPOSED, REJECTED
from app.db.link_choice import RULE
from app.domain.alignment import PROPOSED_RELATION, System, source_hash

EXACT: Final = CV + "rel_exactMatch"
_SAME_THING: Final = (EXACT, PROPOSED_RELATION)  # the entry is the concept itself
_GROUP = """
WITH RECURSIVE same (id) AS (
    SELECT %s::uuid UNION SELECT c.id FROM concept c JOIN same ON c.merged_into_id = same.id
)
SELECT id FROM same
"""
_DUE = "DELETE FROM alignment_lookup WHERE source_id = ANY(%s) AND system = %s"
# What the rules found in the GND by another item, or by none, and nobody has seen
_GND_PROPOSED = """
DELETE FROM alignment WHERE source_id = ANY(%s) AND system = 'gnd' AND origin_iri = %s AND revision = 1
    AND review_status_iri = %s
"""


async def alignments_in(
    connection: psycopg.AsyncConnection, concept_id: UUID, system: System
) -> list[AlignmentRow]:
    """The concept's alignments in the system as the editors see them."""
    rows = (await alignments_of(connection, [concept_id]))[concept_id]
    return [row for row in rows if row.system == system]


async def look_up_again(
    connection: psycopg.AsyncConnection, concept: Standing, system: System, before: Collection[AlignmentRow]
) -> None:
    """Have the system looked up again where an entry ``before`` was the concept and is no more, and the GND
    where the concept's items are others. The caller has held ``lock_concepts`` since it read those."""
    now = await alignments_in(connection, concept.id, system)
    cursor = await connection.execute(_GROUP, (concept.id,))
    group = [each for (each,) in await cursor.fetchall()]
    if _confirmed(before) - _confirmed(now):
        await connection.execute(_DUE, (group, system))
    if system == "wikidata" and _items(concept, before) != _items(concept, now):
        # At the join: gnd_due_again of app/db/alignment_lookup.py in place of these two
        await connection.execute(_DUE, (group, "gnd"))
        await connection.execute(_GND_PROPOSED, (group, RULE, PROPOSED))


def _confirmed(rows: Collection[AlignmentRow]) -> set[str]:
    """The entries that are the concept itself, as a person has it."""
    return {
        row.target_iri for row in rows if row.review_status == CONFIRMED and row.relation in _SAME_THING
    }  # fmt: skip


def _items(concept: Standing, rows: Collection[AlignmentRow]) -> tuple[set[str], set[str]]:
    """What the GND goes by (app/pipeline/n2_rules.py, decide_record): the items that are the concept itself,
    confirmed, or where none is, proposed for the present label, and those refused."""
    present = source_hash(concept.label, concept.qualifier)
    proposed = {
        row.target_iri for row in rows
        if row.review_status == PROPOSED and row.relation in _SAME_THING and row.source_hash == present
    }  # fmt: skip
    return _confirmed(rows) or proposed, {row.target_iri for row in rows if row.review_status == REJECTED}
