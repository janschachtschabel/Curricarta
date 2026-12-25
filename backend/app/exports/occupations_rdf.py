"""The occupations a document trains for as Curriculum-Kern 1.0 RDF (plan M3c F2; cur-kern.ttl,
cur:occupation, cur:Occupation; profile/beruf.ttl, beruf:kldbCode), in its concepts export
(app/exports/concepts_rdf.py). What is stated: app/exports/occupations_rows.py. An occupation names the
source of its code; its alignments to ESCO stand beside it as a concept's do (app/exports/alignments_rdf.py).
"""

from collections.abc import Sequence
from typing import Final

from rdflib import RDF, RDFS, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS

from app.exports.kern_rdf import CUR
from app.exports.occupations_rows import StatedOccupation

BERUF: Final = Namespace("https://w3id.org/wlo/curriculum/profile/vocational#")
# What the Bundesagentur asks of whoever uses its classification
KLDB_SOURCE: Final = "© Statistik der Bundesagentur für Arbeit"


def add_occupations_to(graph: Graph, rows: Sequence[StatedOccupation]) -> None:
    for row in rows:
        subject = URIRef(row.iri)
        graph.add((URIRef(row.specification), CUR.occupation, subject))
        graph.add((subject, RDF.type, CUR.Occupation))
        graph.add((subject, BERUF.kldbCode, Literal(row.code)))
        graph.add((subject, DCTERMS.source, Literal(KLDB_SOURCE)))
        if row.label is not None:
            graph.add((subject, RDFS.label, Literal(row.label)))
