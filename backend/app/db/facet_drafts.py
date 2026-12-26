"""What is put right on a frozen document holds for its next revision too (plan M4): a fact set by hand there,
or given back to the rules, goes into the open draft of its IRI as well, at the specification of the same key.
A copy takes along what was set by hand until then (app/db/draft_copy.py); without this a curriculum corrected
after that would be counted wrong again once the copy is published.

A fact the draft was given by hand otherwise stays: it is its editors' word for the next revision. One it has
by hand just as the frozen document had it was taken along, and follows. Nothing goes from a draft into what
is frozen.

Two trees are locked then, a copy before what it copies, as app/db/interpretation_copy.py does. Which draft
there is may have changed before the frozen document's lock is had: then both are let go and it begins again.
The copying waits for the lock of what it copies, so no fact falls between the two.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg

from app.db.facets import Facet, reckoned, set_facets
from app.db.nodes import lock_tree
from app.domain.facets import Hand

_DRAFT = """
SELECT draft.id FROM document own JOIN document draft ON draft.iri = own.iri AND draft.frozen_at IS NULL
WHERE own.id = %s AND own.frozen_at IS NOT NULL
"""
_SAME_KEY = """
SELECT there.id FROM specification own JOIN specification there ON there.key = own.key
WHERE own.id = %s AND there.document_id = %s
"""


@dataclass(frozen=True)
class Followed:
    """What the open draft took over."""

    document_id: UUID
    facet: Facet
    facts: tuple[str, ...]  # of ``Hand``


@dataclass(frozen=True)
class SetFacets:
    facet: Facet
    changed: bool  # what is set by hand
    draft: Followed | None


async def set_with_draft(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    specification_id: UUID,
    revision: int | None,
    given: Mapping[str, Any],
) -> SetFacets | None:
    """``set_facets``, within the caller's transaction, under the locks this takes, and the same in the open
    draft of a frozen document."""
    draft = await _lock(connection, document_id)
    before = await _of(connection, document_id, specification_id)
    found = await set_facets(connection, document_id, specification_id, revision, given)
    if found is None or before is None:
        return None
    facet, changed = found
    followed = None
    if changed and draft is not None:
        followed = await _follow(connection, draft, specification_id, before.hand, given)
    return SetFacets(facet, changed, followed)


async def _lock(connection: psycopg.AsyncConnection, document_id: UUID) -> UUID | None:
    """Hold the document's tree, and before it that of the open draft of its IRI, where it is frozen and has
    one: its id."""
    while True:
        draft = await _draft_of(connection, document_id)
        async with connection.transaction() as held:
            for each in (draft, document_id):
                if each is not None:
                    await lock_tree(connection, each)
            if await _draft_of(connection, document_id) == draft:
                return draft
            raise psycopg.Rollback(held)  # which lets go of both


async def _draft_of(connection: psycopg.AsyncConnection, document_id: UUID) -> UUID | None:
    found = await (await connection.execute(_DRAFT, (document_id,))).fetchone()
    return None if found is None else found[0]


async def _follow(
    connection: psycopg.AsyncConnection,
    draft: UUID,
    specification_id: UUID,
    before: Hand,
    given: Mapping[str, Any],
) -> Followed | None:
    """The facts ``given`` in the draft too, but for those a hand set there to another than ``before``, what
    was set by hand of the frozen specification until now; None where that changes nothing."""
    same = await (await connection.execute(_SAME_KEY, (specification_id, draft))).fetchone()
    there = None if same is None else await _of(connection, draft, same[0])
    if there is None:
        return None
    follow = {
        fact: value
        for fact, value in given.items()
        if getattr(there.hand, fact) in (None, getattr(before, fact)) and getattr(there.hand, fact) != value
    }
    if not follow:
        return None
    found = await set_facets(connection, draft, there.specification_id, there.revision, follow)
    assert found is not None  # noqa: S101 - read above, under the same lock
    return Followed(draft, found[0], tuple(sorted(follow)))


async def _of(connection: psycopg.AsyncConnection, document_id: UUID, specification_id: UUID) -> Facet | None:
    told = await reckoned(connection, document_id)
    return next((facet for facet in told if facet.specification_id == specification_id), None)
