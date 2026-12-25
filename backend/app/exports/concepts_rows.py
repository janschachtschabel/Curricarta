"""What a frozen document's concepts export states, read in one snapshot (plan M3b G1; the graph:
app/exports/concepts_rdf.py; the alignments of its concepts: app/exports/alignments_rows.py; the occupations
it trains for: app/exports/occupations_rows.py). The interpretation goes on being reviewed after the document
is frozen, so an export is of the moment it is read at, and so are its counts.

Stated are the decompositions that are not rejected, still of their statement's wording and still fit it
(app/db/interpretations.py), reviewed or not, as each says which; and of the links, which cannot say it, the
confirmed ones that lead to a confirmed concept: one merged since is followed first (app/db/concepts.py,
``canonical``), then asked. The concepts are those linked and what these need to be whole: a competency's
content and what is broader, on every step up. Every one is confirmed; a proposal, this document's or
another's, is named nowhere. Of a concept's other names the alternative ones alone are read: a hidden one may
be a wording the editors gave up, first read in a document not everyone may see (app/db/concept_names.py,
``keep_former``), and the others steer the search.

The rows are read in batches, the event loop turning between, and what is stated is made of each as it comes
(app/db/interpretations.py, ``interpreted``): a large document takes a second or two.

Others, who read the published document but do not edit it, are told what the pages show them (plan M4v A3):
of the decompositions too the confirmed alone, of what is shown of the document, and neither how much nobody
decided on yet nor who confirmed an alignment, nor how sure the model was of a decomposition, which the pages
say as a step alone (``ConceptExportRows.for_others``). An alignment has to state its number (cur-shapes.ttl,
AlignmentShape). Where the reader is not told
the wording whole nothing is read (app/exports/kern_rows.py, ``told_whole``).

No row's id is handed on, only IRIs.
"""

from collections.abc import Collection, Iterator
from dataclasses import dataclass, field, replace
from decimal import Decimal
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.concept_links import Relation
from app.db.concept_standing import CONFIRMED
from app.db.concepts import ConceptClass, canonical
from app.db.decompositions import HUMAN, PROPOSED, REJECTED
from app.db.documents import DocumentError
from app.db.interpretations import DecompositionRow, LinkRow, in_batches
from app.db.interpretations import interpreted as interpreted  # the read a test steps into here
from app.db.source_queries import Reader
from app.exports.alignments_rows import ExportedAlignments, read_alignments
from app.exports.kern_rows import Row, in_one_snapshot, told_whole
from app.exports.occupations_rows import ExportedOccupations, read_occupations

_DOCUMENT = """
SELECT d.iri, d.revision, s.rights_status FROM document d JOIN source s ON s.id = d.source_id
WHERE d.id = %s AND d.frozen_at IS NOT NULL
"""
_HOLDERS = """
SELECT id, iri, NULL FROM node WHERE document_id = %(document)s
UNION ALL SELECT id, iri, language FROM statement WHERE document_id = %(document)s
"""
# A concept merged is followed before it is asked for here; one confirmed has its IRI, a proposal none
# (migration concept, concept_confirmed_is_general)
_CONFIRMED = """
SELECT c.id, c.iri, c.concept_class, c.pref_label AS label, c.language, c.qualifier,
    c.granularity_iri AS granularity, c.operator_iri AS operator, c.content_concept_id AS content,
    ARRAY(SELECT b.broader_id FROM concept_broader b WHERE b.concept_id = c.id) AS broader
FROM concept c WHERE c.id = ANY(%s) AND c.iri IS NOT NULL
"""
_ALTERNATIVES = """
SELECT concept_id, label, language FROM concept_label WHERE role = 'alt' AND concept_id = ANY(%s)
ORDER BY concept_id, language, label
"""
_LINKED = "SELECT DISTINCT concept_id FROM concept_link WHERE document_id = %s"
_STANDING = "SELECT id, iri, review_status_iri = %s FROM concept WHERE id = ANY(%s)"


@dataclass(frozen=True)
class StatedConcept:
    """A confirmed concept, those it names by their IRIs."""

    iri: str
    concept_class: ConceptClass
    label: str
    language: str
    qualifier: str
    granularity: str | None
    operator: str | None
    content: str | None
    broader: tuple[str, ...]
    alternatives: tuple[tuple[str, str], ...]  # each with its language


