"""The alignments of a document's concepts as Curriculum-Kern 1.0 RDF (plan M3c D3; cur-kern.ttl,
cur:Alignment), in its concepts export (app/exports/concepts_rdf.py): each a node of its own that says where
it came from and who confirmed it, and beside it the short form its relation has (cur:shortcut) at the
concept. What is stated: app/exports/alignments_rows.py.
"""

from collections.abc import Sequence
from typing import Final

from rdflib import RDF, SKOS, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS

from app.domain.alignment import System
from app.exports.alignments_rows import ExportedAlignment
from app.exports.kern_rdf import CUR

# What ESCO asks of whoever uses it, word for word, as NOTICE and the README have it
ESCO_NOTICE: Final = "This service uses the ESCO classification of the European Commission."
# As the ontology writes them (cur:targetSystem, skos:example)
_SYSTEMS: Final[dict[System, str]] = {"wikidata": "Wikidata", "gnd": "GND", "esco": "ESCO"}


def names_esco(rows: Sequence[ExportedAlignment]) -> bool:
    return any(row.system == "esco" for row in rows)


def add_alignments_to(graph: Graph, rows: Sequence[ExportedAlignment]) -> None:
    """Add ``rows`` to the graph, which states their concepts already. Where one leads to ESCO, the scheme its
    concept lies in names ESCO as a source, by its notice: the concepts do, not the curriculum. An occupation
    lies in none and names it itself."""
    for row in rows:
        subject, source, target = URIRef(row.iri), URIRef(row.source), URIRef(row.target)
        graph.add((subject, RDF.type, CUR.Alignment))
        for predicate, iri in (
            (CUR.source, source), (CUR.target, target), (CUR.relation, URIRef(row.relation)),
            (CUR.origin, URIRef(row.origin)), (CUR.method, URIRef(row.method)),
            (CUR.reviewStatus, URIRef(row.review_status)),
        ):  # fmt: skip
            graph.add((subject, predicate, iri))
        graph.add((subject, CUR.targetSystem, Literal(_SYSTEMS[row.system])))
        graph.add((subject, CUR.targetVersion, Literal(row.version)))
        if row.confidence is not None:
            graph.add((subject, CUR.confidence, Literal(row.confidence)))
        if row.reviewed_by is not None:
            graph.add((subject, CUR.reviewedBy, Literal(row.reviewed_by)))
        if row.shortcut is not None:
            graph.add((source, URIRef(row.shortcut), target))
        if row.system == "esco":
            for named in list(graph.objects(source, SKOS.inScheme)) or [source]:
                graph.add((named, DCTERMS.source, Literal(ESCO_NOTICE)))
