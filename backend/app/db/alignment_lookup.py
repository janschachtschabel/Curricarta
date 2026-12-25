"""Which confirmed concepts and occupations (app/db/alignment_source.py) are due to be looked up in a system
(plan M3c C2, C3, F1; migration alignment, alignment_lookup): those never looked up there, and those whose
label, qualifier or release is another since.
What a look-up came to is noted (``note_lookups``), also that it found nothing, and the GND's is taken back
where what it went by is another (``gnd_due_again``).
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, Literal, LiteralString
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.alignment_source import ALIGNED, SOURCES
from app.db.alignments import SAME, drop_unwanted
from app.db.decompositions import HUMAN, PROPOSED
from app.domain.alignment import System

Outcome = Literal["linked", "open", "none"]

# app/domain/alignment.py, source_hash, of the concept c
SOURCE_HASH: Final[LiteralString] = r"""encode(sha256(
    convert_to(c.pref_label, 'UTF8') || '\x00'::bytea || convert_to(c.qualifier, 'UTF8')), 'hex')"""
# A DueSource of the concept c. The entries' names are German: another language's word of the same letters, a
# label or an alternative, would name another thing
NAMES: Final[LiteralString] = f"""c.id, c.concept_class, c.pref_label AS label, c.qualifier, ARRAY(
    SELECT l.label FROM concept_label l WHERE l.concept_id = c.id AND l.role = 'alt' AND l.language = 'de'
    ORDER BY l.label COLLATE "C"
) AS alternatives, {SOURCE_HASH} AS source_hash"""  # noqa: S608 - fixed parts
_DUE: Final[LiteralString] = f"""
SELECT {NAMES}
FROM {SOURCES} c
WHERE c.home_document_id IS NULL AND c.merged_into_id IS NULL AND c.concept_class = ANY(%(classes)s)
    AND c.language = 'de'
    AND NOT EXISTS (
        SELECT FROM alignment_lookup k WHERE k.source_id = c.id AND k.system = %(system)s
            AND k.release_id = %(release)s AND k.source_hash = {SOURCE_HASH}
    )
"""  # noqa: S608 - fixed parts
_PAGE = f"{_DUE} AND (%(after)s::uuid IS NULL OR c.id > %(after)s) ORDER BY c.id LIMIT %(limit)s"
_STILL = f"{_DUE} AND c.id = ANY(%(ids)s)"
_COUNT = f"SELECT count(*) FROM ({_DUE}) AS due"  # noqa: S608 - fixed parts
# What the model was asked stays noted while the label is the same: a new release alone asks, and pays for,
# nothing again
_NOTE = """
INSERT INTO alignment_lookup AS k (source_id, system, source_hash, release_id, outcome)
SELECT source_id, %(system)s, source_hash, %(release)s, outcome
FROM unnest(%(sources)s::uuid[], %(hashes)s::text[], %(outcomes)s::text[])
    AS looked (source_id, source_hash, outcome)
ON CONFLICT (source_id, system) DO UPDATE SET source_hash = EXCLUDED.source_hash,
    release_id = EXCLUDED.release_id, outcome = EXCLUDED.outcome,
    asked_model = CASE WHEN k.source_hash = EXCLUDED.source_hash THEN k.asked_model END,
    asked_prompt = CASE WHEN k.source_hash = EXCLUDED.source_hash THEN k.asked_prompt END