@dataclass(frozen=True)
class StatedDecomposition:
    """A decomposition of the statement of this IRI, and the concepts its confirmed links lead to."""

    statement: str
    language: str  # the statement's
    action_text: str
    operator: str | None
    object_text: str | None
    condition_text: str | None
    quality_criterion: str | None
    development_qualifier: str | None
    autonomy: str | None
    knowledge_type: str | None
    competence_dimension: str | None
    origin: str
    review_status: str
    confidence: Decimal | None
    links: tuple[tuple[Relation, str], ...]


@dataclass(frozen=True)
class ConceptExportRows:
    document_iri: str
    revision: int
    decompositions: tuple[StatedDecomposition, ...]
    links: tuple[tuple[str, Relation, str], ...]  # of nodes and statements: their IRI and the concept's
    concepts: tuple[StatedConcept, ...]
    unreviewed_links: int  # left out, as nobody decided yet on the link or on its concept
    alignments: ExportedAlignments = field(default_factory=ExportedAlignments)  # of concepts and occupations
    occupations: ExportedOccupations = field(default_factory=ExportedOccupations)
    rights_status: str = "unklar"  # the entry's, by which others are told the wordings
    for_others: bool = False  # what others are told of it, not what who edits it is

    def counted(self) -> dict[str, int]:
        """What the file is made of, for its head and the answer's header: the decompositions stated that no
        person wrote, those of them nobody reviewed, the links stated, and those left out unreviewed; the
        alignments stated, those left out unreviewed, and of the stated the exact ones told as close; the
        occupations stated, and those left out unreviewed. Others are told of what is stated alone."""
        generated = [row for row in self.decompositions if row.origin != HUMAN]
        counted = {
            "generated": len(generated),
            "unreviewed": sum(row.review_status == PROPOSED for row in generated),
            "links": len(self.links) + sum(len(row.links) for row in self.decompositions),
            "unreviewed-links": self.unreviewed_links,
            "alignments": len(self.alignments.stated),
            "unreviewed-alignments": self.alignments.unreviewed,
            "exact-as-close": self.alignments.exact_as_close,
            "occupations": len(self.occupations.stated),
            "unreviewed-occupations": self.occupations.unreviewed,
        }
        if self.for_others:
            return {name: count for name, count in counted.items() if not name.startswith("unreviewed")}
        return counted


async def read_concepts(
    connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader
) -> ConceptExportRows:
    """What the export of the frozen document states as ``reader`` is told it, in one snapshot
    (app/exports/kern_rows.py, ``in_one_snapshot``). DocumentError where there is no such document they are
    told whole, or it is a draft."""
    return await in_one_snapshot(connection, lambda reading: _read(reading, document_id, reader))


async def _read(connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader) -> ConceptExportRows:
    edits = await told_whole(connection, document_id, reader)
    cursor = await connection.execute(_DOCUMENT, (document_id,))
    if (document := await cursor.fetchone()) is None:
        raise DocumentError(f"no frozen document {document_id}")
    cursor = await connection.execute(_HOLDERS, {"document": document_id})
    holders: dict[UUID, tuple[str, str]] = {}
    async for batch in in_batches(cursor):
        holders |= {row: (iri, said) for row, iri, said in batch}
    cursor = await connection.execute(_LINKED, (document_id,))
    ends = await canonical(connection, [concept for (concept,) in await cursor.fetchall()])
    cursor = await connection.execute(_STANDING, (REJECTED, list(ends.values())))
    standing: dict[UUID, tuple[str | None, bool]] = {
        concept: (iri, rejected) for concept, iri, rejected in await cursor.fetchall()
    }
    linked: set[UUID] = set()
    unreviewed = 0

    def stated(links: Collection[LinkRow]) -> Iterator[tuple[LinkRow, str]]:
        """Those of ``links`` the export states, each with its concept's IRI; the others are counted."""
        nonlocal unreviewed
        for link in filter(_stands, links):
            iri, rejected = standing[ends[link.concept_id]]
            if link.review_status == CONFIRMED and iri is not None:
                linked.add(ends[link.concept_id])
                yield link, iri
            elif not rejected:
                unreviewed += 1

    decompositions: list[StatedDecomposition] = []
    beside: set[tuple[str, Relation, str]] = set()
    async for row in interpreted(connection, document_id, reader):
        if isinstance(row, LinkRow):
            beside.update((holders[link.holder.id][0], link.relation, iri) for link, iri in stated([row]))
        elif _stands(row):
            # two links are one where their concepts were merged
            links = {(link.relation, iri) for link, iri in stated(row.links)}
            stating = _decomposition(row, *holders[row.statement_id], links)
            # not in the query, which the pages share: they tell others the number's step. It is no wording
            decompositions.append(stating if edits else replace(stating, confidence=None))
    concepts = await _concepts(connection, linked)
    occupations, trained_for = await read_occupations(connection, document_id, reader)
    iris = {each: row.iri for each, row in concepts.items()} | trained_for
    alignments = await read_alignments(connection, iris, for_others=not edits)
    return ConceptExportRows(
        document_iri=document[0],
        revision=document[1],
        decompositions=tuple(decompositions),
        links=tuple(sorted(beside)),
        concepts=tuple(sorted(concepts.values(), key=lambda concept: concept.iri)),
        unreviewed_links=unreviewed,
        alignments=alignments,
        occupations=occupations,
        rights_status=document[2],
        for_others=not edits,
    )


