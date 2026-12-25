"""What of a document is still to be linked to the concepts (plan M3b E5): the texts that may name a content
concept - the objects of its decompositions, the titles of its topics, its statements of content -
(``unlinked``), and the decompositions that say a competency (``expressible``), a person's own among both.

Left alone is what a person decided on: a holder with a link confirmed, rejected or set by hand gets no other
content, whatever it links to - but for the area a node was once in (app/db/area_work.py) - and whatever the
text says by now. Its competency goes by the contents it is linked to, a person's choice as a run's, unless a
person decided on that link too. A link a run made of another wording than there is counts for nothing, and
goes once the text is answered anew (``drop_outdated``) - a node's or a statement's; a decomposition's goes
with that (app/db/decompositions.py).
"""

from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import class_row

from app.db.anchors import CV
from app.db.concept_links import LEARNERS, Holder, HolderKind
from app.db.decompositions import HUMAN, LINK_DECIDED, PLACE, PROPOSED, REJECTED
from app.domain.interpretation import DECOMPOSED_KINDS
from app.domain.wording import text_hash

# A decomposition d of the statement s of the kind k, as it stands and may be linked
_CURRENT = """
d.document_id = %(document)s AND d.text_hash = s.text_hash AND k.notation = ANY(%(kinds)s)
    AND d.review_status_iri <> %(rejected)s
    AND s.review_status_iri <> %(rejected)s AND (%(only)s::uuid[] IS NULL OR d.id = ANY(%(only)s))
"""
# In the tree's order: a node's title before its statements, a statement's decompositions in theirs. A title's
# hash is not kept, so which links are of the text as it reads is asked below
_UNLINKED = f"""
WITH RECURSIVE {PLACE}, said (kind, id, text, text_hash, path, positions, statement, position) AS (
    SELECT 'node', n.id, n.original_title, NULL, p.path[:cardinality(p.path) - 1], p.positions, 0, 0
    FROM node n JOIN place p ON p.id = n.id
    WHERE n.original_title IS NOT NULL AND n.function_iri = ANY(%(topics)s)
        AND n.review_status_iri <> %(rejected)s AND (%(only)s::uuid[] IS NULL OR n.id = ANY(%(only)s))
    UNION ALL
    SELECT 'statement', s.id, s.verbatim, s.text_hash, p.path, p.positions, s.position, 0
    FROM statement s JOIN place p ON p.id = s.node_id
    WHERE s.document_id = %(document)s AND s.statement_kind_iri = %(content)s
        AND s.review_status_iri <> %(rejected)s AND (%(only)s::uuid[] IS NULL OR s.id = ANY(%(only)s))
    UNION ALL
    SELECT 'decomposition', d.id, d.object_text, d.text_hash, p.path, p.positions, s.position, d.position
    FROM decomposition d JOIN statement s ON s.id = d.statement_id JOIN place p ON p.id = s.node_id
        JOIN vocab_concept k ON k.iri = s.statement_kind_iri
    WHERE d.object_text IS NOT NULL AND {_CURRENT}
)
SELECT said.kind, said.id, said.text, said.text_hash, said.path, ARRAY(
    SELECT l.text_hash FROM concept_link l WHERE l.relation = 'mentions'
        AND (l.node_id = said.id OR l.statement_id = said.id OR l.decomposition_id = said.id)
) AS linked
FROM said
WHERE NOT EXISTS (
    SELECT FROM concept_link l
    WHERE (l.node_id = said.id OR l.statement_id = said.id OR l.decomposition_id = said.id)
        AND l.relation <> 'inArea' AND {LINK_DECIDED}
)
ORDER BY said.positions, said.statement, said.position
"""  # noqa: S608 - fixed parts
# Those of learners, by an operator known, whose competency no person decided on
_EXPRESSING = f"""
FROM decomposition d JOIN statement s ON s.id = d.statement_id
    JOIN vocab_concept k ON k.iri = s.statement_kind_iri
    JOIN concept_link m ON m.decomposition_id = d.id
WHERE d.operator_iri IS NOT NULL AND {_CURRENT}
    AND EXISTS (
        SELECT FROM statement_addressee a WHERE a.statement_id = s.id AND a.addressee_iri = %(learners)s
    )
    AND NOT EXISTS (
        SELECT FROM concept_link l
        WHERE l.decomposition_id = d.id AND l.relation = 'expresses' AND {LINK_DECIDED}
    )
"""  # noqa: S608 - fixed parts
_EXPRESSIBLE = f"""
SELECT d.id AS decomposition_id, d.text_hash, d.operator_iri, m.concept_id AS content_id,
    least(d.confidence, m.confidence) AS confidence
{_EXPRESSING} AND m.relation = 'mentions' AND m.review_status_iri <> %(rejected)s
ORDER BY d.id, m.id
"""
_EXPRESSED = f"""
SELECT m.id AS link_id, d.id AS decomposition_id, m.concept_id AS competency_id,
    (SELECT c.content_concept_id FROM concept c WHERE c.id = m.concept_id) AS content_id
{_EXPRESSING} AND m.relation = 'expresses'
ORDER BY d.id, m.id
"""  # noqa: S608 - fixed parts
_DROP = f"""
DELETE FROM concept_link l WHERE l.document_id = %(document)s AND l.relation = 'mentions'
    AND coalesce(l.node_id, l.statement_id, l.decomposition_id) = ANY(%(only)s) AND NOT {LINK_DECIDED}
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Unlinked:
    """A text no concept is linked to: what says it, the text to the letter, the hash of what it was read
    from (app/db/concept_links.py), and the titles above it from the top."""

    holder: Holder
    text: str
    text_hash: str
    path: tuple[str, ...]


@dataclass(frozen=True)
class Expressible:
    """What a decomposition does with a content it is linked to, and how sure the less sure of the two is - of
    a content a person chose, the decomposition."""

    decomposition_id: UUID
    text_hash: str
    operator_iri: str
    content_id: UUID
    confidence: Decimal | None


@dataclass(frozen=True)
class Expressed:
    """A link a run made of a decomposition to a competency, that no person decided on, and the content of
    that."""

    link_id: UUID
    decomposition_id: UUID
    competency_id: UUID
    content_id: UUID


async def unlinked(
    connection: psycopg.AsyncConnection, document_id: UUID, *, only: Collection[UUID] | None = None
) -> list[Unlinked]:
    """What of the document, or of these holders of it alone, is to be linked, in the document's order."""
    cursor = await connection.execute(_UNLINKED, _asked(document_id, only))
    found = []
    kind: HolderKind
    for kind, holder, text, read_from, path, linked in await cursor.fetchall():
        hashed = read_from or text_hash(text)
        if hashed not in linked:
            found.append(Unlinked(Holder(kind, holder), text, hashed, tuple(path)))
    return found


