"""Which concept a link is made to, as the rules have it (plan M3b E5): the one content a label names beyond
doubt (``named_by``), the concept proposed for a label that names none (``propose_content``), and the
competencies of an operator and a content (``express``). What the editors rejected is linked to nowhere, and
is not made again under any label that leads to it.

Under ``lock_concepts`` (app/db/concepts.py) what is read here stands until the links are written.
"""

from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import psycopg

from app.db.anchors import CV
from app.db.concept_links import Holder, NewLink, add_links
from app.db.concepts import NewConcept, by_label, checked_label, led_to, propose
from app.db.decompositions import MODEL, REJECTED
from app.db.link_work import Expressible
from app.domain.concepts import competency_label, label_key
from app.vocab.lookup import concept_texts

RULE: Final = CV + "orig_rule"
COMPETENCY_RULE: Final = "n1.competency"

_AMBIGUOUS = """
SELECT DISTINCT l.label_key FROM concept_label l JOIN concept c ON c.id = l.concept_id
WHERE l.label_key = ANY(%(keys)s) AND l.language = 'de' AND l.role = 'ambiguous'
    AND c.concept_class = 'content' AND c.review_status_iri <> %(rejected)s
    AND (c.home_document_id IS NULL OR c.home_document_id = %(document)s)
"""
# Only of a concept this run made and nothing lies under yet: what a private text suggests changes no concept
# of all, nor one an editor has seen, and can close no ring
_BROADER = """
INSERT INTO concept_broader (concept_id, broader_id)
SELECT c.id, %(broader)s FROM concept c
WHERE c.id = %(concept)s AND c.id <> %(broader)s AND c.home_document_id = %(document)s
    AND c.run_id = %(run)s AND c.origin_iri = %(model)s
    AND NOT EXISTS (SELECT FROM concept_broader b WHERE b.broader_id = c.id)
ON CONFLICT DO NOTHING
"""
# The competencies of each content and of all that was merged into it: a confirmed one may name either. First
# one the document's editors rejected, then a confirmed one, then the document's own, the merged before others
_COMPETENCIES = """
WITH RECURSIVE same (content, id) AS (
    SELECT id, id FROM unnest(%(contents)s::uuid[]) AS id
    UNION ALL
    SELECT same.content, c.id FROM concept c JOIN same ON c.merged_into_id = same.id
)
SELECT k.operator_iri, same.content, k.id FROM concept k JOIN same ON k.content_concept_id = same.id
WHERE k.concept_class = 'competency' AND k.operator_iri = ANY(%(operators)s)
    AND (k.home_document_id IS NULL OR k.home_document_id = %(document)s)
ORDER BY k.review_status_iri <> %(rejected)s, k.home_document_id IS NOT NULL, k.merged_into_id IS NULL, k.id
"""


@dataclass(frozen=True)
class Named:
    """What a label names: one ``concept``, only what the editors ``rejected``, or neither - none, or
    several, which a rule does not choose between."""

    concept: UUID | None = None
    rejected: bool = False

    @property
    def open(self) -> bool:
        return self.concept is None and not self.rejected


async def named_by(
    connection: psycopg.AsyncConnection, document_id: UUID, keys: Collection[str]
) -> dict[str, Named]:
    """What each key names among the contents offered to the document. One concept is named beyond doubt where
    no other has the label, not one rejected or as an ambiguous label either, and where the label is not one
    of its own that needs a qualifier: there are others by that name then, here or not."""
    found = await by_label(connection, document_id, keys)
    contents = {key: [row for row in rows if row.concept_class == "content"] for key, rows in found.items()}
    ends = await led_to(connection, {row.id for rows in contents.values() for row in rows})
    cursor = await connection.execute(
        _AMBIGUOUS, {"keys": list(contents), "rejected": REJECTED, "document": document_id}
    )
    ambiguous = {key for (key,) in await cursor.fetchall()}
    named = {}
    for key, rows in contents.items():
        reached = {ends[row.id] for row in rows}
        plain = any(not row.qualifier or label_key(row.label) != key for row in rows)
        if rows and all(end.rejected for end in reached):
            named[key] = Named(rejected=True)
        elif len(reached) == 1 and plain and key not in ambiguous:
            named[key] = Named(next(iter(reached)).id)
        else:
            named[key] = Named()
    return named


