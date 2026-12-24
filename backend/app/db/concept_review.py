"""The editors' decisions on proposed concepts (plan M3b F1; migration concept): the open proposals of all
documents by what they propose (``proposal_groups``), a group made one concept of everyone's (``confirm``) and
proposals turned down (``reject``). Merged and taken apart in app/db/concept_merging.py, changed in
app/db/concept_editing.py.

Every decision holds the concepts' lock and names each concept with the revision it was seen at: of two at
once the second reads what the first left. The refusals are named in app/db/concept_standing.py. A decision
is all or nothing, in a transaction of its own or within its caller's.
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.core.ids import new_id
from app.db.anchors import CV
from app.db.concept_standing import (
    CONFIRMED,
    MANUAL,
    ConceptExists,
    Identity,
    check_granularity,
    confirmed_as,
    identities,
    named,
    standing,
    standing_at,
)
from app.db.concepts import ConceptClass, lock_concepts
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.domain.concepts import concept_iri

PASSAGES: Final = 3  # of a proposal, told with it

# The ids of each group, those first whose oldest proposal is the oldest; a competency's content counts as
# what it was merged into at last
_GROUPS = """
WITH RECURSIVE open AS (
    SELECT * FROM concept
    WHERE home_document_id IS NOT NULL AND merged_into_id IS NULL AND review_status_iri = %(proposed)s
        AND (%(class)s::text IS NULL OR concept_class = %(class)s)
), up (id, reached) AS (
    SELECT DISTINCT content_concept_id, content_concept_id FROM open WHERE content_concept_id IS NOT NULL
    UNION ALL
    SELECT up.id, c.merged_into_id FROM up JOIN concept c ON c.id = up.reached
    WHERE c.merged_into_id IS NOT NULL
), content AS (
    SELECT up.id, up.reached FROM up JOIN concept c ON c.id = up.reached WHERE c.merged_into_id IS NULL
), proposed AS (
    SELECT array_agg(o.id ORDER BY o.id) AS ids, o.concept_class, o.operator_iri, content.reached AS content,
        CASE WHEN content.reached IS NULL THEN ARRAY[o.language, o.label_key, o.qualifier] END AS parts
    FROM open o LEFT JOIN content ON content.id = o.content_concept_id
    GROUP BY 2, 3, 4, 5
)
SELECT * FROM proposed WHERE %(after)s::uuid IS NULL OR ids[1] > %(after)s ORDER BY ids[1] LIMIT %(limit)s
"""
_PROPOSALS = """
SELECT id, revision, home_document_id AS document_id, pref_label AS label, language, qualifier,
    granularity_iri AS granularity, operator_iri, content_concept_id, origin_iri AS origin,
    method_iri AS method, confidence
FROM concept WHERE id = ANY(%s) AND home_document_id IS NOT NULL AND merged_into_id IS NULL
    AND review_status_iri = %s
"""
# What names each proposal, the first few and how many there are; a link turned down names it no more
_PASSAGES = """
SELECT * FROM (
    SELECT l.concept_id, coalesce(l.statement_id, d.statement_id) AS statement_id, l.node_id, d.action_text,
        d.object_text, count(*) OVER named AS links, row_number() OVER (named ORDER BY l.id) AS place
    FROM concept_link l LEFT JOIN decomposition d ON d.id = l.decomposition_id
    WHERE l.concept_id = ANY(%s) AND l.review_status_iri <> %s
    WINDOW named AS (PARTITION BY l.concept_id)
) AS passage WHERE place <= %s ORDER BY concept_id, place
"""
_CONFIRM = """
UPDATE concept SET review_status_iri = %(confirmed)s, iri = %(iri)s, home_document_id = NULL,
    pref_label = %(label)s, label_key = %(key)s, qualifier = %(qualifier)s,
    granularity_scheme = CASE WHEN %(granularity)s::text IS NOT NULL THEN %(granularities)s END,
    granularity_iri = %(granularity)s, content_concept_id = %(content)s,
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
_REJECT = """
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


@dataclass(frozen=True)
class Passage:
    """Where a proposal is named: a statement - with the action and the object where a decomposition of it
    names it - or a node's title."""

    statement_id: UUID | None
    node_id: UUID | None
    action_text: str | None
    object_text: str | None


