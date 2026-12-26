"""What is put right on a frozen document holds for its next revision too (plan M4): a fact set by hand there,
or given back to the rules, goes into its copy as well, at the specification of the same key, and from there
into the copy's copy, as long as they are not published: drafts, and frozen ones that wait for it. A copy
takes along what was set by hand until then (app/db/draft_copy.py); without this a curriculum corrected after
that would be counted wrong again once the copy is published. A published one is put right by itself.

A fact a copy was given by hand otherwise stays, and goes no further: it is its editors' word for that
revision. One it has by hand just as the document before it had it was taken along, and follows. Nothing goes
back from a copy into what it copies.

All their trees are locked then, a copy before what it copies, as app/db/interpretation_copy.py does. Which
copies there are may have changed before the locks are had: then all are let go and it begins again. The
copying waits for the lock of what it copies, so no fact falls between the two.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg

from app.db.facets import Facet, reckoned, set_facets
from app.db.nodes import lock_tree
from app.domain.facets import Hand

# the copy, its copy and so on, up to one that is published; one of each at most: a second is refused while
# there is a later revision
_COPIES = """
WITH RECURSIVE later (id, depth) AS (
    SELECT %s::uuid, 0
    UNION ALL
    SELECT d.id, l.depth + 1 FROM later l JOIN document d ON d.copy_of = l.id
    WHERE NOT EXISTS (SELECT FROM publication p WHERE p.document_id = d.id)
)
SELECT id FROM later WHERE depth > 0 ORDER BY depth
"""
_SAME_KEY = """
SELECT there.id FROM specification own JOIN specification there ON there.key = own.key
WHERE own.id = %s AND there.document_id = %s
"""


@dataclass(frozen=True)
class Followed:
    """What a copy took over."""

    document_id: UUID
    facet: Facet
    facts: tuple[str, ...]  # of ``Hand``


@dataclass(frozen=True)
class SetFacets:
    facet: Facet
    changed: bool  # what is set by hand
    copies: list[Followed]


async def set_with_copies(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    specification_id: UUID,
    revision: int | None,
    given: Mapping[str, Any],
) -> SetFacets | None:
    """``set_facets``, within the caller's transaction, under the locks this takes, and the same in the
    copies not published yet."""
    copies = await _lock(connection, document_id)
    before = await _of(connection, document_id, specification_id)
    found = await set_facets(connection, document_id, specification_id, revision, given)
    if found is None or before is None:
        return None
    facet, changed = found
    followed: list[Followed] = []
    passed = given if changed else {}
    for copy in copies:
        there = await _same(connection, copy, before.specification_id)
        taken = None if there is None else await _follow(connection, copy, there, before.hand, passed)
        if there is None or taken is None:
            break
        followed.append(taken)
        before, passed = there, {fact: passed[fact] for fact in taken.facts}
    return SetFacets(facet, changed, followed)


async def _lock(connection: psycopg.AsyncConnection, document_id: UUID) -> list[UUID]:
    """Hold the document's tree, and before it those of its copies not published yet, the last one first: the
    copies, the document's own first."""
    while True:
        copies = await _copies_of(connection, document_id)
        async with connection.transaction() as held:
            for each in [*reversed(copies), document_id]:
                await lock_tree(connection, each)
            if await _copies_of(connection, document_id) == copies:
                return copies
            raise psycopg.Rollback(held)  # which lets go of all


async def _copies_of(connection: psycopg.AsyncConnection, document_id: UUID) -> list[UUID]:
    cursor = await connection.execute(_COPIES, (document_id,))
    return [row for (row,) in await cursor.fetchall()]


async def _same(connection: psycopg.AsyncConnection, copy: UUID, specification_id: UUID) -> Facet | None:
    """The facet of the copy's specification of the same key."""
    same = await (await connection.execute(_SAME_KEY, (specification_id, copy))).fetchone()
    return None if same is None else await _of(connection, copy, same[0])


async def _follow(
    connection: psycopg.AsyncConnection, copy: UUID, there: Facet, before: Hand, given: Mapping[str, Any]
) -> Followed | None:
    """The facts ``given`` in the copy too, but for those a hand set ``there`` to another than ``before``,
    what was set by hand of what it copies until now; None where that changes nothing."""
    follow = {
        fact: value
        for fact, value in given.items()
        if getattr(there.hand, fact) in (None, getattr(before, fact)) and getattr(there.hand, fact) != value
    }
    if not follow:
        return None
    found = await set_facets(connection, copy, there.specification_id, there.revision, follow)
    assert found is not None  # noqa: S101 - read above, under the same lock
    return Followed(copy, found[0], tuple(sorted(follow)))


async def _of(connection: psycopg.AsyncConnection, document_id: UUID, specification_id: UUID) -> Facet | None:
    told = await reckoned(connection, document_id)
    return next((facet for facet in told if facet.specification_id == specification_id), None)
