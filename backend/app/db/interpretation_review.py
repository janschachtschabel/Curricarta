"""The review of what N1 read of a document (plan M3b F1; migration interpretation): decompositions and links
confirmed, rejected or taken back to proposed (``review_interpretation``), and a link a person sets
(``set_link``). It lies beside the document, so a frozen one's is reviewed too, and neither owes X5 a check.

Under the tree's lock, as the runs write (app/db/decompositions.py): of a review and a run's new answer the
one goes first, and the run leaves alone what was decided on. A link turned down stays, rejected, or the next
run would make it again. Who may do so is the caller's to ask.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, NamedTuple, get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.concept_links import Holder, NewLink, Relation, add_links, holders_say
from app.db.concept_standing import CONFIRMED, MANUAL, NoConcept, allow, standing
from app.db.concepts import canonical, lock_concepts
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.nodes import lock_tree
from app.domain.l1 import REVIEW_STATUSES
from app.vocab.form_values import FieldError

InterpretationKind = Literal["decomposition", "concept_link"]  # by their tables

_CURRENT = """
SELECT id, revision FROM {table} WHERE document_id = %s AND id = ANY(%s) ORDER BY id FOR UPDATE
"""
_SET = """
UPDATE {table} SET review_status_iri = %(status)s, revision = revision + 1, updated_at = now()
WHERE id = ANY(%(rows)s) AND review_status_iri <> %(status)s RETURNING id, revision
"""
_OF_HOLDER = """
SELECT id, concept_id, relation, revision, text_hash, origin_iri, review_status_iri FROM concept_link
WHERE document_id = %s AND coalesce(node_id, statement_id, decomposition_id) = %s ORDER BY id
"""
# The words that name the concept are those of the text as it was read
_BY_HAND = """
UPDATE concept_link SET concept_id = %(concept)s, origin_iri = %(human)s, rule_id = NULL,
    method_iri = %(manual)s, review_status_iri = %(confirmed)s, confidence = NULL,
    mention_text = CASE WHEN text_hash = %(hash)s THEN mention_text END, text_hash = %(hash)s,
    revision = revision + 1, updated_at = now()
WHERE id = %(link)s
"""


@dataclass(frozen=True)
class InterpretationItem:
    kind: InterpretationKind
    id: UUID
    revision: int  # the row's, as it was read


class LinkSet(NamedTuple):
    id: UUID
    changed: bool  # not where the very link stood already


class StaleInterpretation(Exception):
    """Rows of a review that stand at another revision than it was made on - by their id, None where the
    document holds no such row (any more: a run replaces what nobody decided on). None was set."""

    def __init__(self, current: dict[UUID, int | None]) -> None:
        super().__init__(f"{len(current)} rows stand otherwise")
        self.current = current


class HolderUnfit(Exception):
    """What the link is to be of is gone or rejected, itself or its statement, or a decomposition of another
    wording than its statement's, or of a kind not decomposed any more."""


class LinkUnfit(Exception):
    """The concept is none to link there: an area, a content or competency in place of the other
    (``class``), or a competency where no learners are addressed (``addressee``)."""

    def __init__(self, reason: Literal["class", "addressee"]) -> None:
        super().__init__(f"the concept is not linked there: {reason}")
        self.reason = reason


class NoLink(Exception):
    """The link to replace is none of this holder's (any more)."""


async def review_interpretation(
    connection: psycopg.AsyncConnection, document_id: UUID, items: Sequence[InterpretationItem], status: str
) -> dict[UUID, int]:
    """Set the review status ``status`` (an IRI of cv:ReviewStatuses) of the document's rows ``items``, all
    or none; the revision of each after. One at the status already stays as it is, one named twice is set
    once, on the revision named first; each keeps its origin. StaleInterpretation, or FieldError for no such
    status."""
    if status not in REVIEW_STATUSES:
        raise FieldError("status", "not_offered")
    named: dict[UUID, InterpretationItem] = {}
    for item in items:
        named.setdefault(item.id, item)
    async with connection.transaction():
        await lock_tree(connection, document_id)
        found: dict[UUID, int] = {}
        ids = {
            kind: [i.id for i in named.values() if i.kind == kind] for kind in get_args(InterpretationKind)
        }
        for kind, of_kind in ids.items():
            cursor = await connection.execute(_CURRENT.format(table=kind), (document_id, of_kind))
            found |= dict(await cursor.fetchall())
        if stale := {row: found.get(row) for row in named if found.get(row) != named[row].revision}:
            raise StaleInterpretation(stale)
        for kind, of_kind in ids.items():
            cursor = await connection.execute(_SET.format(table=kind), {"status": status, "rows": of_kind})
            found |= dict(await cursor.fetchall())
        return found


