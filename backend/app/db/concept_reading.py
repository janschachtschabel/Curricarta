"""One concept as it is read (plan M3b F2): how it stands, its other names and what is broader than it, as its
editors set them (app/db/concept_editing.py). Who may read it is the caller's to ask: a proposal is its
document's."""

from dataclasses import dataclass
from uuid import UUID

import psycopg

from app.db.concept_editing import ConceptLabel
from app.db.concept_standing import Standing, standing
from app.db.concepts import canonical

_BESIDE = "SELECT iri, origin_iri FROM concept WHERE id = %s"
_LABELS = """
SELECT label, role, language FROM concept_label WHERE concept_id = %s
ORDER BY role, language, label COLLATE "C"
"""
_BROADER = """
SELECT b.broader_id FROM concept_broader b JOIN concept c ON c.id = b.broader_id WHERE b.concept_id = %s
ORDER BY c.pref_label COLLATE "C", c.id
"""


@dataclass(frozen=True)
class ConceptRead:
    """``broader`` are the concepts named as such themselves, merged since or not, those of other documents
    among them; ``merged_into`` and ``content`` what stands for the one merged and for a competency's content
    now."""

    row: Standing
    iri: str | None
    origin: str
    labels: tuple[ConceptLabel, ...]
    broader: tuple[Standing, ...]
    merged_into: Standing | None
    content: Standing | None


async def read_concept(connection: psycopg.AsyncConnection, concept_id: UUID) -> ConceptRead:
    """NoConcept where there is none."""
    row = (await standing(connection, [concept_id]))[concept_id]
    cursor = await connection.execute(_BESIDE, (concept_id,))
    beside = await cursor.fetchone()
    assert beside is not None  # noqa: S101 - it stands, in the caller's transaction
    cursor = await connection.execute(_LABELS, (concept_id,))
    names = tuple(ConceptLabel(*name) for name in await cursor.fetchall())
    cursor = await connection.execute(_BROADER, (concept_id,))
    broader = [each for (each,) in await cursor.fetchall()]
    named = {each for each in (row.merged_into_id, row.content_concept_id) if each is not None}
    ends = await canonical(connection, named)
    told = await standing(connection, [*broader, *ends.values()])
    return ConceptRead(
        row=row,
        iri=beside[0],
        origin=beside[1],
        labels=names,
        broader=tuple(told[each] for each in broader),
        merged_into=None if row.merged_into_id is None else told[ends[row.merged_into_id]],
        content=None if row.content_concept_id is None else told[ends[row.content_concept_id]],
    )
