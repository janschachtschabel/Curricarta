"""A frozen document's concepts export as a graph (app/exports/concepts_rdf.py, plan M3b G1): beside the Kern
export it passes the real shapes, names the statements by their IRIs without repeating them, says of each
decomposition where it came from and whether it was reviewed, and counts both in the file's head. What is read
for it: test_concepts_rows.py."""

from dataclasses import replace
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from rdflib import RDF, SKOS, Graph, Literal, URIRef

from app.db.concept_editing import ConceptLabel, edit_concept
from app.db.decompositions import NewDecomposition
from app.db.freezing import freeze
from app.db.source_queries import SERVICE
from app.exports.concepts_rdf import ELEM, concepts_graph, concepts_turtle
from app.exports.concepts_rows import ConceptExportRows, StatedConcept, StatedDecomposition, read_concepts
from app.exports.kern_child import turtle
from app.exports.kern_rdf import CUR
from app.exports.kern_rows import read_document
from app.pipeline.shacl_child import validate_graph
from tests.db.concept_rows import OP, add_competency, add_concept
from tests.db.test_decompositions import CONFIRMED, WORDING, decomposed, sync
from tests.db.test_editing import document
from tests.db.test_freeze import BASE, DOC, checked, ready
from tests.db.test_freeze_naming import specified
from tests.db.test_nodes import CV, connection, url
from tests.exports.test_concepts_rows import linked
from tests.pipeline.test_shacl import ONTOLOGY

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with tests/db
SCHOOL = "https://w3id.org/wlo/curriculum/profile/school#"
KD = "https://w3id.org/wlo/curriculum/dimension/"
WHOLE = NewDecomposition(
    action_text="messen", object_text="Stromstärken", operator_iri=OP + "anwenden",
    condition_text="im Versuch", quality_criterion="sachgerecht", development_qualifier="zunehmend",
    autonomy=CV + "aut_guided", knowledge_type=CV + "kt_factual",
    competence_dimension=KD + "nw-subject", confidence=Decimal("0.9"),
)  # fmt: skip
STATEMENT = DOC + "/lf-1/s-1"
SCHEME = "https://example.org/concept/"


async def interpreted(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, language: str = "de"
) -> None:
    """The document frozen as the shapes ask it to be, a statement in ``language`` decomposed and linked to
    a content and a competency, its node to the content: all confirmed but the decomposition."""
    top = await ready(connection, document)
    await specified(connection, document.id, "lp")
    await connection.execute(
        "UPDATE document SET title = 'Lehrplan Physik', document_type_iri = %s WHERE id = %s",
        (SCHOOL + "dt-Lehrplan", document.id),
    )
    await connection.execute(
        "UPDATE statement SET language = %s WHERE document_id = %s AND verbatim = %s",
        (language, document.id, WORDING),
    )
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)
    await decomposed(connection, document, WORDING, WHOLE)
    topic = add_concept(sync, None, "Elektrizität", granularity_scheme=CV + "ContentGranularities",
                        granularity_iri=CV + "gran_topic")  # fmt: skip
    content = add_concept(sync, None, "Stromstärke", qualifier="Elektrik")
    await edit_concept(connection, content, 1, {"labels": [ConceptLabel("Strom", "alt")], "broader": [topic]})
    linked(sync, document, "node_id", top, content, "Optik")
    linked(sync, document, "decomposition_id", None, content)
    linked(
        sync, document, "decomposition_id", None, add_competency(sync, None, content), relation="expresses"
    )


def violations(graph: Graph) -> list[tuple[str, str | None, str]]:
    found = validate_graph(ONTOLOGY, graph)
    return [(each.shape, each.path, each.message) for each in found if each.severity == "violation"]


