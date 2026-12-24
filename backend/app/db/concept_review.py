"""The editors' decisions on proposed concepts (plan M3b F1; migration concept): a group of proposals
(app/db/concept_proposals.py) made one concept of everyone's (``confirm``), proposals turned down
(``reject``) and that taken back (``reopen``). Merged and taken apart in app/db/concept_merging.py, changed in
app/db/concept_editing.py.

Every decision holds the concepts' lock and names each concept with the revision it was seen at: of two at
once the second reads what the first left. The refusals are named in app/db/concept_standing.py. A decision
is all or nothing, in a transaction of its own or within its caller's.
"""

from collections.abc import Mapping
from uuid import UUID

import psycopg

from app.core.ids import new_id
from app.db.anchors import CV
from app.db.concept_standing import (
    CONFIRMED,
    MANUAL,
    ConceptExists,
    Identity,
    Standing,
    check_granularity,
    confirmed_as,
    identities,
    keep_former,
    named,
    standing,
    standing_at,
)
from app.db.concepts import canonical, lock_concepts
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.domain.concepts import concept_iri

_CONFIRM = """
UPDATE concept SET review_status_iri = %(confirmed)s, iri = %(iri)s, home_document_id = NULL,
    pref_label = %(label)s, label_key = %(key)s, qualifier = %(qualifier)s,
    granularity_scheme = CASE WHEN %(granularity)s::text IS NOT NULL THEN %(granularities)s END,
    granularity_iri = %(granularity)s, content_concept_id = %(content)s,
    replaced_content_id = %(replaced)s,
    origin_iri = CASE WHEN pref_label = %(label)s THEN origin_iri ELSE %(human)s END,
    rule_id = CASE WHEN pref_label = %(label)s THEN rule_id END,
    method_iri = CASE WHEN pref_label = %(label)s THEN method_iri ELSE %(manual)s END,
    confidence = CASE WHEN pref_label = %(label)s THEN confidence END,
    revision = revision + 1, updated_at = clock_timestamp()
WHERE id = %(id)s
"""
_MERGE = """
UPDATE concept SET merged_into_id = %s, merge_id = %s, revision = revision + 1, updated_at = clock_timestamp()
WHERE id = %s
"""
_OPEN_BESIDE = """
SELECT id, content_concept_id FROM concept
WHERE home_document_id = %s AND concept_class = 'competency' AND operator_iri = %s AND review_status_iri = %s
    AND merged_into_id IS NULL AND id <> %s ORDER BY id
"""
_REVIEWED = """
UPDATE concept SET review_status_iri = %s, revision = revision + 1, updated_at = clock_timestamp()
WHERE id = ANY(%s) AND review_status_iri <> %s
"""


class NoIriBase(Exception):
    """The service names no IRI base (IRI_BASE) to give a confirmed concept its IRI under."""


class NotOneGroup(Exception):
    """The proposals to confirm are not all of one concept: of one label, or of one operator and content."""


class ContentNotConfirmed(Exception):
    """The competency's content, ``concept_id``, is no confirmed concept yet: it goes first."""

    def __init__(self, concept_id: UUID) -> None:
        super().__init__(f"the content {concept_id} is not confirmed")
        self.concept_id = concept_id


