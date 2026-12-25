"""The alignments a document's concepts export states (plan M3c D3; the graph: app/exports/alignments_rdf.py):
the confirmed ones of the concepts and occupations it names, those of what was merged into a concept among
them (app/db/alignments.py, ``alignments_of``). What nobody decided on yet is counted alone.

Of a target there are its IRI, its system and that system's version: its label and an alignment's rationale
are not read on, so no text of ESCO is in an export. A target the graph cannot hold as an IRI is left out and
logged: written as text it would name nothing.

A concept is the same as one entry of a system at most. Where a merge brought two confirmed exact matches of
one system together, only one of them can hold and nobody has said which: each is stated as a close match, and
counted. The rows stay as they are (plan M3c, C1).

They are read for ``SLICE`` concepts at a time, the event loop turning between, in the caller's snapshot. What
was merged into a concept is read with it, so the exact matches of one concept are always told in one slice.
"""

import asyncio
import logging
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import batched
from uuid import UUID

import psycopg

from app.db.alignments import alignments_of
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED
from app.domain.alignment import System, alignment_iri
from app.sources.mem.iris import storable_iri

SLICE = 500  # concepts, some 20 ms of work at three alignments each
_EXACT = "https://w3id.org/wlo/curriculum/vocab#rel_exactMatch"
_CLOSE = "https://w3id.org/wlo/curriculum/vocab#rel_closeMatch"
# The property the ontology names a relation's short form by; a relation may have none
_SHORTCUTS = """
SELECT iri, properties -> 'https://w3id.org/wlo/curriculum/core#shortcut' -> 0 ->> 'iri'
FROM vocab_concept WHERE iri = ANY(%s)
"""
_IRIS = """
SELECT id, iri FROM concept WHERE id = ANY(%(ids)s)
UNION ALL SELECT id, iri FROM occupation WHERE id = ANY(%(ids)s)
"""
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExportedAlignment:
    """A confirmed alignment of the concept ``source`` to ``target``, the values of lists by their IRIs."""

    iri: str
    source: str
    target: str
    system: System
    version: str
    relation: str
    shortcut: str | None  # the property the relation is said by at the concept itself
    origin: str
    method: str
    review_status: str
    confidence: Decimal | None
    reviewed_by: str | None  # a role


@dataclass(frozen=True)
class ExportedAlignments:
    stated: tuple[ExportedAlignment, ...] = ()
    unreviewed: int = 0  # left out, as nobody decided on them yet
    exact_as_close: int = 0  # of those stated


async def read_alignments(
    connection: psycopg.AsyncConnection, concepts: Mapping[UUID, str], *, for_others: bool
) -> ExportedAlignments:
    """Those of ``concepts``, none of them merged, and occupations, each with its IRI. ``for_others``: without
    what the pages tell the editors alone - who confirmed one, and how many wait."""
    slices = []
    for concepts_read in batched(concepts.items(), SLICE, strict=False):
        slices.append(await _read_slice(connection, dict(concepts_read)))
        await asyncio.sleep(0)
    stated = sorted((row for each in slices for row in each.stated), key=lambda row: row.iri)
    if for_others:  # a role, no wording; the query is the pages', which tell it to the editors
        stated = [replace(row, reviewed_by=None) for row in stated]
    return ExportedAlignments(
        stated=tuple(stated),
        unreviewed=0 if for_others else sum(each.unreviewed for each in slices),
        exact_as_close=sum(each.exact_as_close for each in slices),
    )


async def _read_slice(
    connection: psycopg.AsyncConnection, concepts: Mapping[UUID, str]
) -> ExportedAlignments:
    rows = [row for found in (await alignments_of(connection, concepts)).values() for row in found]
    confirmed = [row for row in rows if row.review_status == CONFIRMED]
    exact = Counter((row.read_at, row.system) for row in confirmed if row.relation == _EXACT)
    cursor = await connection.execute(_SHORTCUTS, ([_CLOSE, *{row.relation for row in confirmed}],))
    shortcuts: dict[str, str | None] = dict(await cursor.fetchall())
    # of the concept each was made of: a merge, or one taken back, gives an alignment no other name
    cursor = await connection.execute(_IRIS, {"ids": list({row.source_id for row in confirmed})})
    made_of: dict[UUID, str] = dict(await cursor.fetchall())
    stated = []
    loosened = 0
    for row in confirmed:
        if not storable_iri(row.target_iri):
            log.warning("the alignment %s is not exported: its target is no IRI", row.id)
            continue
        contested = row.relation == _EXACT and exact[row.read_at, row.system] > 1
        loosened += contested
        relation = _CLOSE if contested else row.relation
        stated.append(
            ExportedAlignment(
                iri=alignment_iri(made_of[row.source_id], row.id), source=concepts[row.read_at],
                target=row.target_iri, system=row.system, version=row.target_version, relation=relation,
                shortcut=shortcuts[relation], origin=row.origin, method=row.method,
                review_status=row.review_status, confidence=row.confidence, reviewed_by=row.reviewed_by_role,
            )
        )  # fmt: skip
    return ExportedAlignments(
        stated=tuple(stated),
        unreviewed=sum(row.review_status == PROPOSED for row in rows),
        exact_as_close=loosened,
    )