async def test_kern_and_concepts_together_pass_the_shapes(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    kern = turtle(await read_document(connection, document.id, SERVICE))
    concepts = concepts_turtle(await read_concepts(connection, document.id, SERVICE))

    together = Graph().parse(data=kern, format="turtle").parse(data=concepts, format="turtle")

    assert violations(together) == []
    [decomposition] = together.subjects(RDF.type, CUR.Decomposition)
    assert (decomposition, CUR.decomposes, URIRef(STATEMENT)) in together
    assert len(list(together.subjects(RDF.type, SKOS.ConceptScheme))) == 1
    # the shapes do look at it: a competency of no addressed learners is refused
    together.remove((URIRef(STATEMENT), CUR.addressee, None))
    assert "DecompositionShape" in {shape for shape, _, _ in violations(together)}


async def test_an_area_confirmed_is_exported_at_its_nodes(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    """At the node, its statements inherit it by the tree; an area nobody confirmed is counted alone."""
    await interpreted(connection, sync, document)
    [(top,)] = sync.execute("SELECT id FROM node WHERE parent_id IS NULL").fetchall()
    judging = add_concept(sync, None, "Urteilskompetenz", concept_class="area")
    proposed = add_concept(sync, document.id, "Sachkompetenz", concept_class="area")
    for area in (judging, proposed):
        linked(sync, document, "node_id", top, area, "Optik", relation="inArea")

    rows = await read_concepts(connection, document.id, SERVICE)
    graph = concepts_graph(rows)

    [stated] = graph.subjects(RDF.type, CUR.AreaConcept)
    assert list(graph.subject_objects(CUR.inArea)) == [(URIRef(DOC + "/lf-1"), stated)]
    assert (stated, SKOS.prefLabel, Literal("Urteilskompetenz", lang="de")) in graph
    assert (None, CUR.mentions, stated) not in graph
    counted = rows.counted()
    assert (counted["links"], counted["unreviewed-links"]) == (4, 1)
    kern = turtle(await read_document(connection, document.id, SERVICE))
    assert violations(graph + Graph().parse(data=kern, format="turtle")) == []


async def test_the_graph_says_what_was_read_and_only_names_the_statements(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    rows = await read_concepts(connection, document.id, SERVICE)

    graph = concepts_graph(rows)

    [decomposition] = graph.subjects(RDF.type, CUR.Decomposition)
    [competency] = graph.subjects(RDF.type, CUR.CompetencyConcept)
    [content] = graph.objects(competency, CUR.content)
    [topic] = graph.objects(content, SKOS.broader)
    assert set(graph.predicate_objects(decomposition)) == {
        (RDF.type, CUR.Decomposition), (CUR.decomposes, URIRef(STATEMENT)),
        (CUR.actionText, Literal("messen")), (CUR.action, URIRef(OP + "anwenden")),
        (CUR.objectText, Literal("Stromstärken")), (CUR.conditionText, Literal("im Versuch")),
        (CUR.qualityCriterion, Literal("sachgerecht")),
        (ELEM.developmentQualifier, Literal("zunehmend", lang="de")),
        (CUR.autonomy, URIRef(CV + "aut_guided")), (CUR.knowledgeType, URIRef(CV + "kt_factual")),
        (CUR.competenceDimension, URIRef(KD + "nw-subject")), (CUR.origin, URIRef(CV + "orig_model")),
        (CUR.reviewStatus, URIRef(CV + "rev_proposed")), (CUR.confidence, Literal(Decimal("0.9"))),
        (CUR.mentions, content), (CUR.expresses, competency),
    }  # fmt: skip
    assert set(graph.predicate_objects(content)) == {
        (RDF.type, CUR.ContentConcept), (SKOS.inScheme, URIRef(SCHEME)),
        (SKOS.prefLabel, Literal("Stromstärke", lang="de")), (SKOS.altLabel, Literal("Strom", lang="de")),
        (SKOS.scopeNote, Literal("Elektrik", lang="de")), (SKOS.broader, topic),
    }  # fmt: skip
    assert (topic, CUR.granularity, URIRef(CV + "gran_topic")) in graph
    assert (competency, CUR.action, URIRef(OP + "anwenden")) in graph
    assert list(graph.subject_objects(CUR.mentions)).count((URIRef(DOC + "/lf-1"), content)) == 1
    # named, not repeated: the Kern export states them
    assert not list(graph.predicate_objects(URIRef(STATEMENT)))
    assert {predicate for predicate, _ in graph.predicate_objects(URIRef(DOC + "/lf-1"))} == {CUR.mentions}


async def test_each_label_is_in_its_own_language(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document, language="en")
    concept = add_concept(sync, None, "current", language="en", qualifier="physics")
    names = [ConceptLabel("amperage", "alt", "en"), ConceptLabel("Strom", "alt", "de")]
    await edit_concept(connection, concept, 1, {"labels": names})
    linked(sync, document, "decomposition_id", None, concept)

    graph = concepts_graph(await read_concepts(connection, document.id, SERVICE))

    subject = URIRef(f"{SCHEME}{concept}")
    assert set(graph.objects(subject, SKOS.prefLabel)) == {Literal("current", lang="en")}
    assert set(graph.objects(subject, SKOS.altLabel)) == {
        Literal("amperage", lang="en"), Literal("Strom", lang="de"),
    }  # fmt: skip
    assert set(graph.objects(subject, SKOS.scopeNote)) == {Literal("physics", lang="en")}
    assert set(graph.objects(None, ELEM.developmentQualifier)) == {Literal("zunehmend", lang="en")}


async def test_no_urn_uuid_leaves_the_service(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    cursor = await connection.execute(
        "SELECT id::text FROM entity WHERE kind <> 'concept' UNION ALL SELECT id::text FROM account"
        " UNION ALL SELECT id::text FROM extraction_run UNION ALL SELECT name FROM account"
    )
    internal = [row for (row,) in await cursor.fetchall()]

    text = concepts_turtle(await read_concepts(connection, document.id, SERVICE)).decode()

    assert "urn:uuid:" not in text
    assert len(internal) > 5 and [each for each in internal if each in text] == []


def some_rows(*statuses: str, unreviewed_links: int = 0) -> ConceptExportRows:
    """Decompositions of these review statuses, each of a statement of its own and with a link."""
    concept = StatedConcept(SCHEME + "1", "area", "Licht", "de", "", None, None, None, (), ())
    decompositions = tuple(
        StatedDecomposition(
            f"{DOC}/s-{n}", "de", "messen", None, None, None, None, None, None, None, None,
            CV + "orig_model", status, None, (("mentions", concept.iri),),
        )
        for n, status in enumerate(statuses)
    )  # fmt: skip
    return ConceptExportRows(
        DOC, 2, decompositions, ((DOC + "/1", "mentions", concept.iri),), (concept,), unreviewed_links
    )


def test_the_head_counts_what_is_generated_and_what_nobody_reviewed() -> None:
    rows = some_rows(CV + "rev_proposed", CONFIRMED, CV + "rev_proposed", unreviewed_links=4)
    by_a_person = replace(rows.decompositions[0], origin=CV + "orig_human")

    counted = rows.counted()
    text = concepts_turtle(rows).decode()

    assert counted == {
        "generated": 3, "unreviewed": 2, "links": 4, "unreviewed-links": 4, "alignments": 0,
        "unreviewed-alignments": 0, "exact-as-close": 0, "occupations": 0, "unreviewed-occupations": 0,
    }  # fmt: skip
    assert text.splitlines()[1:8] == [
        f"# document: <{DOC}>", "# revision: 2", "# generated decompositions: 3, not reviewed: 2",
        "# links to concepts: 4, left out as not reviewed: 4",
        "# alignments to authority data: 0, left out as not reviewed: 0",
        "# exact matches told as close ones, as only one of a system can hold: 0",
        "# occupations: 0, left out as not reviewed: 0",
    ]  # fmt: skip
    other = replace(rows, decompositions=(by_a_person, *rows.decompositions[1:]))
    assert (other.counted()["generated"], other.counted()["unreviewed"]) == (2, 1)


def test_the_same_rows_give_the_same_bytes() -> None:
    rows = some_rows(*[CV + "rev_proposed"] * 12)

    assert concepts_turtle(rows) == concepts_turtle(rows)


def test_nothing_interpreted_is_an_empty_graph() -> None:
    rows = ConceptExportRows(DOC, 1, (), (), (), 0)

    text = concepts_turtle(rows).decode()

    assert len(Graph().parse(data=text, format="turtle")) == 0
    assert "# generated decompositions: 0, not reviewed: 0\n" in text
