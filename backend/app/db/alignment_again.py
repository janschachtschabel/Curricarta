"""What a person's decision on an alignment makes due to be looked up again (plan M3c D1; migration
alignment_lookup): a system whose entry was let go, as beside one confirmed as the concept itself - exact or
close - the rules propose nothing; one where such an entry came to stand beside proposals nobody has seen,
which the rules then take away; and the GND where the Wikidata items it goes by are others. Which items those
are is said here for the job of the rules, too (``items_of``; app/pipeline/alignment.py).
"""

from collections.abc import Collection
from typing import Final
from uuid import UUID

import psycopg

from app.db.alignment_lookup import gnd_due_again
from app.db.alignment_source import AlignedSource
from app.db.alignments import AlignmentRow, alignments_of
from app.db.anchors import CV
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.domain.alignment import PROPOSED_RELATION, System, source_hash, target_iri

EXACT: Final = CV + "rel_exactMatch"
# The entry is the concept itself: the record of a broader or related item is of another thing
_SAME_THING: Final = (EXACT, PROPOSED_RELATION)
_GROUP = """
WITH RECURSIVE same (id) AS (
    SELECT %s::uuid UNION SELECT c.id FROM concept c JOIN same ON c.merged_into_id = same.id
)
SELECT id FROM same
"""
_DUE = "DELETE FROM alignment_lookup WHERE source_id = ANY(%s) AND system = %s"


async def alignments_in(
    connection: psycopg.AsyncConnection, concept_id: UUID, system: System
) -> list[AlignmentRow]:
    """The concept's alignments in the system as the editors see them."""
    rows = (await alignments_of(connection, [concept_id]))[concept_id]
    return [row for row in rows if row.system == system]


async def look_up_again(
    connection: psycopg.AsyncConnection,
    concept: AlignedSource,
    system: System,
    before: Collection[AlignmentRow],
) -> None:
    """Have the system looked up again where an entry ``before`` was the concept and is no more, or where one
    is now that was not and made a proposal pointless; and the GND where the concept's items are others. What
    is pointless goes with that look-up, not here: whoever chose may be about to reject it. The caller has
    held ``lock_concepts`` since it read those ``before``."""
    now = await alignments_in(connection, concept.id, system)
    cursor = await connection.execute(_GROUP, (concept.id,))
    group = [each for (each,) in await cursor.fetchall()]
    held, held_before = ({row.target_iri for row in rows if is_same_thing(row)} for rows in (now, before))
    if held_before - held or (held - held_before and any(_unseen(row) for row in now)):
        await connection.execute(_DUE, (group, system))
    if system != "wikidata":
        return
    present = source_hash(concept.label, concept.qualifier)
    (items, refused), (items_now, refused_now) = items_of(before, present), items_of(now, present)
    # which they are, not whether confirmed: the record of an item confirmed as it was proposed is the same
    if (items.keys(), refused) != (items_now.keys(), refused_now):
        await gnd_due_again(connection, group)  # what the rules proposed of a merged one, too


def _unseen(row: AlignmentRow) -> bool:
    """Whether rule or model proposed it and nobody has seen it: what ``drop_settled`` takes away."""
    return row.revision == 1 and row.review_status == PROPOSED and row.origin != HUMAN


def is_same_thing(row: AlignmentRow) -> bool:
    """Whether a person confirmed that the entry is the concept itself."""
    return row.review_status == CONFIRMED and row.relation in _SAME_THING


def items_of(rows: Collection[AlignmentRow], present: str) -> tuple[dict[str, bool], set[str]]:
    """What the GND goes by (app/pipeline/n2_rules.py, ``decide_record``) of a concept's alignments ``rows``:
    the Wikidata items that are the concept itself, by QID, each with whether that is confirmed - and only
    where none is, those proposed for the label and qualifier of the hash ``present`` -, and those refused."""
    confirmed, proposed, refused = set(), set(), set()
    for row in rows:
        if row.system != "wikidata":
            continue
        qid = row.target_iri.removeprefix(target_iri("wikidata", ""))
        if row.review_status == REJECTED:
            refused.add(qid)
        elif is_same_thing(row):
            confirmed.add(qid)
        elif (row.review_status, row.source_hash) == (PROPOSED, present) and row.relation in _SAME_THING:
            proposed.add(qid)
    return dict.fromkeys(confirmed, True) or dict.fromkeys(proposed, False), refused