@dataclass(frozen=True)
class ProposalRow:
    """A proposal of the document ``document_id``, whose words it and its passages tell. ``links`` counts all
    that name it, ``passages`` are the first ``PASSAGES`` of them."""

    id: UUID
    revision: int
    document_id: UUID
    label: str
    language: str
    qualifier: str
    granularity: str | None
    operator_iri: str | None
    content_concept_id: UUID | None
    origin: str
    method: str
    confidence: Decimal | None
    links: int
    passages: tuple[Passage, ...]


@dataclass(frozen=True)
class ProposalGroup:
    """The open proposals of one concept, at most one a document of a label; ``confirmed`` is the concept that
    is confirmed as it already. ``key``, to go on after, is the oldest proposal's id: it goes into addresses
    and logs, where no label may."""

    key: str
    concept_class: ConceptClass
    label: str
    proposals: tuple[ProposalRow, ...]
    confirmed: UUID | None


async def proposal_groups(
    connection: psycopg.AsyncConnection, *, concept_class: ConceptClass | None, after: str | None, limit: int
) -> list[ProposalGroup]:
    """The first ``limit`` groups of open proposals - neither decided nor merged - past the key ``after``, the
    longest open first. For the editors alone: a group holds the proposals of every document, private ones
    and those of hidden entries among them, each with its document's id, by which the caller leaves out what
    the reader may not see. ValueError where ``after`` is no key."""
    asked = {
        "proposed": PROPOSED, "class": concept_class, "after": None if after is None else UUID(after),
        "limit": limit,
    }  # fmt: skip
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_GROUPS, asked)
        found = await rows.fetchall()
    told = await _proposals(connection, [each for row in found for each in row["ids"]])
    identity: dict[UUID, Identity] = {
        row["ids"][0]: (row["concept_class"], *(row["parts"] or (row["operator_iri"], row["content"])))
        for row in found
    }
    confirmed = await confirmed_as(connection, set(identity.values()))
    groups = []
    for row in found:
        # one decided on, or gone with its document, since the groups were read is left out
        proposals = tuple(told[each] for each in row["ids"] if each in told)
        if proposals:
            groups.append(
                ProposalGroup(
                    key=str(row["ids"][0]), concept_class=row["concept_class"], label=proposals[0].label,
                    proposals=proposals, confirmed=confirmed.get(identity[row["ids"][0]]),
                )
            )  # fmt: skip
    return groups


async def _proposals(connection: psycopg.AsyncConnection, ids: list[UUID]) -> dict[UUID, ProposalRow]:
    passages: dict[UUID, list[Passage]] = defaultdict(list)
    links: dict[UUID, int] = {}
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_PASSAGES, (ids, REJECTED, PASSAGES))
        for row in await rows.fetchall():
            links[row["concept_id"]] = row["links"]
            passages[row["concept_id"]].append(
                Passage(row["statement_id"], row["node_id"], row["action_text"], row["object_text"])
            )
        await rows.execute(_PROPOSALS, (ids, PROPOSED))
        found: list[dict[str, Any]] = await rows.fetchall()
    return {
        row["id"]: ProposalRow(**row, links=links.get(row["id"], 0), passages=tuple(passages[row["id"]]))
        for row in found
    }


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
    merged into it, each by an operation of its own, to be taken out again alone. A competency names from
    then on what its content was merged into. A label written otherwise makes it the editor's; confirmed as
    proposed it keeps its origin. NoIriBase, NoConcept, StaleConcept, ConceptDecided (one is no open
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
        content = None
        wanted: Identity = (first.concept_class, first.language, key, qualifier)
        if first.concept_class == "competency":
            wanted = same[first.id]
            content = same[first.id][2]
            if (await standing(connection, [content]))[content].home_document_id is not None:
                raise ContentNotConfirmed(content)
        if existing := (await confirmed_as(connection, {wanted})).get(wanted):
            raise ConceptExists(existing)
        await connection.execute(
            _CONFIRM,
            {
                "id": first.id, "confirmed": CONFIRMED, "iri": concept_iri(base, first.id), "label": label,
                "key": key, "qualifier": qualifier, "granularity": granularity_iri,
                "granularities": CV + "ContentGranularities", "content": content, "human": HUMAN,
                "manual": MANUAL,
            },
        )  # fmt: skip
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
        await connection.execute(_REJECT, (REJECTED, list(concepts), REJECTED))
