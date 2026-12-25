"""A frozen document's interpretation as Curriculum-Kern 1.0 RDF (plan M3b G1; cur-kern.ttl,
cur:Decomposition, cur:ContentConcept, cur:CompetencyConcept, cur:AreaConcept), beside its Kern export and
never part of it (app/exports/kern_rdf.py): what app/exports/concepts_rows.py read, its statements and nodes
only named, by the IRIs the Kern export states them under. An area stands at its nodes (cur:inArea): what lies
under them inherits it by the tree.

Each decomposition is a blank node that says where it came from, whether it was reviewed and how sure the
pipeline is of it. A concept lies in the scheme its IRI was given under, ``<base>concept/`` - read off the IRI
(app/domain/concepts.py, ``concept_iri``), so it stays with it whatever the service's base is now. What tells
homonyms apart is a concept's scope note, its label the one it has. The occupations the document trains for
stand at its specifications (app/exports/occupations_rdf.py), and the confirmed alignments to authority data
beside concepts and occupations (app/exports/alignments_rdf.py). The file's comment lines count what is
generated, and what of it nobody reviewed (``ConceptExportRows.counted``), and give ESCO's notice and the
KldB's source where the file names an entry of theirs.
"""

from rdflib import RDF, SKOS, XSD, BNode, Graph, Literal, Namespace, URIRef

from app.db.concepts import ConceptClass
from app.exports.alignments_rdf import ESCO_NOTICE, add_alignments_to, names_esco
from app.exports.concepts_rows import ConceptExportRows, StatedConcept, StatedDecomposition
from app.exports.kern_rdf import CUR, CV
from app.exports.occupations_rdf import BERUF, KLDB_SOURCE, add_occupations_to

ELEM = Namespace("https://w3id.org/wlo/curriculum/profile/early-childhood#")
_CLASSES: dict[ConceptClass, URIRef] = {
    "content": CUR.ContentConcept,
    "competency": CUR.CompetencyConcept,
    "area": CUR.AreaConcept,
}


def concepts_turtle(rows: ConceptExportRows) -> bytes:
    """The export's Turtle, its comment lines first."""
    head = _head_for_others(rows) if rows.for_others else _head(rows)
    if rows.occupations.stated:
        head += f"# KldB: {KLDB_SOURCE}\n"
    if names_esco(rows.alignments.stated):
        head += f"# {ESCO_NOTICE}\n"
    return head.encode() + concepts_graph(rows).serialize(format="turtle", encoding="utf-8")


def _head(rows: ConceptExportRows) -> str:
    counted = rows.counted()
    return (
        "# Curriculum-Kern 1.0: decompositions and concepts, generated beside the curriculum\n"
        f"# document: <{rows.document_iri}>\n"
        f"# revision: {rows.revision}\n"
        f"# generated decompositions: {counted['generated']}, not reviewed: {counted['unreviewed']}\n"
        f"# links to concepts: {counted['links']}, left out as not reviewed: {counted['unreviewed-links']}\n"
        f"# alignments to authority data: {counted['alignments']}, left out as not reviewed: "
        f"{counted['unreviewed-alignments']}\n"
        "# exact matches told as close ones, as only one of a system can hold: "
        f"{counted['exact-as-close']}\n"
        f"# occupations: {counted['occupations']}, left out as not reviewed: "
        f"{counted['unreviewed-occupations']}\n"
    )


def _head_for_others(rows: ConceptExportRows) -> str:
    """What the file of who reads the document but does not edit it says of itself (plan M4v A3): that it is
    not the whole, and by which rule - not whether anything was left out."""
    counted = rows.counted()
    return (
        "# Curriculum-Kern 1.0: decompositions and concepts, for readers of the published document\n"
        f"# document: <{rows.document_iri}>\n"
        f"# revision: {rows.revision}\n"
        "# not the whole interpretation: it holds what the editors confirmed, as the service shows a reader\n"
        f"# the wordings are in it by the rights status of their source: {rows.rights_status}\n"
        f"# generated decompositions: {counted['generated']}, links to concepts: {counted['links']}, "
        f"alignments to authority data: {counted['alignments']}, occupations: {counted['occupations']}\n"
        "# exact matches told as close ones, as only one of a system can hold: "
        f"{counted['exact-as-close']}\n"
    )


def concepts_graph(rows: ConceptExportRows) -> Graph:
    """The graph of ``rows``, its namespaces bound; empty where nothing was interpreted."""
    graph = Graph()
    for prefix, namespace in (
        ("cur", CUR), ("cv", CV), ("beruf", BERUF), ("elem", ELEM), ("skos", SKOS), ("xsd", XSD),
    ):  # fmt: skip
        graph.bind(prefix, namespace)
    for number, decomposition in enumerate(rows.decompositions):
        # labelled by the order read: the serializer sorts by it, so the same rows give the same bytes
        _decomposition(graph, BNode(f"d{number}"), decomposition)
    for holder, relation, concept in rows.links:
        graph.add((URIRef(holder), CUR[relation], URIRef(concept)))
    for stated in rows.concepts:
        _concept(graph, stated)
    add_occupations_to(graph, rows.occupations.stated)
    add_alignments_to(graph, rows.alignments.stated)
    return graph


def _decomposition(graph: Graph, subject: BNode, row: StatedDecomposition) -> None:
    graph.add((subject, RDF.type, CUR.Decomposition))
    graph.add((subject, CUR.decomposes, URIRef(row.statement)))
    for predicate, text in (
        (CUR.actionText, row.action_text), (CUR.objectText, row.object_text),
        (CUR.conditionText, row.condition_text), (CUR.qualityCriterion, row.quality_criterion),
    ):  # fmt: skip
        if text is not None:
            graph.add((subject, predicate, Literal(text)))
    if row.development_qualifier is not None:
        qualifier = Literal(row.development_qualifier, lang=row.language)
        graph.add((subject, ELEM.developmentQualifier, qualifier))
    for predicate, iri in (
        (CUR.action, row.operator), (CUR.autonomy, row.autonomy), (CUR.knowledgeType, row.knowledge_type),
        (CUR.competenceDimension, row.competence_dimension), (CUR.origin, row.origin),
        (CUR.reviewStatus, row.review_status),
    ):  # fmt: skip
        if iri is not None:
            graph.add((subject, predicate, URIRef(iri)))
    if row.confidence is not None:
        graph.add((subject, CUR.confidence, Literal(row.confidence)))
    for relation, concept in row.links:
        graph.add((subject, CUR[relation], URIRef(concept)))


def _concept(graph: Graph, row: StatedConcept) -> None:
    subject, scheme = URIRef(row.iri), URIRef(row.iri.rpartition("/")[0] + "/")
    graph.add((subject, RDF.type, _CLASSES[row.concept_class]))
    graph.add((scheme, RDF.type, SKOS.ConceptScheme))
    graph.add((subject, SKOS.inScheme, scheme))
    graph.add((subject, SKOS.prefLabel, Literal(row.label, lang=row.language)))
    for label, language in row.alternatives:
        graph.add((subject, SKOS.altLabel, Literal(label, lang=language)))
    if row.qualifier:
        graph.add((subject, SKOS.scopeNote, Literal(row.qualifier, lang=row.language)))
    for predicate, iri in (
        (CUR.granularity, row.granularity), (CUR.action, row.operator), (CUR.content, row.content),
        *((SKOS.broader, each) for each in row.broader),
    ):  # fmt: skip
        if iri is not None:
            graph.add((subject, predicate, URIRef(iri)))
