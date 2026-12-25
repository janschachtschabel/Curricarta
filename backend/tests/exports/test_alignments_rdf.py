"""The confirmed alignments in a document's concepts export (app/exports/alignments_rows.py and
alignments_rdf.py, plan M3c D3): each a cur:Alignment with its short form at the concept, passing the real
shapes beside the Kern export; what nobody confirmed is counted alone, no text of a target goes out, and
ESCO is named with its notice. The entries are invented."""

import asyncio
from collections.abc import Collection
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from rdflib import RDF, RDFS, SKOS, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS

from app.db.alignments import alignments_of
from app.db.introductions import introductions_of
from app.db.occupations import OccupationLink, occupations_of, review_occupation
from app.db.source_queries import SERVICE
from app.domain.alignment import target_iri
from app.exports import alignments_rows, concepts_rows
from app.exports.alignments_rdf import ESCO_NOTICE
from app.exports.concepts_rdf import concepts_graph, concepts_turtle
from app.exports.concepts_rows import read_concepts
from app.exports.kern_child import turtle
from app.exports.kern_rdf import CUR
from app.exports.kern_rows import read_document
from app.exports.occupations_rdf import BERUF, KLDB_SOURCE
from app.pipeline.shacl_child import validate_graph
from tests.db.alignment_rows import add_alignment
from tests.db.authority_rows import entry, release
from tests.db.concept_rows import add_concept, merge
from tests.db.occupation_rows import BASE, FALTER, a_link, specification
from tests.db.test_decompositions import CONFIRMED, REJECTED, sync
from tests.db.test_editing import document
from tests.db.test_freeze import DOC
from tests.db.test_nodes import CV, connection, url
from tests.exports.test_concepts_rdf import SCHEME, interpreted
from tests.pipeline.test_shacl import ONTOLOGY

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with tests/db
ITEM, OTHER = (target_iri("wikidata", f"Q90000000{number}") for number in (1, 2))
RECORD = target_iri("gnd", "900000001")
SKILL = "http://data.europa.eu/esco/skill/00000000-0000-4000-8000-000000000001"
EXACT, CLOSE = CV + "rel_exactMatch", CV + "rel_closeMatch"
REPOSITORY = Path(__file__).resolve().parents[3]


def the(sync: psycopg.Connection, label: str) -> UUID:
    """The one concept of this label."""
    [(concept,)] = sync.execute("SELECT id FROM concept WHERE pref_label = %s", (label,)).fetchall()
    return UUID(str(concept))


def confirmed(sync: psycopg.Connection, source: UUID, target: str, **columns: Any) -> UUID:
    values = {"target_iri": target, "review_status_iri": CONFIRMED, "reviewed_by_role": "redaktion"}
    return add_alignment(sync, source, **values | columns)


def by_hand(sync: psycopg.Connection, source: UUID, target: str, **columns: Any) -> UUID:
    values = {"origin_iri": CV + "orig_human", "method_iri": CV + "meth_manual", "confidence": None}
    return confirmed(sync, source, target, **values | columns)


def counts(rows: concepts_rows.ConceptExportRows) -> tuple[int, int, int]:
    counted = rows.counted()
    return counted["alignments"], counted["unreviewed-alignments"], counted["exact-as-close"]


