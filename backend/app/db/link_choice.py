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
from app.db.concepts import (
    ConceptClass,
    ConceptRow,
    End,
    NewConcept,
    by_label,
    canonical,
    checked_label,
    led_to,
    propose,
)
from app.db.decompositions import MODEL, REJECTED
from app.db.link_work import Expressible, expressed, expressible
from app.domain.concepts import competency_label, label_key
from app.vocab.lookup import concept_texts

RULE: Final = CV + "orig_rule"
COMPETENCY_RULE: Final = "n1.competency"

_AMBIGUOUS = """
SELECT l.label_key, c.id FROM concept_label l JOIN concept c ON c.id = l.concept_id
WHERE l.label_key = ANY(%(keys)s) AND l.language = 'de' AND l.role = 'ambiguous'
    AND c.concept_class = %(class)s AND c.review_status_iri <> %(rejected)s
    AND ((c.home_document_id IS NULL AND NOT %(told)s) OR c.home_document_id = %(document)s)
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
    """What a label names: one ``concept``, only what the editors ``rejected`` - these concepts -, or neither
    - none, or ``several``, which a rule does not choose between: a single one where that needs a qualifier,
    or stands beside one rejected."""

    concept: UUID | None = None
    rejected: frozenset[UUID] = frozenset()
    several: frozenset[UUID] = frozenset()

    @property
    def open(self) -> bool:
        return self.concept is None and not self.rejected


async def named_by(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    keys: Collection[str],
    concept_class: ConceptClass = "content",
    *,
    confirmed_first: bool = False,
    told: bool = False,
) -> dict[str, Named]:
    """What each key names among the concepts of the class offered to the document. One is named beyond doubt
    where no other has the label, not one rejected or as an ambiguous label either, and where the label is
    not one of its own that needs a qualifier: there are others by that name then, here or not. One rejected
    that needs a qualifier has not the label alone, and is passed over. With ``confirmed_first`` the
    document's own open proposal is no other beside a confirmed concept. With ``told`` the names alone count
    that the document's readers are told (``by_label``)."""
    found = await by_label(connection, document_id, keys, told=told)
    offered = {
        key: [row for row in rows if row.concept_class == concept_class] for key, rows in found.items()
    }
    asked = {
        "keys": list(offered), "class": concept_class, "rejected": REJECTED, "document": document_id,
        "told": told,
    }  # fmt: skip
    cursor = await connection.execute(_AMBIGUOUS, asked)
    ambiguous: list[tuple[str, UUID]] = await cursor.fetchall()
    ends = await led_to(
        connection, {row.id for rows in offered.values() for row in rows} | {row for _, row in ambiguous}
    )
    others: dict[str, set[UUID]] = {key: set() for key in offered}
    for key, row in ambiguous:
        if not ends[row].rejected:
            others[key].add(ends[row].id)

    def of(key: str, rows: Sequence[ConceptRow]) -> Named:
        bare = {row.id for row in rows if not row.qualifier or label_key(row.label) != key}
        reached = {ends[row.id] for row in rows if row.id in bare or not ends[row.id].rejected}
        if reached and all(end.rejected for end in reached):
            return Named(rejected=frozenset(end.id for end in reached))
        if len(reached) == 1 and bare and others[key] <= {end.id for end in reached}:
            return Named(next(iter(reached)).id)
        return Named(several=frozenset(end.id for end in reached if not end.rejected) | others[key])

    def open_here(row: ConceptRow) -> bool:
        return row.home_document_id is not None and ends[row.id] == End(row.id, rejected=False)

    named = {key: of(key, rows) for key, rows in offered.items()}
    if confirmed_first:
        beside = {key: of(key, [row for row in rows if not open_here(row)]) for key, rows in offered.items()}
        named |= {key: name for key, name in beside.items() if name.concept is not None}
    return named


async def propose_content(
    connection: psycopg.AsyncConnection, document_id: UUID, concept: NewConcept, broader: UUID | None
) -> Named:
    """The content concept for the model's label ``concept``: the one the label names, else the document's
    proposal, lying under ``broader`` where it is made now and that stands; or what the editors rejected.
    In the caller's transaction, under the concepts' lock."""
    key = label_key(concept.label)
    named = (await named_by(connection, document_id, [key]))[key]
    if not named.open:
        return named
    made = await propose(connection, document_id, concept)
    ends = await led_to(connection, [made] if broader is None else [made, broader])
    if ends[made].rejected:
        return Named(rejected=frozenset({ends[made].id}))
    above = None if broader is None else ends.get(broader)
    if above is not None and not above.rejected:
        values = {
            "concept": made, "broader": above.id, "document": document_id, "run": concept.run_id,
            "model": MODEL,
        }  # fmt: skip
        await connection.execute(_BROADER, values)
    return Named(ends[made].id)


async def express(
    connection: psycopg.AsyncConnection, document_id: UUID, run_id: UUID, only: Collection[UUID]
) -> tuple[int, Counter[str]]:
    """Link each of these decompositions to the competency of its operator and each of its contents, by rule,
    proposed where there is none, in place of the links runs made to those of other contents. How many links
    were made, and why others were not (``Meant.left``). A proposal no link names any more stays, open:
    another decomposition may say it yet, and whether it is a competency is the editors' to say. In the
    caller's transaction, under the tree's lock, then the concepts'."""
    links, left = [], Counter[str]()
    made: dict[tuple[str, UUID], UUID] = {}
    due = await to_express(connection, document_id, only=only)
    await connection.execute("DELETE FROM concept_link WHERE id = ANY(%s)", (list(due.outdated),))
    for each, meant in due.missing:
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


@dataclass(frozen=True)
class ToExpress:
    """The competencies ``missing`` among a document's links, and the links ``outdated``, by their
    decompositions' ids: runs made them of a content that is linked no longer."""

    missing: list[tuple[Expressible, Meant]]
    outdated: dict[UUID, UUID]

    @property
    def anything(self) -> bool:
        """Whether ``express`` would change a link: what the editors rejected is settled."""
        return bool(self.outdated) or any(meant.left is None for _, meant in self.missing)

    @property
    def decompositions(self) -> list[UUID]:
        missing = [each.decomposition_id for each, _ in self.missing]
        return list(dict.fromkeys([*missing, *self.outdated.values()]))


async def to_express(
    connection: psycopg.AsyncConnection, document_id: UUID, *, only: Collection[UUID] | None = None
) -> ToExpress:
    """What of the document, or of these decompositions of it alone, ``express`` has to do. A link is of a
    content where its competency is the one that is meant, or has that content, whatever either was merged
    into since."""
    due = await _meant(connection, document_id, await expressible(connection, document_id, only=only))
    links = await expressed(connection, document_id, only=only)
    ends = await canonical(
        connection,
        {link.competency_id for link in links} | {link.content_id for link in links}
        | {each.content_id for each, _ in due} | {meant.known for _, meant in due if meant.known},
    )  # fmt: skip
    there: dict[UUID, dict[UUID, set[UUID]]] = {}  # the decomposition's links, each by what it stands for
    for link in links:
        said = there.setdefault(link.decomposition_id, {})
        said[link.link_id] = {ends[link.competency_id], ends[link.content_id]}
    missing = []
    current: set[UUID] = set()
    for each, meant in due:
        wanted = {ends[each.content_id]} | ({ends[meant.known]} if meant.known else set())
        found = {link for link, said in there.get(each.decomposition_id, {}).items() if said & wanted}
        current |= found
        if not found:
            missing.append((each, meant))
    return ToExpress(
        missing, {link.link_id: link.decomposition_id for link in links if link.link_id not in current}
    )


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
