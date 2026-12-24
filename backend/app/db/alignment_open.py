"""The cases the rules left open for the model to choose in (plan M3c C4; migration alignment,
alignment_lookup): what is to be asked (``open_cases``; how many, ``count_open``), and that it was
(``note_asked``).

A case is asked once by a model and a version of the question: a new release alone asks nothing again
(app/db/alignment_lookup.py, ``note_lookups``), another label does, once the rules have looked that up."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Final, LiteralString
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.alignment_lookup import NAMES, SOURCE_HASH, DueSource
from app.db.alignment_source import SOURCES
from app.db.alignments import SETTLED, AlignmentRow, alignments_of
from app.db.concept_standing import CONFIRMED
from app.db.decompose_notes import Asker
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.domain.alignment import System

# Of what is broader the confirmed ones alone, as a proposal's label is its document's; followed to what it
# was merged into, and of several the first by its label, in an order no server's locale changes
_OPEN: Final[LiteralString] = f"""
SELECT {NAMES}, c.definition, (
    WITH RECURSIVE above (id) AS (
        SELECT broader_id FROM concept_broader WHERE concept_id = c.id
        UNION
        SELECT b.merged_into_id FROM above a JOIN concept b ON b.id = a.id WHERE b.merged_into_id IS NOT NULL
    )
    SELECT b.pref_label FROM above a JOIN concept b ON b.id = a.id
    WHERE b.home_document_id IS NULL AND b.merged_into_id IS NULL AND b.id <> c.id
    ORDER BY b.pref_label COLLATE "C", b.id LIMIT 1
) AS broader
FROM alignment_lookup k JOIN {SOURCES} c ON c.id = k.source_id
WHERE k.system = %(system)s AND k.outcome = 'open' AND k.source_hash = {SOURCE_HASH}
    AND (k.asked_model IS DISTINCT FROM %(model)s OR k.asked_prompt IS DISTINCT FROM %(prompt)s)
    AND c.home_document_id IS NULL AND c.merged_into_id IS NULL AND c.language = 'de'
    AND (%(ids)s::uuid[] IS NULL OR c.id = ANY(%(ids)s))
    AND NOT {SETTLED}
"""  # noqa: S608 - fixed parts
# The planner takes the walk through the merges of each concept for costly and compiles it, which takes longer
# than the walk
_NO_JIT: Final = "SET LOCAL jit = off"
_CASES: Final[LiteralString] = f"{_OPEN} ORDER BY c.id"
_COUNT: Final[LiteralString] = f"SELECT count(*) FROM ({_OPEN}) AS open"  # noqa: S608 - fixed parts
_ANY: Final[LiteralString] = f"SELECT EXISTS ({_OPEN})"
_ASKED = """
UPDATE alignment_lookup k SET asked_model = %(model)s, asked_prompt = %(prompt)s
FROM unnest(%(sources)s::uuid[], %(hashes)s::text[]) AS asked (source_id, source_hash)
WHERE k.system = %(system)s AND k.source_id = asked.source_id AND k.source_hash = asked.source_hash
"""
_ANSWERED = """
SELECT EXISTS (SELECT FROM alignment_lookup WHERE asked_model = %(model)s AND asked_prompt = %(prompt)s)
"""


@dataclass(frozen=True)
class OpenCase:
    """A concept, or an occupation, with candidates in ``system`` of which no rule could tell which is meant.
    ``standing`` are its alignments there, with those of what was merged into it, none of them confirmed."""

    system: System
    source: DueSource
    definition: str | None
    broader: str | None
    standing: tuple[AlignmentRow, ...]

    @property
    def refused(self) -> frozenset[str]:
        """The IRIs of the entries a person rejected."""
        return frozenset(row.target_iri for row in self.standing if row.review_status == REJECTED)


async def open_cases(
    connection: psycopg.AsyncConnection, system: System, asker: Asker, ids: Collection[UUID] | None = None
) -> list[OpenCase]:
    """The cases of ``system`` that ``asker`` was not asked about, of the concepts ``ids`` or of all, by the
    concepts' ids: looked up under the label the concept has, not closed by an editor, and without any entry
    confirmed. Under ``lock_concepts`` it stays so."""
    async with connection.transaction(), connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_NO_JIT)
        await rows.execute(_CASES, _values(system, asker, ids))
        found = await rows.fetchall()
    standing = await alignments_of(connection, [row["id"] for row in found])
    cases = []
    for row in found:
        definition, broader = row.pop("definition"), row.pop("broader")
        source = DueSource(**row | {"alternatives": tuple(row["alternatives"])})
        there = tuple(each for each in standing[source.id] if each.system == system)
        cases.append(OpenCase(system, source, definition, broader, there))
    return cases


async def count_open(connection: psycopg.AsyncConnection, system: System, asker: Asker) -> int:
    """How many ``open_cases`` there are, counted in the database."""
    return int(await _said(connection, _COUNT, system, asker))


async def any_open(connection: psycopg.AsyncConnection, system: System, asker: Asker) -> bool:
    """Whether there is any of ``open_cases``."""
    return bool(await _said(connection, _ANY, system, asker))


async def _said(
    connection: psycopg.AsyncConnection, query: LiteralString, system: System, asker: Asker
) -> int | bool:
    async with connection.transaction():
        await connection.execute(_NO_JIT)
        cursor = await connection.execute(query, _values(system, asker))
        found = await cursor.fetchone()
    assert found is not None  # noqa: S101 - an aggregate always has its row
    return found[0]  # type: ignore[no-any-return]


def _values(system: System, asker: Asker, ids: Collection[UUID] | None = None) -> dict[str, Any]:
    return {
        "system": system, "model": asker.model, "prompt": asker.prompt_version,
        "ids": None if ids is None else list(ids),
        "human": HUMAN, "proposed": PROPOSED, "confirmed": CONFIRMED,
    }  # fmt: skip


async def note_asked(
    connection: psycopg.AsyncConnection, system: System, asker: Asker, sources: Collection[DueSource]
) -> None:
    """Note that ``asker`` was asked about each source under the label it has here: not again."""
    values = {
        "system": system, "model": asker.model, "prompt": asker.prompt_version,
        "sources": [source.id for source in sources], "hashes": [source.source_hash for source in sources],
    }  # fmt: skip
    await connection.execute(_ASKED, values)


async def was_answered(connection: psycopg.AsyncConnection, asker: Asker) -> bool:
    """Whether ``asker`` ever answered in form: only then is anything noted as asked."""
    cursor = await connection.execute(_ANSWERED, {"model": asker.model, "prompt": asker.prompt_version})
    found = await cursor.fetchone()
    return bool(found and found[0])