"""
_OUTCOMES = "SELECT source_id, outcome FROM alignment_lookup WHERE system = %s AND source_id = ANY(%s)"
_GND_DUE = "DELETE FROM alignment_lookup WHERE system = 'gnd' AND source_id = ANY(%s)"
# Another's look-up goes with its proposal: it is offered that again once the merge is taken back
_DROP_SETTLED = f"""
{SAME}, gone AS (
    DELETE FROM alignment a USING same
    WHERE a.source_id = same.id AND a.system = %(system)s AND a.revision = 1
        AND a.review_status_iri = %(proposed)s AND a.origin_iri <> %(human)s
    RETURNING a.source_id
)
DELETE FROM alignment_lookup k USING gone
WHERE k.source_id = gone.source_id AND k.system = %(system)s AND k.source_id <> ALL(%(sources)s::uuid[])
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class DueSource:
    """A concept or an occupation to look up: ``alternatives`` are its other German names, ``source_hash`` is
    of its label and qualifier as they are here."""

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
    ``release_id``: confirmed, not merged, of a class the system is for and with a German label.
    An alternative added makes none due again: the hash is of label and qualifier alone."""
    values = {
        "classes": list(ALIGNED[system]), "system": system, "release": release_id, "after": after,
        "limit": limit,
    }  # fmt: skip
    return await _sources(connection, _PAGE, values)


async def still_due(
    connection: psycopg.AsyncConnection, system: System, release_id: UUID, ids: Collection[UUID]
) -> set[DueSource]:
    """Those of ``ids`` that are due as ``due_sources`` says, as they are now: one read before that is not
    among them was renamed, merged or given another alternative since. Under ``lock_concepts`` it stays so."""
    values = {
        "classes": list(ALIGNED[system]), "system": system, "release": release_id, "ids": list(ids),
    }  # fmt: skip
    return set(await _sources(connection, _STILL, values))


async def count_due(connection: psycopg.AsyncConnection, system: System, release_id: UUID) -> int:
    """How many concepts ``due_sources`` has in all."""
    values = {"classes": list(ALIGNED[system]), "system": system, "release": release_id}
    found = await (await connection.execute(_COUNT, values)).fetchone()
    assert found is not None  # noqa: S101 - an aggregate always has its row
    return int(found[0])


async def note_lookups(
    connection: psycopg.AsyncConnection, system: System, release_id: UUID,
    looked: Sequence[tuple[DueSource, Outcome]],
) -> None:  # fmt: skip
    """Note what each source's look-up in the release came to: it is due no more until its label or the
    release is another. The release is the one that was active *before* the entries were searched: where
    another took its place in between, the source is due again, and never passed by."""
    values = {
        "system": system, "release": release_id, "sources": [source.id for source, _ in looked],
        "hashes": [source.source_hash for source, _ in looked], "outcomes": [each for _, each in looked],
    }  # fmt: skip
    await connection.execute(_NOTE, values)


async def outcomes_of(
    connection: psycopg.AsyncConnection, system: System, ids: Collection[UUID]
) -> dict[UUID, Outcome]:
    """What the last look-up of each of ``ids`` in ``system`` came to; one never looked up is left out."""
    return dict(await (await connection.execute(_OUTCOMES, (system, list(ids)))).fetchall())


async def gnd_due_again(connection: psycopg.AsyncConnection, source_ids: Collection[UUID]) -> None:
    """Have the GND looked up again for each source, as its Wikidata item or outcome is another: the record
    follows them (app/pipeline/n2_rules.py, ``decide_record``). What a rule proposed of the GND and nobody has
    seen goes with it; what a person decided on stays. A merged concept is looked up no more: name the one it
    leads to (``canonical``). The caller holds ``lock_concepts``."""
    await connection.execute(_GND_DUE, (list(source_ids),))
    await drop_unwanted(connection, "gnd", dict.fromkeys(source_ids))


async def drop_settled(
    connection: psycopg.AsyncConnection, system: System, source_ids: Collection[UUID]
) -> None:
    """Take away what rule or model proposed in ``system`` for each source, or for what was merged into it,
    and nobody has seen: an entry is confirmed as the concept itself, and beside that none is proposed. The
    caller holds ``lock_concepts``."""
    values = {"system": system, "sources": list(source_ids), "human": HUMAN, "proposed": PROPOSED}
    await connection.execute(_DROP_SETTLED, values)


async def _sources(
    connection: psycopg.AsyncConnection, query: LiteralString, values: Mapping[str, object]
) -> list[DueSource]:
    async with connection.cursor(row_factory=class_row(DueSource)) as rows:
        await rows.execute(query, values)
        return [replace(row, alternatives=tuple(row.alternatives)) for row in await rows.fetchall()]