async def expressible(
    connection: psycopg.AsyncConnection, document_id: UUID, *, only: Collection[UUID] | None = None
) -> list[Expressible]:
    """The document's decompositions, or these of them alone, that say a competency of learners by an operator
    known and a content linked, one for each content, linked to a competency or not; none a person decided on
    the competency of."""
    async with connection.cursor(row_factory=class_row(Expressible)) as rows:
        await rows.execute(_EXPRESSIBLE, _asked(document_id, only))
        return await rows.fetchall()


async def expressed(
    connection: psycopg.AsyncConnection, document_id: UUID, *, only: Collection[UUID] | None = None
) -> list[Expressed]:
    """The links to competencies runs made of such decompositions, of these alone."""
    async with connection.cursor(row_factory=class_row(Expressed)) as rows:
        await rows.execute(_EXPRESSED, _asked(document_id, only))
        return await rows.fetchall()


async def drop_outdated(
    connection: psycopg.AsyncConnection, document_id: UUID, holders: Collection[Holder]
) -> None:
    """Take away the links runs made of these holders, which ``unlinked`` just named: of other wordings than
    they have now. In the caller's transaction, under the tree's lock."""
    await connection.execute(_DROP, _asked(document_id, [holder.id for holder in holders]))


def _asked(document_id: UUID, only: Collection[UUID] | None) -> dict[str, Any]:
    return {
        "document": document_id, "only": None if only is None else list(only), "human": HUMAN,
        "proposed": PROPOSED, "rejected": REJECTED, "kinds": list(DECOMPOSED_KINDS), "learners": LEARNERS,
        "topics": [CV + "fn_unit", CV + "fn_subunit"], "content": CV + "kind_content",
    }  # fmt: skip
