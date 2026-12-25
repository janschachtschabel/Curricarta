"""The occupation an editor chooses for a specification (plan M3c F2; app/db/occupations.py), of the KldB's
directory: linked and confirmed in one step, as nobody has to agree with their own word.

A choice is made on what was shown of the specification: every link it had, each at its revision. Where one
stands otherwise by now, or there is one more, nothing is written - it may be somebody's decision.
"""

from collections.abc import Mapping
from typing import NamedTuple
from uuid import UUID

import psycopg

from app.db.alignment_review import UnknownTarget
from app.db.concept_standing import CONFIRMED, MANUAL
from app.db.concepts import lock_concepts
from app.db.decompositions import HUMAN, REJECTED
from app.db.interpretation_review import StaleInterpretation
from app.db.nodes import lock_tree
from app.db.occupations import (
    NewOccupationLink,
    add_occupation_link,
    occupation_of,
    occupations_of,
    review_occupation,
)
from app.db.source_queries import SERVICE
from app.domain.concepts import label_key
from app.domain.occupation import OccupationName, mention_of

_TEXTS = "SELECT field_text, title FROM specification WHERE document_id = %s AND id = %s"
# By the key, which has an index: whether the directory has the name for the code, to the letter
_VERSION = """
SELECT r.version FROM authority_source s JOIN authority_release r ON r.id = s.active_release_id
    JOIN authority_label l ON l.release_id = r.id
WHERE s.source = 'kldb' AND l.label_key = %s AND l.entry_id = %s AND l.label = %s LIMIT 1
"""


class NoSpecification(Exception):
    """The document has no such specification (any more)."""


class OccupationChosen(NamedTuple):
    """The link to the occupation, a new one or the one there was, as it stands now."""

    id: UUID
    revision: int
    changed: bool  # not where it was confirmed already and none is replaced


async def choose_occupation(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    specification_id: UUID,
    name: OccupationName,
    *,
    seen: Mapping[UUID, int],
    replaces: UUID | None,
    base: str | None,
) -> OccupationChosen:
    """Link the specification to the occupation of that code and name, confirmed, in place of its link
    ``replaces``, which is rejected; its others stay. ``seen`` are the specification's links as they were
    shown, rejected ones too. A new link is the person's; one there was keeps its origin. Its words are the
    specification's for the name, whatever else it names, none where it does not say it.

    NoSpecification, UnknownTarget - the KldB's active release has no such name, or there is none -,
    StaleInterpretation or NoIriBase, and then nothing is changed. A job's row is locked before, never
    after."""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        await lock_concepts(connection)
        texts = await (await connection.execute(_TEXTS, (document_id, specification_id))).fetchone()
        if texts is None:
            raise NoSpecification(f"no specification {specification_id}")
        there = {
            link.id: link
            for link in await occupations_of(connection, document_id, SERVICE)
            if link.specification_id == specification_id
        }
        now = {link.id: link.revision for link in there.values()}
        named = {*seen, *now, *([] if replaces is None else [replaces])}
        if stale := {row: now.get(row) for row in named if row not in now or seen.get(row) != now[row]}:
            raise StaleInterpretation(stale)
        occupation = await occupation_of(connection, name, await _version(connection, name))
        link = next((each for each in there.values() if each.occupation_id == occupation), None)
        changed = False
        if replaces is not None and (link is None or replaces != link.id):
            changed = there[replaces].review_status != REJECTED
            await review_occupation(
                connection, document_id, replaces, REJECTED, revision=now[replaces], base=base
            )
        if link is None:
            said = (mention_of(text, name) for text in texts if text)
            new = NewOccupationLink(
                specification_id, occupation, next(filter(None, said), None),
                origin=HUMAN, rule_id=None, method=MANUAL, confidence=None, run_id=None,
            )  # fmt: skip
            made, before = await add_occupation_link(connection, document_id, new), 1
        else:
            made, before = link.id, link.revision
        after = await review_occupation(connection, document_id, made, CONFIRMED, revision=before, base=base)
        return OccupationChosen(made, after, changed or after != before)


async def _version(connection: psycopg.AsyncConnection, name: OccupationName) -> str:
    """The release that has the name."""
    try:
        key = label_key(name.name)
    except ValueError:  # signs alone: no name
        raise UnknownTarget from None
    row = await (await connection.execute(_VERSION, (key, name.code, name.name))).fetchone()
    if row is None:
        raise UnknownTarget
    return str(row[0])
