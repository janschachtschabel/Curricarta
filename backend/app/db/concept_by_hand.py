"""A concept a person names for a passage no run found one for (plan M3d A4): the one the label names already,
or else the document's new proposal, linked to the passage at once.

A concept of its own stays the document's until the editors confirm it, and what they rejected is not proposed
again. Where the label names several, the person chooses - among the concepts whose names they are told: that
other texts than theirs, private ones maybe, give the label another meaning is neither said nor to be told
from the answer.

A label that closes with a parenthesis, "Folge (Mathematik)", says label and qualifier: so a person names one
of several, or another thing than all of them.
"""

from uuid import UUID

import psycopg

from app.db.concept_links import Holder, holders_say
from app.db.concept_standing import MANUAL, QUALIFIER_LIMIT, ConceptDecided, named
from app.db.concepts import End, NewConcept, by_label, led_to, lock_concepts, propose_anew
from app.db.decompositions import HUMAN
from app.db.interpretation_review import HolderUnfit, LinkSet, set_link
from app.db.link_choice import Named, named_by
from app.db.nodes import lock_tree
from app.domain.concepts import folded_label, label_key, parted_label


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
    whole, key, _ = named(label, "")
    label, qualifier = parted_label(whole)
    if len(qualifier) > QUALIFIER_LIMIT:
        label, qualifier = whole, ""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        await lock_concepts(connection)
        if holder not in await holders_say(connection, document_id, [holder]):
            # gone with its document, maybe, which then has no proposals either
            raise HolderUnfit(f"the {holder.kind} {holder.id} takes no link")
        meant = await _meant(connection, document_id, key, label_key(label), qualifier)
        if meant.rejected:
            raise ConceptDecided(min(meant.rejected), "rejected")
        if meant.several:
            raise LabelTaken(tuple(sorted(meant.several)))
        if (concept := meant.concept) is None:
            # not by where a merge led the label: that is one of several by now, or was found
            new = NewConcept("content", label, origin=HUMAN, method=MANUAL)
            concept = await propose_anew(connection, document_id, new, qualifier=qualifier)
        return await set_link(connection, document_id, holder, concept, replaces=replaces)


async def _meant(
    connection: psycopg.AsyncConnection, document_id: UUID, whole: str, word: str, qualifier: str
) -> Named:
    """What is called by the key ``whole``, or by the key ``word`` with the ``qualifier``."""
    parted = await _qualified(connection, document_id, word, qualifier) if qualifier else frozenset()
    meant = (await named_by(connection, document_id, [whole], told=bool(parted)))[whole]
    if meant.open and not parted:  # in doubt: by what the document is told alone
        meant = (await named_by(connection, document_id, [whole], told=True))[whole]
    if not parted:
        return meant
    standing = {end.id for end in parted if not end.rejected} | meant.several
    if meant.concept is not None:
        standing.add(meant.concept)
    if len(standing) == 1:
        return Named(standing.pop())
    if standing:
        return Named(several=frozenset(standing))
    return Named(rejected=frozenset(end.id for end in parted) | meant.rejected)


async def _qualified(
    connection: psycopg.AsyncConnection, document_id: UUID, key: str, qualifier: str
) -> frozenset[End]:
    """Where the contents lead that have both, the label of this key and the qualifier: confirmed ones and the
    document's own."""
    rows = (await by_label(connection, document_id, [key], told=True))[key]
    found = [
        row.id
        for row in rows
        if row.concept_class == "content" and row.qualifier and label_key(row.label) == key
        and folded_label(row.qualifier) == folded_label(qualifier)
    ]  # fmt: skip
    return frozenset((await led_to(connection, found)).values())
