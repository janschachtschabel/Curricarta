"""Which confirmed concepts are due to be looked up in a system (plan M3c C2; migration alignment,
alignment_lookup): those never looked up there, and those whose label, qualifier or release is another since.
"""

from dataclasses import dataclass, replace
from typing import Final, LiteralString
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.concepts import ConceptClass
from app.domain.alignment import System

# app/domain/alignment.py, source_hash, of the concept c
SOURCE_HASH: Final[LiteralString] = r"""encode(sha256(
    convert_to(c.pref_label, 'UTF8') || '\x00'::bytea || convert_to(c.qualifier, 'UTF8')), 'hex')"""
# As the migration's alignment_fits has it
_ALIGNED: Final[dict[System, ConceptClass]] = {
    "wikidata": "content", "gnd": "content", "esco": "competency",
}  # fmt: skip
# The entries' names are German: another language's word of the same letters, a label or an alternative, would
# name another thing
_DUE = f"""
SELECT c.id, c.concept_class, c.pref_label AS label, c.qualifier, ARRAY(
    SELECT l.label FROM concept_label l WHERE l.concept_id = c.id AND l.role = 'alt' AND l.language = 'de'
    ORDER BY l.label COLLATE "C"
) AS alternatives, {SOURCE_HASH} AS source_hash
FROM concept c
WHERE c.home_document_id IS NULL AND c.merged_into_id IS NULL AND c.concept_class = %(class)s
    AND c.language = 'de'
    AND (%(after)s::uuid IS NULL OR c.id > %(after)s)
    AND NOT EXISTS (
        SELECT FROM alignment_lookup k WHERE k.source_id = c.id AND k.system = %(system)s
            AND k.release_id = %(release)s AND k.source_hash = {SOURCE_HASH}
    )
ORDER BY c.id LIMIT %(limit)s
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class DueSource:
    """A concept to look up: ``alternatives`` are its other German names, ``source_hash`` is of its label and
    qualifier as they are here."""

    id: UUID
    concept_class: str
    label: str
    qualifier: str
    alternatives: tuple[str, ...]
    source_hash: str


async def due_sources(
    connection: psycopg.AsyncConnection, system: System, release_id: UUID, *, after: UUID | None, limit: int
) -> list[DueSource]:
    """The first ``limit`` concepts past the id ``after`` that are due in ``system``, whose active release is
    ``release_id``: confirmed, not merged, of the class the system is for and with a German label.
    An alternative added makes none due again: the hash is of label and qualifier alone."""
    values = {
        "class": _ALIGNED[system], "system": system, "release": release_id, "after": after, "limit": limit,
    }  # fmt: skip
    async with connection.cursor(row_factory=class_row(DueSource)) as rows:
        await rows.execute(_DUE, values)
        return [replace(row, alternatives=tuple(row.alternatives)) for row in await rows.fetchall()]