async def confirm(
    connection: psycopg.AsyncConnection,
    proposals: Mapping[UUID, int],
    *,
    label: str,
    qualifier: str,
    granularity_iri: str | None,
    base: str | None,
) -> UUID:
    """One concept of everyone's of a group's proposals, each by its revision; its id. The first named comes
    to be it, with its IRI under ``base`` and the label, qualifier and granularity as given; the others are
    merged into it, each by an operation of its own, to be taken out again alone. A competency keeps a
    content that is confirmed, merged since or not, so that a merge taken back gives it back; a proposal
    merged since is replaced by what it was merged into (``undo_merge`` tells which were). A label written
    otherwise makes it the editor's, and the one it had goes on finding it; confirmed as proposed it keeps
    its origin. NoIriBase, NoConcept, StaleConcept, ConceptDecided (one is no open
    proposal), NotOneGroup, FieldError, ContentNotConfirmed or ConceptExists, and then nothing is changed."""
    if base is None:
        raise NoIriBase("the service names no IRI base (IRI_BASE)")
    if not proposals:
        raise ValueError("a confirmation names a proposal at least")
    async with connection.transaction():
        await lock_concepts(connection)
        first, *others = await standing_at(connection, proposals, "proposed")
        same = await identities(connection, [first, *others])
        if len(set(same.values())) > 1:
            raise NotOneGroup("the proposals are of several concepts")
        label, key, qualifier = named(label, qualifier)
        if granularity_iri != first.granularity:
            await check_granularity(connection, first.concept_class, granularity_iri)
        content = replaced = None
        wanted: Identity = (first.concept_class, first.language, key, qualifier)
        if first.concept_class == "competency":
            wanted = same[first.id]
            content, end = first.content_concept_id, same[first.id][2]
            assert content is not None  # noqa: S101 - a competency's (migration concept)
            of = await standing(connection, {content, end})
            if of[end].home_document_id is not None:
                raise ContentNotConfirmed(end)
            if of[content].home_document_id is not None:
                content, replaced = end, content
        if existing := (await confirmed_as(connection, {wanted})).get(wanted):
            raise ConceptExists(existing)
        await connection.execute(
            _CONFIRM,
            {
                "id": first.id, "confirmed": CONFIRMED, "iri": concept_iri(base, first.id), "label": label,
                "key": key, "qualifier": qualifier, "granularity": granularity_iri,
                "granularities": CV + "ContentGranularities", "content": content, "replaced": replaced,
                "human": HUMAN, "manual": MANUAL,
            },
        )  # fmt: skip
        await keep_former(connection, first, key)
        for other in others:
            await connection.execute(_MERGE, (first.id, new_id(), other.id))
        return first.id


async def reject(connection: psycopg.AsyncConnection, concepts: Mapping[UUID, int]) -> None:
    """Turn the proposals down, each by its revision; one turned down already stays as it is. They stay, so
    that no run proposes them again, and so do the links that name them. NoConcept, StaleConcept or
    ConceptDecided - one is confirmed, which has its IRI for good, or merged -, and then none is."""
    async with connection.transaction():
        await lock_concepts(connection)
        await standing_at(connection, concepts, "proposed", "rejected")
        await connection.execute(_REVIEWED, (REJECTED, list(concepts), REJECTED))


async def reopen(connection: psycopg.AsyncConnection, concepts: Mapping[UUID, int]) -> None:
    """Take the proposals' rejection back, each by its revision: they are open again. NoConcept, StaleConcept,
    ConceptDecided - one is not rejected -, or ConceptExists where one was confirmed as the same meanwhile, or
    is open in the same document; and then none is."""
    async with connection.transaction():
        await lock_concepts(connection)
        rows = await standing_at(connection, concepts, "rejected")
        await connection.execute(_REVIEWED, (PROPOSED, list(concepts), PROPOSED))
        same = await identities(connection, rows)
        confirmed = await confirmed_as(connection, set(same.values()))
        for row in rows:
            if existing := confirmed.get(same[row.id]) or await _open_beside(connection, row):
                raise ConceptExists(existing)


async def _open_beside(connection: psycopg.AsyncConnection, row: Standing) -> UUID | None:
    """The document's other open competency of the same operator and content, by now; of a label there is one
    at most (migration concept)."""
    if row.content_concept_id is None:
        return None
    cursor = await connection.execute(
        _OPEN_BESIDE, (row.home_document_id, row.operator_iri, PROPOSED, row.id)
    )
    beside: dict[UUID, UUID] = dict(await cursor.fetchall())
    ends = await canonical(connection, {row.content_concept_id, *beside.values()})
    return next((each for each, of in beside.items() if ends[of] == ends[row.content_concept_id]), None)
