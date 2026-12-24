"""The open proposals of all documents by what they propose (plan M3b F1): what the editors decide on in
app/db/concept_review.py."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.concept_standing import Identity, confirmed_as
from app.db.concepts import ConceptClass
from app.db.decompositions import PROPOSED, REJECTED

PASSAGES: Final = 3  # of a proposal, told with it
MOST_PROPOSALS: Final = 500  # of a group, told and decided on at once: it has one a document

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
    SELECT (array_agg(o.id ORDER BY o.id))[1:%(most)s] AS ids, o.concept_class, o.operator_iri,
        content.reached AS content,
        CASE WHEN content.reached IS NULL THEN ARRAY[o.language, o.label_key, o.qualifier] END AS parts,
        count(*) AS count
    FROM open o LEFT JOIN content ON content.id = o.content_concept_id
    GROUP BY 2, 3, 4, 5
)
SELECT * FROM proposed WHERE %(after)s::uuid IS NULL OR ids[1] > %(after)s ORDER BY ids[1] LIMIT %(limit)s
"""
_PROPOSALS = """
SELECT id, revision, home_document_id AS document_id, pref_label AS label, language, qualifier,
    granularity_iri AS granularity, operator_iri, origin_iri AS origin,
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
    """A proposal of the document ``document_id``, whose words it and its passages tell, a competency with
    what its content was merged into at last. ``links`` counts all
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
    """The open proposals of one concept, at most one a document of a label: ``count`` in all, of which
    ``proposals`` are the ``MOST_PROPOSALS`` oldest; ``confirmed`` is the concept that
    is confirmed as it already. ``key``, to go on after, is the oldest proposal's id: it goes into addresses
    and logs, where no label may."""

    key: str
    concept_class: ConceptClass
    label: str
    proposals: tuple[ProposalRow, ...]
    count: int
    confirmed: UUID | None


async def proposal_groups(
    connection: psycopg.AsyncConnection, *, concept_class: ConceptClass | None, after: str | None, limit: int
) -> list[ProposalGroup]:
    """The first ``limit`` groups of open proposals - neither decided nor merged - past the key ``after``, the
    longest open first. For the editors alone, who read every document: a group tells the words of all that
    propose it, private ones and those of hidden entries among them. The caller asks the role before; to
    leave out some after the limit would give short pages and labels of what was left out. ValueError where
    ``after`` is no key."""
    asked = {
        "proposed": PROPOSED, "class": concept_class, "after": None if after is None else UUID(after),
        "limit": limit, "most": MOST_PROPOSALS,
    }  # fmt: skip
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_GROUPS, asked)
        found = await rows.fetchall()
    told = await _proposals(connection, {each: row["content"] for row in found for each in row["ids"]})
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
                    proposals=proposals, count=row["count"], confirmed=confirmed.get(identity[row["ids"][0]]),
                )
            )  # fmt: skip
    return groups


async def _proposals(
    connection: psycopg.AsyncConnection, contents: dict[UUID, UUID | None]
) -> dict[UUID, ProposalRow]:
    """The open proposals among ``contents``, each with its content."""
    ids = list(contents)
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
        row["id"]: ProposalRow(
            **row,
            content_concept_id=contents[row["id"]],
            links=links.get(row["id"], 0),
            passages=tuple(passages[row["id"]]),
        )
        for row in found
    }
