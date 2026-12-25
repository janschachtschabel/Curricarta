"""The occupations a document's concepts export states (plan M3c F2; the graph:
app/exports/occupations_rdf.py): those its specifications were confirmed to train for. What nobody decided on
yet is counted alone.

Of an occupation there are its IRI, the KldB's code and the words the document has for it. What the directory
calls it is not read on: no name of the Bundesagentur's is in an export.
"""

import logging
from dataclasses import dataclass, replace
from uuid import UUID

import psycopg

from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED
from app.db.occupations import occupations_of
from app.db.source_queries import Reader
from app.domain.occupation import still_said

_SPECIFICATIONS = (
    "SELECT id, iri, field_text, title FROM specification WHERE document_id = %s AND iri IS NOT NULL"
)
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class StatedOccupation:
    """An occupation, by its IRI, and the specification that trains for it."""

    specification: str
    iri: str
    code: str
    # the document's words for it, one of them where its specifications say it differently: the first by their
    # keys; none where none says it (any more)
    label: str | None


@dataclass(frozen=True)
class ExportedOccupations:
    stated: tuple[StatedOccupation, ...] = ()
    unreviewed: int = 0  # left out, as nobody decided on them yet


async def read_occupations(
    connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader
) -> tuple[ExportedOccupations, dict[UUID, str]]:
    """Those of the frozen document as ``reader`` is told them, and the IRI of each by its id."""
    cursor = await connection.execute(_SPECIFICATIONS, (document_id,))
    specifications = {row: (iri, texts) for row, iri, *texts in await cursor.fetchall()}
    links = await occupations_of(connection, document_id, reader)
    stated, iris, labels = [], {}, {}
    for link in links:
        if link.review_status != CONFIRMED or link.iri is None:
            continue
        if link.specification_id not in specifications:
            # frozen before specifications were named (python -m app.db.name_frozen)
            log.warning("the occupation link %s is not exported: its specification has no IRI", link.id)
            continue
        iris[link.occupation_id] = link.iri
        specification, texts = specifications[link.specification_id]
        words = link.mention_text
        if link.iri not in labels and words and still_said(words, filter(None, texts)):
            labels[link.iri] = words
        stated.append(StatedOccupation(specification, link.iri, link.kldb_code, None))
    unreviewed = sum(link.review_status == PROPOSED for link in links)
    named = tuple(replace(each, label=labels.get(each.iri)) for each in stated)
    return ExportedOccupations(named, unreviewed), iris
