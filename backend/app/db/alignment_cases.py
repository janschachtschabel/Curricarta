"""The cases the look-ups left open that no entry fits (plan M3c D1; migration alignment_lookup): closed by
the editors, so that they leave the list (app/db/alignment_proposals.py) and the model is not asked.
"""

from uuid import UUID

import psycopg

from app.db.alignment_again import alignments_in
from app.db.alignment_source import source_at
from app.db.concept_standing import CONFIRMED
from app.db.concepts import lock_concepts
from app.db.decompositions import PROPOSED
from app.domain.alignment import System

_CLOSE = "UPDATE alignment_lookup SET outcome = 'none' WHERE source_id = %s AND system = %s"


class NoCase(Exception):
    """The concept has no case in the system to close: it was not looked up there, or is to be again, or it
    has a confirmed alignment."""


class ProposalWaiting(Exception):
    """The proposal ``alignment_id`` is still to be judged: it is rejected first."""

    def __init__(self, alignment_id: UUID) -> None:
        super().__init__(f"the alignment {alignment_id} is still proposed")
        self.alignment_id = alignment_id


async def close_case(
    connection: psycopg.AsyncConnection, concept_id: UUID, system: System, *, concept_revision: int, role: str
) -> None:
    """Say that no entry of the system fits the confirmed concept, or the occupation, as it was at
    ``concept_revision``. It holds until the concept is looked up again, with another label or in
    another release: only the outcome of its look-up changes. One closed already stays so.
    The table has no place for the ``role``: the caller's audit entry tells it. NoConcept, StaleConcept,
    ConceptDecided (it is not confirmed, or merged), ProposalWaiting or NoCase, and then nothing is
    changed. Holds ``lock_concepts``, as every decision on an alignment."""
    async with connection.transaction():
        await lock_concepts(connection)
        await source_at(connection, concept_id, concept_revision)
        rows = await alignments_in(connection, concept_id, system)
        for row in rows:
            if row.review_status == PROPOSED:
                raise ProposalWaiting(row.id)
        if any(row.review_status == CONFIRMED for row in rows):
            raise NoCase(f"the concept {concept_id} is aligned to {system}")
        if (await connection.execute(_CLOSE, (concept_id, system))).rowcount == 0:
            raise NoCase(f"the concept {concept_id} was not looked up in {system}")