async def propose_content(
    connection: psycopg.AsyncConnection, document_id: UUID, concept: NewConcept, broader: UUID | None
) -> UUID | None:
    """The content concept for the model's label ``concept``: the one the label names, else the document's
    proposal, lying under ``broader`` where it is made now and that stands; None where the editors rejected
    it. In the caller's transaction, under the concepts' lock."""
    key = label_key(concept.label)
    named = (await named_by(connection, document_id, [key]))[key]
    if not named.open:
        return named.concept
    made = await propose(connection, document_id, concept)
    ends = await led_to(connection, [made] if broader is None else [made, broader])
    if ends[made].rejected:
        return None
    above = None if broader is None else ends.get(broader)
    if above is not None and not above.rejected:
        values = {
            "concept": made, "broader": above.id, "document": document_id, "run": concept.run_id,
            "model": MODEL,
        }  # fmt: skip
        await connection.execute(_BROADER, values)
    return ends[made].id


async def express(
    connection: psycopg.AsyncConnection, document_id: UUID, run_id: UUID, due: Sequence[Expressible]
) -> tuple[int, Counter[str]]:
    """Link each of ``due`` to the competency of its operator and its content, by rule, proposed where
    there is none. How many links were made, and why others were not (``Meant.left``). In the caller's
    transaction, under the tree's lock, then the concepts'."""
    links, left = [], Counter[str]()
    made: dict[tuple[str, UUID], UUID] = {}
    for each, meant in await _meant(connection, document_id, due):
        if meant.left is not None:
            left[meant.left] += 1
            continue
        named = (each.operator_iri, meant.content)
        if (competency := meant.known or made.get(named)) is None:
            new = NewConcept(
                "competency", meant.label, origin=RULE, rule_id=COMPETENCY_RULE, method=CV + "meth_pattern",
                operator_iri=each.operator_iri, content_concept_id=meant.content, confidence=each.confidence,
                run_id=run_id,
            )  # fmt: skip
            competency = made[named] = await propose(connection, document_id, new)
        link = NewLink(
            Holder("decomposition", each.decomposition_id), "expresses", competency, each.text_hash,
            origin=RULE, rule_id=COMPETENCY_RULE, method=CV + "meth_pattern", confidence=each.confidence,
            run_id=run_id,
        )  # fmt: skip
        links.append(link)
    return await add_links(connection, document_id, links), left


async def some_to_express(
    connection: psycopg.AsyncConnection, document_id: UUID, due: Sequence[Expressible]
) -> bool:
    """Whether ``express`` would link any of ``due``: what the editors rejected is settled."""
    return any(meant.left is None for _, meant in await _meant(connection, document_id, due))


@dataclass(frozen=True)
class Meant:
    """The competency of an operator and a ``content``, as this leads by now: the one ``known`` - the
    confirmed one, else the document's -, or none yet, and its ``label``. ``left`` is why it is linked to
    nowhere: ``competency_rejected`` - it, or its content -, ``competency_unnamed``, whose label would be too
    long."""

    content: UUID
    label: str = ""
    known: UUID | None = None
    left: str | None = None


async def _meant(
    connection: psycopg.AsyncConnection, document_id: UUID, due: Sequence[Expressible]
) -> list[tuple[Expressible, Meant]]:
    ends = await led_to(connection, {each.content_id for each in due})
    contents = [end.id for end in ends.values() if not end.rejected]
    operators = {each.operator_iri for each in due}
    cursor = await connection.execute(
        _COMPETENCIES,
        {"contents": contents, "operators": list(operators), "document": document_id, "rejected": REJECTED},
    )
    known: dict[tuple[str, UUID], UUID] = {}
    for operator, content, competency in await cursor.fetchall():
        known.setdefault((operator, content), competency)
    leads = await led_to(connection, known.values())
    cursor = await connection.execute("SELECT id, pref_label FROM concept WHERE id = ANY(%s)", (contents,))
    labels: dict[UUID, str] = dict(await cursor.fetchall())
    lemmas = await concept_texts(connection, operators)

    def of(each: Expressible) -> Meant:
        content = ends[each.content_id]
        if content.rejected:
            return Meant(content.id, left="competency_rejected")
        if (there := known.get((each.operator_iri, content.id))) is not None:
            end = leads[there]
            return Meant(content.id, known=end.id, left="competency_rejected" if end.rejected else None)
        label = competency_label(labels[content.id], lemmas[each.operator_iri].label)
        try:
            checked_label(label)
        except ValueError:
            return Meant(content.id, left="competency_unnamed")
        return Meant(content.id, label)

    return [(each, of(each)) for each in due]
