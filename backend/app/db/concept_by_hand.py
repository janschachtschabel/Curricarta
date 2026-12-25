"""A concept a person names for a passage no run found one for (plan M3d A4): the one the label names already,
or else the document's new proposal, linked to the passage at once.

A concept of its own stays the document's until the editors confirm it, and what they rejected is not proposed
again. Where the label names several, the person chooses - among the concepts whose names they are told: that
other texts than theirs, private ones maybe, give the label another meaning is neither said nor to be told
from the answer.
"""

from uuid import UUID

import psycopg

from app.db.concept_links import Holder, holders_say
from app.db.concept_standing import MANUAL, ConceptDecided, named
from app.db.concepts import NewConcept, lock_concepts, propose
from app.db.decompositions import HUMAN
from app.db.interpretation_review import HolderUnfit, LinkSet, set_link
from app.db.link_choice import named_by
from app.db.nodes import lock_tree


class LabelTaken(Exception):
    """The label does not name one concept beyond doubt: ``concepts`` go by it - a single one where that needs
    a qualifier, or something the editors rejected went by the label too. Each may be linked instead."""

    def __init__(self, concepts: tuple[UUID, ...]) -> None:
        super().__init__(f"{len(concepts)} concepts go by the label")
        self.concepts = concepts


async def link_by_label(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    holder: Holder,
    label: str,
    *,
    replaces: tuple[UUID, int] | None,
) -> LinkSet:
    """Link the holder to the content ``label`` names, proposed in the document where there is none, as
    ``set_link`` does, in place of ``replaces``. Asked for again it finds the concept it made, and the link.
    FieldError for a label none may have, LabelTaken, ConceptDecided where the editors rejected what it names,
    or a refusal of ``set_link``, and then nothing is changed, nor is a concept proposed."""
    label, key, _ = named(label, "")
    async with connection.transaction():
        await lock_tree(connection, document_id)
        await lock_concepts(connection)
        if holder not in await holders_say(connection, document_id, [holder]):
            # gone with its document, maybe, which then has no proposals either
            raise HolderUnfit(f"the {holder.kind} {holder.id} takes no link")
        meant = (await named_by(connection, document_id, [key]))[key]
        if meant.open:  # in doubt: by what the document is told alone
            meant = (await named_by(connection, document_id, [key], told=True))[key]
        if meant.rejected:
            raise ConceptDecided(min(meant.rejected), "rejected")
        if meant.several:
            raise LabelTaken(tuple(sorted(meant.several)))
        if (concept := meant.concept) is None:
            new = NewConcept("content", label, origin=HUMAN, method=MANUAL)
            concept = await propose(connection, document_id, new)
        return await set_link(connection, document_id, holder, concept, replaces=replaces)