async def test_kern_concepts_and_alignments_together_pass_the_shapes(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    kern = Graph().parse(data=turtle(await read_document(connection, document.id, SERVICE)), format="turtle")
    before = kern + concepts_graph(await read_concepts(connection, document.id, SERVICE))
    content, competency = the(sync, "Stromstärke"), the(sync, "Stromstärke anwenden")
    by_hand(sync, content, ITEM, relation_iri=EXACT)
    confirmed(sync, content, RECORD, system="gnd")
    confirmed(sync, competency, SKILL, system="esco")

    told = concepts_turtle(await read_concepts(connection, document.id, SERVICE))
    after = kern + Graph().parse(data=told, format="turtle")

    def found(graph: Graph) -> list[tuple[str, str, str | None, str]]:
        return sorted(
            (each.severity, each.shape, each.path or "", each.message)
            for each in validate_graph(ONTOLOGY, graph)
        )

    assert len(list(after.subjects(RDF.type, CUR.Alignment))) == 3
    assert found(after) == found(before)
    assert "violation" not in {severity for severity, *_ in found(after)}
    # the shapes do look at them: one of no method is refused
    after.remove((None, CUR.method, None))
    assert "AlignmentShape" in {shape for _, shape, *_ in found(after)}


async def test_an_alignment_says_what_was_confirmed(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    content, topic = the(sync, "Stromstärke"), the(sync, "Elektrizität")
    chosen = confirmed(sync, content, ITEM)
    set_by_hand = by_hand(sync, topic, RECORD, system="gnd", relation_iri=EXACT)  # one only named as broader

    rows = await read_concepts(connection, document.id, SERVICE)
    graph = concepts_graph(rows)

    base = "https://example.org/alignment/"
    assert set(graph.subjects(RDF.type, CUR.Alignment)) == {
        URIRef(f"{base}{chosen}"), URIRef(f"{base}{set_by_hand}"),
    }  # fmt: skip
    assert set(graph.predicate_objects(URIRef(f"{base}{chosen}"))) == {
        (RDF.type, CUR.Alignment), (CUR.source, URIRef(f"{SCHEME}{content}")), (CUR.target, URIRef(ITEM)),
        (CUR.relation, URIRef(CLOSE)), (CUR.origin, URIRef(CV + "orig_model")),
        (CUR.method, URIRef(CV + "meth_llmChoice")), (CUR.reviewStatus, URIRef(CONFIRMED)),
        (CUR.confidence, Literal(Decimal("0.5"))), (CUR.targetSystem, Literal("Wikidata")),
        (CUR.targetVersion, Literal("2026-12-01")), (CUR.reviewedBy, Literal("redaktion")),
    }  # fmt: skip
    # a person's word has no confidence
    assert graph.value(URIRef(f"{base}{set_by_hand}"), CUR.confidence) is None
    assert graph.value(URIRef(f"{base}{set_by_hand}"), CUR.targetSystem) == Literal("GND")
    assert counts(rows) == (2, 0, 0)


async def test_a_shortcut_stands_only_with_its_alignment(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    content = the(sync, "Stromstärke")
    by_hand(sync, content, ITEM, relation_iri=EXACT)
    confirmed(sync, content, RECORD, system="gnd", relation_iri=CV + "rel_broadMatch")
    # a relation the ontology gives no short form
    by_hand(sync, content, OTHER, relation_iri=CV + "rel_noCorrespondence")
    add_alignment(sync, content, target_iri=target_iri("wikidata", "Q900000003"))

    graph = concepts_graph(await read_concepts(connection, document.id, SERVICE))

    subject = URIRef(f"{SCHEME}{content}")
    assert {
        (predicate, value) for predicate, value in graph.predicate_objects(subject)
        if str(value) in {ITEM, OTHER, RECORD} or str(predicate).endswith("Match")
    } == {(SKOS.exactMatch, URIRef(ITEM)), (SKOS.broadMatch, URIRef(RECORD))}  # fmt: skip
    assert set(graph.objects(None, CUR.target)) == {URIRef(ITEM), URIRef(OTHER), URIRef(RECORD)}


async def test_a_proposal_is_counted_and_not_exported(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    content = the(sync, "Stromstärke")
    confirmed(sync, content, ITEM)
    add_alignment(sync, content, target_iri=OTHER)
    # turned down, it waits for nobody; nor does one of a concept the export does not name
    add_alignment(sync, content, system="gnd", target_iri=RECORD, review_status_iri=REJECTED)
    add_alignment(sync, add_concept(sync, None, "Nicht genannt"))

    rows = await read_concepts(connection, document.id, SERVICE)
    text = concepts_turtle(rows).decode()

    assert counts(rows) == (1, 1, 0)
    assert "# alignments to authority data: 1, left out as not reviewed: 1\n" in text
    targets = Graph().parse(data=text, format="turtle").objects(None, CUR.target)
    assert list(targets) == [URIRef(ITEM)]
    assert "Q900000002" not in text and "d-nb.info" not in text


async def test_a_merged_concept_s_alignments_stand_at_the_concept_named(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    content = the(sync, "Stromstärke")
    # confirmed under another base than the service has now
    merged = add_concept(sync, None, "Stromfluss", iri="https://alt.example.org/concept/frueher")
    own = confirmed(sync, merged, ITEM)
    merge(sync, merged, content, UUID(int=1))

    graph = concepts_graph(await read_concepts(connection, document.id, SERVICE))

    # the alignment keeps the name it had before the merge
    [alignment] = graph.subjects(RDF.type, CUR.Alignment)
    assert alignment == URIRef(f"https://alt.example.org/alignment/{own}")
    assert graph.value(alignment, CUR.source) == URIRef(f"{SCHEME}{content}")
    assert (URIRef(f"{SCHEME}{content}"), SKOS.closeMatch, URIRef(ITEM)) in graph
    assert "frueher" not in graph.serialize(format="turtle")


async def test_two_exact_matches_a_merge_brought_together_are_both_close(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    content, merged = the(sync, "Stromstärke"), add_concept(sync, None, "Stromfluss")
    by_hand(sync, content, ITEM, relation_iri=EXACT)
    by_hand(sync, merged, OTHER, relation_iri=EXACT)
    by_hand(sync, merged, RECORD, system="gnd", relation_iri=EXACT)  # the only one of its system
    apart = await read_concepts(connection, document.id, SERVICE)
    merge(sync, merged, content, UUID(int=1))
    stored = sync.execute("SELECT * FROM alignment ORDER BY id").fetchall()

    rows = await read_concepts(connection, document.id, SERVICE)
    graph = concepts_graph(rows)

    assert (counts(apart), counts(rows)) == ((1, 0, 0), (3, 0, 2))
    subject = URIRef(f"{SCHEME}{content}")
    assert set(graph.objects(subject, SKOS.closeMatch)) == {URIRef(ITEM), URIRef(OTHER)}
    assert set(graph.objects(subject, SKOS.exactMatch)) == {URIRef(RECORD)}
    assert {
        (graph.value(each, CUR.target), graph.value(each, CUR.relation))
        for each in graph.subjects(RDF.type, CUR.Alignment)
    } == {(URIRef(ITEM), URIRef(CLOSE)), (URIRef(OTHER), URIRef(CLOSE)), (URIRef(RECORD), URIRef(EXACT))}
    assert "# exact matches told as close ones, as only one of a system can hold: 2\n" in (
        concepts_turtle(rows).decode()
    )
    assert sync.execute("SELECT * FROM alignment ORDER BY id").fetchall() == stored


@pytest.mark.parametrize("target, stated", [(ITEM, set()), (OTHER, {OTHER})], ids=["same", "another"])
async def test_a_rejection_at_a_merged_concept_counts_for_no_exact_match(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    target: str,
    stated: set[str],
) -> None:
    # the target rejected at the concept named is confirmed at the merged one, or another there is
    await interpreted(connection, sync, document)
    content, merged = the(sync, "Stromstärke"), add_concept(sync, None, "Stromfluss")
    by_hand(sync, content, ITEM, relation_iri=EXACT, review_status_iri=REJECTED)
    by_hand(sync, merged, target, relation_iri=EXACT)
    merge(sync, merged, content, UUID(int=1))

    rows = await read_concepts(connection, document.id, SERVICE)

    graph = concepts_graph(rows)
    assert {str(each) for each in graph.objects(None, CUR.target)} == stated
    assert {str(each) for each in graph.objects(None, SKOS.exactMatch)} == stated
    assert counts(rows) == (len(stated), 0, 0)


async def test_the_alignments_are_read_in_slices_between_which_the_loop_turns(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # counted, not timed; three concepts are named, and one merged into the first of them
    await interpreted(connection, sync, document)
    content, merged = the(sync, "Stromstärke"), add_concept(sync, None, "Stromfluss")
    by_hand(sync, content, ITEM, relation_iri=EXACT)
    by_hand(sync, merged, OTHER, relation_iri=EXACT)
    by_hand(sync, the(sync, "Elektrizität"), ITEM, relation_iri=EXACT)
    add_alignment(sync, the(sync, "Stromstärke anwenden"), system="esco", target_iri=SKILL)
    merge(sync, merged, content, UUID(int=1))
    whole = await read_concepts(connection, document.id, SERVICE)
    slices: list[int] = []
    turned: list[int] = []

    async def told(connection: psycopg.AsyncConnection, concepts: Collection[UUID]) -> Any:
        found = await alignments_of(connection, concepts)
        asyncio.get_running_loop().call_soon(turned.append, len(slices))
        assert len(turned) == len(slices)  # the one before has had its turn
        slices.append(len(concepts))
        return found

    monkeypatch.setattr(alignments_rows, "SLICE", 1)
    monkeypatch.setattr(alignments_rows, "alignments_of", told)

    sliced = await read_concepts(connection, document.id, SERVICE)

    assert slices == [1, 1, 1]
    assert (counts(whole), sliced) == ((3, 1, 2), whole)


async def test_no_label_of_a_target_leaves_the_service(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    confirmed(sync, the(sync, "Stromstärke anwenden"), SKILL, system="esco",
              target_label="Erfundene Fertigkeit", rationale="Erfundene Begründung")  # fmt: skip

    text = concepts_turtle(await read_concepts(connection, document.id, SERVICE)).decode()

    assert SKILL.rpartition("/")[2] in text
    assert "Erfundene" not in text


async def test_the_esco_notice_stands_where_esco_is_named(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    content, competency = the(sync, "Stromstärke"), the(sync, "Stromstärke anwenden")
    confirmed(sync, content, ITEM)
    skill = add_alignment(sync, competency, system="esco", target_iri=SKILL)

    # a proposal names no ESCO in the file
    without = concepts_turtle(await read_concepts(connection, document.id, SERVICE)).decode()
    sync.execute("UPDATE alignment SET review_status_iri = %s WHERE id = %s", (CONFIRMED, skill))
    named = concepts_turtle(await read_concepts(connection, document.id, SERVICE)).decode()

    assert ESCO_NOTICE not in without
    head = [line for line in named.splitlines() if line.startswith("#")]
    assert f"# {ESCO_NOTICE}" in head
    graph = Graph().parse(data=named, format="turtle")
    # of the concepts, not of the document: the curriculum was not made from ESCO
    assert list(graph.subject_objects(DCTERMS.source)) == [(URIRef(SCHEME), Literal(ESCO_NOTICE))]
    assert (URIRef(DOC), DCTERMS.source, None) not in graph


@pytest.mark.parametrize("name", ["NOTICE", "README.md"])
@pytest.mark.parametrize("notice", [ESCO_NOTICE, KLDB_SOURCE], ids=["esco", "kldb"])
def test_the_notice_is_the_one_the_repository_gives(name: str, notice: str) -> None:
    text = " ".join((REPOSITORY / name).read_text(encoding="utf-8").split())

    assert (notice in text) is True  # no diff of the file where it is not


def says(sync: psycopg.Connection, title: str, field_text: str | None = None) -> None:
    """The specification's texts as an editor left them before the document was frozen, which keeps them."""
    sync.execute("ALTER TABLE specification DISABLE TRIGGER USER")
    sync.execute("UPDATE specification SET title = %s, field_text = %s", (title, field_text))
    sync.execute("ALTER TABLE specification ENABLE TRIGGER USER")


async def trained(connection: psycopg.AsyncConnection, document: Any, mention: str | None) -> OccupationLink:
    """The frozen document's specification linked to the occupation by its words ``mention``, confirmed."""
    cursor = await connection.execute("SELECT id FROM specification WHERE document_id = %s", (document.id,))
    [(of,)] = await cursor.fetchall()
    link = await a_link(connection, document.id, of)
    await connection.execute("UPDATE occupation_link SET mention_text = %s WHERE id = %s", (mention, link))
    await review_occupation(connection, document.id, link, CONFIRMED, revision=1, base=BASE)
    [made] = await occupations_of(connection, document.id, SERVICE)
    return made


async def test_the_export_names_the_occupation_in_the_document_s_words(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    says(sync, "Plan Glimmerfalterin")
    link = await trained(connection, document, "Glimmerfalterin")
    target = "http://data.europa.eu/esco/occupation/00000000-0000-4000-8000-000000000001"
    confirmed(sync, link.occupation_id, target, system="esco", target_label="Erfundener Beruf")
    kern = Graph().parse(data=turtle(await read_document(connection, document.id, SERVICE)), format="turtle")

    rows = await read_concepts(connection, document.id, SERVICE)
    text = concepts_turtle(rows).decode()
    graph = Graph().parse(data=text, format="turtle")

    occupation = URIRef(f"{BASE}occupation/{link.occupation_id}")
    [specification] = kern.objects(URIRef(DOC), CUR.represents)
    assert set(graph.subject_objects(CUR.occupation)) == {(specification, occupation)}
    assert set(graph.predicate_objects(occupation)) == {
        (RDF.type, CUR.Occupation), (BERUF.kldbCode, Literal(FALTER.code)),
        (RDFS.label, Literal("Glimmerfalterin")), (SKOS.closeMatch, URIRef(target)),
        (DCTERMS.source, Literal(KLDB_SOURCE)), (DCTERMS.source, Literal(ESCO_NOTICE)),
    }  # fmt: skip
    [alignment] = graph.subjects(RDF.type, CUR.Alignment)
    assert graph.value(alignment, CUR.source) == occupation
    assert str(alignment).startswith(f"{BASE}alignment/")
    # neither the directory's word for it nor ESCO's; both sources are named in the head
    assert FALTER.name not in text and "Erfundener" not in text
    head = [line for line in text.splitlines() if line.startswith("#")]
    assert f"# {ESCO_NOTICE}" in head and f"# KldB: {KLDB_SOURCE}" in head
    counted = rows.counted()
    assert (counted["occupations"], counted["unreviewed-occupations"], counted["alignments"]) == (1, 0, 1)
    severities = {each.severity for each in validate_graph(ONTOLOGY, kern + graph)}
    assert "violation" not in severities


async def test_words_the_document_has_no_more_are_no_label(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    says(sync, "Plan Glimmerfalterin")
    link = await trained(connection, document, "Glimmerfalterin")
    occupation = URIRef(f"{BASE}occupation/{link.occupation_id}")

    async def told() -> tuple[object, object]:
        graph = concepts_graph(await read_concepts(connection, document.id, SERVICE))
        return graph.value(occupation, RDFS.label), graph.value(occupation, BERUF.kldbCode)

    label, code = Literal("Glimmerfalterin"), Literal(FALTER.code)
    assert await told() == (label, code)
    says(sync, "Plan Lichttechnik")
    assert await told() == (None, code)
    # in either text
    says(sync, "Plan Lichttechnik", "Glimmerfalterin")
    assert await told() == (label, code)


async def test_an_occupation_named_in_two_ways_has_one_label(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    # the first of the specifications, by their keys, that says it: not the one linked first
    other = await specification(connection, document.id, "Glimmerfalter", key="zz")
    none = await specification(connection, document.id, "Lichttechnik", key="aa")
    await interpreted(connection, sync, document)
    says(sync, "Plan Glimmerfalterin")
    sync.execute("ALTER TABLE specification DISABLE TRIGGER USER")
    sync.execute(
        "UPDATE specification SET title = 'Plan', field_text = 'Glimmerfalter' WHERE id = %s", (other,)
    )
    sync.execute("UPDATE specification SET title = 'Plan' WHERE id = %s", (none,))
    sync.execute("ALTER TABLE specification ENABLE TRIGGER USER")
    [(first,)] = sync.execute("SELECT id FROM specification WHERE key = 'lp'").fetchall()
    for of, mention in ((other, "Glimmerfalter"), (first, "Glimmerfalterin"), (none, None)):
        link = await a_link(connection, document.id, of)
        sync.execute("UPDATE occupation_link SET mention_text = %s WHERE id = %s", (mention, link))
        await review_occupation(connection, document.id, link, CONFIRMED, revision=1, base=BASE)

    graph = concepts_graph(await read_concepts(connection, document.id, SERVICE))

    assert len(list(graph.subject_objects(CUR.occupation))) == 3
    assert list(graph.objects(None, BERUF.kldbCode)) == [Literal(FALTER.code)]
    [occupation] = graph.subjects(RDF.type, CUR.Occupation)
    assert list(graph.objects(occupation, RDFS.label)) == [Literal("Glimmerfalterin")]


async def test_an_occupation_nobody_confirmed_is_counted_alone(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    link = await trained(connection, document, None)

    # a word the document does not say is not made up for it
    graph = concepts_graph(await read_concepts(connection, document.id, SERVICE))
    occupation = URIRef(f"{BASE}occupation/{link.occupation_id}")
    assert (occupation, RDF.type, CUR.Occupation) in graph
    assert graph.value(occupation, RDFS.label) is None

    for status, unreviewed in (("rev_proposed", 1), ("rev_rejected", 0)):
        sync.execute("UPDATE occupation_link SET review_status_iri = %s", (CV + status,))
        rows = await read_concepts(connection, document.id, SERVICE)
        text = concepts_turtle(rows).decode()
        counted = rows.counted()
        assert (counted["occupations"], counted["unreviewed-occupations"]) == (0, unreviewed)
        assert f"# occupations: 0, left out as not reviewed: {unreviewed}\n" in text
        assert "occupation/" not in text and KLDB_SOURCE not in text


async def test_a_target_that_is_no_iri_is_left_out(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await interpreted(connection, sync, document)
    content = the(sync, "Stromstärke")
    broken = confirmed(sync, content, "http://www.wikidata.org/entity/Q9> <urn:x> <urn:y")
    confirmed(sync, content, ITEM)

    rows = await read_concepts(connection, document.id, SERVICE)

    graph = Graph().parse(data=concepts_turtle(rows), format="turtle")
    assert list(graph.objects(None, CUR.target)) == [URIRef(ITEM)]
    assert counts(rows) == (1, 0, 0)
    assert [str(broken) in record.getMessage() for record in caplog.records] == [True]


async def test_no_export_holds_an_introduction(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    confirmed(sync, the(sync, "Stromstärke"), ITEM)

    async def exported() -> tuple[bytes, bytes]:
        return (
            concepts_turtle(await read_concepts(connection, document.id, SERVICE)),
            turtle(await read_document(connection, document.id, SERVICE)),
        )

    before = await exported()
    article = entry("Q900000001", "Glimmer", kind="article", description="Es glimmt.")
    await release(connection, "wikipedia", article)

    assert set(await introductions_of(connection, ["Q900000001"])) == {"Q900000001"}
    assert await exported() == before


async def test_kern_ttl_is_the_same_before_and_after(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await interpreted(connection, sync, document)
    before = turtle(await read_document(connection, document.id, SERVICE))
    confirmed(sync, the(sync, "Stromstärke"), ITEM)

    assert counts(await read_concepts(connection, document.id, SERVICE)) == (1, 0, 0)
    assert turtle(await read_document(connection, document.id, SERVICE)) == before