def _stands(row: DecompositionRow | LinkRow) -> bool:
    return row.applies and not row.stale and row.review_status != REJECTED


def _decomposition(
    row: DecompositionRow, statement: str, language: str, links: Collection[tuple[Relation, str]]
) -> StatedDecomposition:
    assert row.action_text is not None  # noqa: S101 - no reader comes here who is not told every word
    return StatedDecomposition(
        statement=statement, language=language, action_text=row.action_text, operator=row.operator_iri,
        object_text=row.object_text, condition_text=row.condition_text,
        quality_criterion=row.quality_criterion, development_qualifier=row.development_qualifier,
        autonomy=row.autonomy, knowledge_type=row.knowledge_type,
        competence_dimension=row.competence_dimension, origin=row.origin, review_status=row.review_status,
        confidence=row.confidence, links=tuple(sorted(links)),
    )  # fmt: skip


async def _concepts(
    connection: psycopg.AsyncConnection, linked: Collection[UUID]
) -> dict[UUID, StatedConcept]:
    """The confirmed ones of ``linked``, none of them merged, with those they need, by their ids."""
    found: dict[UUID, Row] = {}
    ends: dict[UUID, UUID] = {}  # what each content and broader concept named was merged into
    asked = set(linked)
    async with connection.cursor(row_factory=dict_row) as rows:
        while asked:  # a step up each time, none asked twice
            await rows.execute(_CONFIRMED, (list(asked),))
            made = {row["id"]: row for row in await rows.fetchall()}
            found |= made
            ends |= await canonical(connection, {each for row in made.values() for each in _names(row)})
            asked = {ends[each] for row in made.values() for each in _names(row)} - found.keys()
    others: dict[UUID, list[tuple[str, str]]] = {concept: [] for concept in found}
    cursor = await connection.execute(_ALTERNATIVES, (list(found),))
    for concept, label, language in await cursor.fetchall():
        if (label, language) != (found[concept]["label"], found[concept]["language"]):  # SKOS S13: not both
            others[concept].append((label, language))
    broader = _without_rings(
        {concept: {ends[each] for each in row["broader"]} & found.keys() for concept, row in found.items()}
    )
    return {
        concept: StatedConcept(
            iri=row["iri"], concept_class=row["concept_class"], label=row["label"], language=row["language"],
            qualifier=row["qualifier"], granularity=row["granularity"], operator=row["operator"],
            content=None if row["content"] is None else found[ends[row["content"]]]["iri"],
            broader=tuple(sorted(found[each]["iri"] for each in broader[concept])),
            alternatives=tuple(others[concept]),
        )
        for concept, row in found.items()
    }  # fmt: skip


def _names(row: Row) -> list[UUID]:
    return [*row["broader"], *([] if row["content"] is None else [row["content"]])]


def _without_rings(broader: dict[UUID, set[UUID]]) -> dict[UUID, set[UUID]]:
    """What is broader than each, without what lies under it itself: merged, two concepts may have come to
    be broader than each other, which says of neither what it is."""

    def above(concept: UUID) -> set[UUID]:
        reached: set[UUID] = set()
        open_ = [concept]
        while open_:
            new = broader[open_.pop()] - reached
            reached |= new
            open_ += new
        return reached

    up = {concept: above(concept) for concept in broader}
    return {concept: {each for each in ends if concept not in up[each]} for concept, ends in broader.items()}
