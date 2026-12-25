"""What is aligned to authority data (plan M3c C1, F1; migration occupation, alignment_fits): the confirmed
concepts, and the occupations with an IRI, whose link to a document was confirmed. An occupation goes the ways
a concept goes; it has a name and no more: no qualifier, no definition, nothing broader, and it is merged into
nothing.
"""

from dataclasses import dataclass
from typing import Final, Literal, LiteralString
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.concept_standing import StaleConcept, Standing, standing, standing_at
from app.db.concepts import canonical
from app.domain.alignment import System

SourceClass = Literal["content", "competency", "area", "occupation"]
# As the migration's alignment_fits has it
ALIGNED: Final[dict[System, tuple[SourceClass, ...]]] = {
    "wikidata": ("content",), "gnd": ("content",), "esco": ("competency", "occupation"),
}  # fmt: skip
# Stands where the table concept would, for what is read of either
SOURCES: Final[LiteralString] = """(
    SELECT id, revision, concept_class, pref_label, language, qualifier, definition, home_document_id,
        merged_into_id
    FROM concept
    UNION ALL
    SELECT id, revision, 'occupation', name, 'de', '', NULL, NULL, NULL FROM occupation WHERE iri IS NOT NULL
)"""
_OCCUPATION = """
SELECT id, revision, 'occupation' AS concept_class, name AS label, '' AS qualifier
FROM occupation WHERE id = %s AND iri IS NOT NULL
"""


@dataclass(frozen=True)
class AlignedSource:
    """A concept or an occupation as it is called now, at its revision."""

    id: UUID
    revision: int
    concept_class: SourceClass
    label: str
    qualifier: str


async def source_of(connection: psycopg.AsyncConnection, source_id: UUID) -> AlignedSource:
    """What the source of an alignment is shown as: a concept as what it was merged into at last. NoConcept
    where there is none."""
    if (occupation := await _occupation(connection, source_id)) is not None:
        return occupation
    end = (await canonical(connection, [source_id])).get(source_id, source_id)
    return _concept((await standing(connection, [end]))[end])


async def source_at(connection: psycopg.AsyncConnection, source_id: UUID, revision: int) -> AlignedSource:
    """The confirmed concept, merged into none, or the occupation, at that revision; NoConcept, StaleConcept
    or ConceptDecided."""
    if (occupation := await _occupation(connection, source_id)) is not None:
        if occupation.revision != revision:
            raise StaleConcept(source_id, occupation.revision)
        return occupation
    (concept,) = await standing_at(connection, {source_id: revision}, "confirmed")
    return _concept(concept)


async def _occupation(connection: psycopg.AsyncConnection, source_id: UUID) -> AlignedSource | None:
    async with connection.cursor(row_factory=class_row(AlignedSource)) as rows:
        await rows.execute(_OCCUPATION, (source_id,))
        return await rows.fetchone()


def _concept(row: Standing) -> AlignedSource:
    return AlignedSource(row.id, row.revision, row.concept_class, row.label, row.qualifier)
