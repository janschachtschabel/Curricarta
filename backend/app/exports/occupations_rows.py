"""The occupations a document's concepts export states (plan M3c F2; the graph:
app/exports/occupations_rdf.py): those its specifications were confirmed to train for. What nobody decided on
yet is counted alone.

Of an occupation there are its IRI, the KldB's code and the words the document has for it. What the directory
calls it is not read on: no name of the Bundesagentur's is in an export.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

import psycopg

from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED
from app.db.occupations import occupations_of

_IRIS = "SELECT id, iri FROM specification WHERE document_id = %s AND iri IS NOT NULL"
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class StatedOccupation:
    """An occupation, by its IRI, and the specification that trains for it."""

    specification: str
    iri: str
    code: str
    label: str | None  # the specification's words for it; none where it does not say it


@dataclass(frozen=True)
class ExportedOccupations:
    stated: tuple[StatedOccupation, ...] = ()
    unreviewed: int = 0  # left out, as nobody decided on them yet


async def read_occupations(
    connection: psycopg.AsyncConnection, document_id: UUID
) -> tuple[ExportedOccupations, dict[UUID, str]]:
    """Those of the frozen document, and the IRI of each by its id."""
    cursor = await connection.execute(_IRIS, (document_id,))
    specifications: dict[UUID, str] = dict(await cursor.fetchall())
    links = await occupations_of(connection, document_id)
    stated, iris = [], {}
    for link in links:
        if link.review_status != CONFIRMED or link.iri is None:
            continue
        if (specification := specifications.get(link.specification_id)) is None:
            # frozen before specifications were named (python -m app.db.name_frozen)
            log.warning("the occupation link %s is not exported: its specification has no IRI", link.id)
            continue
        iris[link.occupation_id] = link.iri
        stated.append(StatedOccupation(specification, link.iri, link.kldb_code, link.mention_text))
    unreviewed = sum(link.review_status == PROPOSED for link in links)
    return ExportedOccupations(tuple(stated), unreviewed), iris