async def set_link(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    holder: Holder,
    concept_id: UUID,
    *,
    replaces: tuple[UUID, int] | None,
) -> LinkSet:
    """Link the holder to the concept a person chose - a content it mentions, a competency it expresses -, in
    place of the link ``replaces``, seen at that revision, of the same relation, which is rejected; the
    link's id. It is that person's and confirmed. Where the holder has a link to the concept already, or to
    one that is the same since they were merged, whatever its status, it is that link: it keeps the rank the
    concept had among the candidates, and names the concept as chosen now. One not proposed before has no
    rank. One a person decided on already is set only as seen, named by ``replaces``: it is
    StaleInterpretation where another is named, and where none is unless it is the very link asked for. That
    one stays as it is, not ``changed``. NoConcept - for another document's proposal
    too, which is not told -, ConceptDecided (rejected, or merged meanwhile), HolderUnfit, LinkUnfit, NoLink
    or StaleInterpretation, and then nothing is changed."""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        await lock_concepts(connection)
        concept = (await standing(connection, [concept_id]))[concept_id]
        if concept.home_document_id not in (None, document_id):
            raise NoConcept(concept_id)
        allow(concept, "proposed", "confirmed")
        if (said := (await holders_say(connection, document_id, [holder])).get(holder)) is None:
            raise HolderUnfit(f"the {holder.kind} {holder.id} takes no link")
        hashed, learners = said
        relation: Relation = "expresses" if concept.concept_class == "competency" else "mentions"
        if concept.concept_class == "area" or (relation == "expresses" and holder.kind != "decomposition"):
            raise LinkUnfit("class")
        if relation == "expresses" and not learners:
            raise LinkUnfit("addressee")
        there = await _links(connection, document_id, holder)
        link = await _to(connection, there, concept_id)
        if replaces is not None:
            replaced, revision = replaces
            if replaced not in there:
                raise NoLink(f"no link {replaced} there")
            if there[replaced]["revision"] != revision:
                raise StaleInterpretation({replaced: there[replaced]["revision"]})
            if there[replaced]["relation"] != relation:
                raise LinkUnfit("class")
        named = None if replaces is None else replaces[0]
        if link is not None and _decided(row := there[link]):
            wanted = {"concept_id": concept_id, "text_hash": hashed, "origin_iri": HUMAN,
                      "review_status_iri": CONFIRMED}  # fmt: skip
            if named in (None, link) and wanted.items() <= row.items():
                return LinkSet(link, False)
            if named != link:
                raise StaleInterpretation({link: row["revision"]})
        if named not in (None, link):
            turned_down = {"status": REJECTED, "rows": [named]}
            await connection.execute(_SET.format(table="concept_link"), turned_down)
        if link is not None:
            values: dict[str, Any] = {
                "link": link, "concept": concept_id, "hash": hashed, "human": HUMAN, "manual": MANUAL,
                "confirmed": CONFIRMED,
            }  # fmt: skip
            await connection.execute(_BY_HAND, values)
            return LinkSet(link, True)
        new = NewLink(
            holder, relation, concept_id, hashed, origin=HUMAN, method=MANUAL, review_status=CONFIRMED
        )
        await add_links(connection, document_id, [new])
        made = await _to(connection, await _links(connection, document_id, holder), concept_id)
        assert made is not None  # noqa: S101 - written under the locks its conditions were read under
        return LinkSet(made, True)


def _decided(link: dict[str, Any]) -> bool:
    return bool(link["origin_iri"] == HUMAN or link["review_status_iri"] != PROPOSED)


async def _links(
    connection: psycopg.AsyncConnection, document_id: UUID, holder: Holder
) -> dict[UUID, dict[str, Any]]:
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_OF_HOLDER, (document_id, holder.id))
        return {row["id"]: row for row in await rows.fetchall()}


async def _to(
    connection: psycopg.AsyncConnection, links: dict[UUID, dict[str, Any]], concept_id: UUID
) -> UUID | None:
    """The link to the concept itself, else the first to one merged into it."""
    ends = await canonical(connection, {row["concept_id"] for row in links.values()})
    same = [link for link, row in links.items() if ends[row["concept_id"]] == concept_id]
    return next((link for link in same if links[link]["concept_id"] == concept_id), next(iter(same), None))
