"""That a published document's files for others hold what its pages show them, neither more nor less (plan M4v
A3): the facts of kern.ttl and concepts.ttl against those of every route that reads a document, asked as an
account that has no part in it, of a document with a row of every kind - confirmed, proposed and rejected -, a
confirmed row under a rejected node, a confirmed decomposition of an older wording, and a word in each column
the pages have no field for. What remains between the two is listed here, each with its reason."""

from collections.abc import Mapping

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from rdflib import Graph, Literal

from tests.api.interpreted import editor
from tests.api.reading import (
    DOCUMENT,
    HIDDEN_WORDS,
    NODE,
    RULES,
    SPECIFICATIONS,
    STATEMENT,
    TREE,
    Header,
    at,
    client,
    rights,
    stranger,
    whole,
)
from tests.api.test_documents import url
from tests.api.whole_document import ADDRESS, Whole
from tests.filled_document import UNTOLD, filled
from tests.page_facts import CUR, Fact, stated
from tests.page_told import Told

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "filled", "stranger", "url", "whole"]  # the fixtures, shared
KERN, CONCEPTS = f"{DOCUMENT}/kern.ttl", f"{DOCUMENT}/concepts.ttl"
# what the files say and no page: (the holder's class, the property) and why
IN_THE_FILE_ALONE = {
    ("Document", "rights"): "the rights status its wordings are told by, which a file has to say of itself",
    ("Alignment", "method"): "an alignment has to state it (cur-shapes.ttl, AlignmentShape); of no document",
    ("Alignment", "confidence"): "the same: the pages tell it as a step",
    ("Alignment", "targetSystem"): "the pages have the system's short name",
    ("ContentConcept", "closeMatch"): "the alignment beside it, said once more at the concept itself",
    ("Occupation", "closeMatch"): "the same, at the occupation",
    ("Alignment", "relation closeMatch"): "one of two exact matches of a system, as STATED_OTHERWISE says",
    ("Occupation", "source"): "whom its code is of: the classification's own notice",
    (
        "any text",
        "language",
    ): "a tag (@de) at a wording, a title, a label: the pages name no language of theirs",
}
# what the pages state and the file states otherwise or not at all, though both have a place for it
STATED_OTHERWISE = {
    ("CompletionRule", "maxShare"): "a share would make it a recognition rule (app/exports/kern_rules.py)",
    ("CompletionRule", "requirementKind"): "a kind of requirement would make it a prerequisite rule",
    ("Alignment", "relation exactMatch"): "a merge brought two of one system together: only one can hold, so"
    " each is stated as a close match (app/exports/alignments_rows.py)",
}
# fields of the pages that hold nothing in the document asked, and why none can
EMPTY_FIELDS = {
    "Document.copy_of": "of a draft alone",
    "Document.at_odds": "the same",
    "Document.newer_revision": "of one another took the place of, as the map has it: test_outdated.py",
    "Document.current": "the same",
    "Document.origin_url": "of an entry nobody owns: test_a_private_import_s_address_is_told_to_nobody_else",
    "Document.supersedes": "once that is published: test_an_edition_superseded_is_named_once_it_is_published",
    "Document.extraction": "the editors' working state",
    "Document.checked_run": "the same: test_who_edits_a_document_is_told_its_last_check",
    "Tree.counts": "the same",
    "Node.findings": "the same",
    "Alignment.target_gone": "the same",
    "Occupation.name": "the editors': others have the document's own words",
    "Concept.document_id": "a proposal's, which no other account is told",
    "Concept.merged_into": "the pages of the document name what stands for it now",
    "Concept.introductions": "of an article, and in no file: test_no_export_holds_an_introduction",
}
# what the pages say and no file, by the answer's row and field
ON_THE_PAGE_ALONE = {
    "a row's id, revision and place in the service": """
        Document.id Document.source_id Document.conversion_id Document.created_at Document.wording
        Document.published_at Work.id
        Specification.revision Specification.key Variant.key Node.revision
        Statement.revision Statement.by_hand Rule.id Rule.revision Rule.by_hand
        Assessment.revision Placement.id Placement.revision Level.id Level.revision TimeSpan.id
        TimeSpan.revision Workload.id Workload.revision Context.id Context.revision Anchor.id Link.id
        Link.revision Decomposition.id Decomposition.revision Concept.id Concept.revision
        Alignment.revision OccupationLink.id OccupationLink.revision
        Interpretation.statement_id Interpretation.node_id
    """,
    "what the page is made with: the editor's state, choices and lists' labels": """
        Tree.wording Tree.editable Tree.reviewable Tree.closed Tree.specifications Rules.wording
        Rules.editable Rules.closed Rules.targets Rules.units Rules.requirement_kinds Assessments.wording
        Assessments.editable Assessments.closed Assessments.choices Assessments.kinds Specifications.wording
        Specifications.editable Specifications.closed Interpretation.wording Interpretation.labels
        Occupations.wording Occupations.directory Document.own Document.may_edit Document.may_withdraw
        Concept.labels
        Target.kind Target.label Decomposition.stale Decomposition.applies Link.stale Link.applies
    """,
    "how it stands among those published later: a file is of its document": "Document.superseded",
    "an import's from MEM-Schule, of which none can be published (migration publication)": "Document.mem",
    "for who reviews: the words of it that are not the statement's": "Decomposition.checks",
    "said by the row it names": """
        ConceptBrief.qualifier ConceptBrief.concept_class ConceptBrief.label ConceptBrief.language
        ConceptBrief.state Concept.state Trained.title Trained.field_text Assessment.parent_kind
        Specification.spec_kind Concept.language Name.language Alignment.Target.label
    """,
    "the core has no property for it": """
        Work.region Work.short_title Context.institution_text Context.target_group_text Statement.position
        Assessment.position Placement.position Occupation.version
    """,
    "the core states it at a row or a level alone": "TimeSpan.origin Workload.origin Context.origin",
    "a link is a property there: the confirmed alone are stated": """
        Link.origin Link.method Link.review_status Link.mention_text Link.confidence OccupationLink.origin
        OccupationLink.review_status OccupationLink.confidence Concept.origin
    """,
    "no text of the documents: the editors' own words, which the export does not state to anybody": """
        Concept.definition
    """,
    "a step, where the file could only say the number": "Decomposition.confidence Alignment.confidence",
}  # fmt: skip
UNTOLD_PROPERTIES = """
    legalForm documentBinding lifecycle issued validFrom validUntil supersedes SourceFile checksum scopeShare
    extractionDepth appliesTo checkedAbsent layoutMarker crossCuttingMarker targetsContent charStart charEnd
    tableCell sectionPath
"""


def told(client: TestClient, whole: Whole, header: Header) -> Told:
    """The facts of every page of the document."""

    def asked(path: str) -> object:
        answer = client.get(at(whole, path), headers=header)
        assert answer.status_code == 200, (path, answer.text)
        return answer.json()

    def concept(named: str) -> object:
        return asked(f"/api/v1/concepts/{named}")

    iri = "https://example.org/doc/ganz/"
    # what no page tells: the IRI of a specification, a variant and an occupation, and which concept merged
    # into another an alignment was made of, which gives it its IRI
    pages = Told({
        str(whole.rows["specification"]): iri + "specification", str(whole.rows["variant"]): iri + "variant",
        str(whole.rows["occupation of occupation link"]): "https://example.org/occupation/1",
        str(whole.rows["alignment merged"]): f"https://example.org/concept/{whole.rows['concept merged']}",
    })  # fmt: skip
    pages.add_document(asked(DOCUMENT))
    pages.add_specifications(asked(SPECIFICATIONS))
    pages.add_tree(asked(TREE), iri + "specification")
    pages.add_assessments(asked(f"{DOCUMENT}/assessments"))
    pages.add_rules(asked(RULES))
    for path in (STATEMENT, NODE):
        named = iri + ("statement" if path == STATEMENT else "node")
        pages.add_interpretation(named, asked(path), concept)
    for name in ("statement open", "node open"):  # with nothing confirmed
        kind = name.split()[0]
        held = f"{DOCUMENT}/interpretation/{kind}s/{whole.rows[name]}"
        pages.add_interpretation(iri + name.replace(" ", "-"), asked(held), concept)
    pages.add_occupations(asked(f"{DOCUMENT}/occupations"))
    return pages


def turtle(client: TestClient, whole: Whole, path: str, header: Header) -> str:
    answer = client.get(at(whole, path), headers=header)
    assert answer.status_code == 200, answer.text
    return answer.text


def listed(kinds: Mapping[str, str], fact: Fact) -> tuple[str, str]:
    """A fact as the lists above name it: of an alignment's relation, which it is."""
    holder, name, value = fact
    return kinds[holder], f"{name} {value.rpartition('_')[2]}" if name == "relation" else name


def test_the_export_holds_what_the_page_shows(client: TestClient, filled: Whole, stranger: Header) -> None:
    pages = told(client, filled, stranger)
    alone, otherwise = set(), set()
    for path, shown in ((KERN, pages.kern), (CONCEPTS, pages.concepts)):
        text = turtle(client, filled, path, stranger)
        graph = Graph().parse(data=text, format="turtle")
        file = stated(graph)
        kinds = {holder: kind.removeprefix(CUR) for holder, name, kind in file if name == "type"}

        # nothing the pages tell is missing, and each fact as often as there, but what is listed
        otherwise |= {listed(kinds, fact) for fact in shown - file}
        assert otherwise <= STATED_OTHERWISE.keys(), path
        # and nothing is there that they do not tell, but what is listed
        more = {listed(kinds, fact) for fact in file - shown}
        if any(isinstance(value, Literal) and value.language for value in graph.objects()):
            more.add(("any text", "language"))
        assert more <= IN_THE_FILE_ALONE.keys(), path
        alone |= more

        for word in (*HIDDEN_WORDS, UNTOLD, ADDRESS, "reviewedBy", *UNTOLD_PROPERTIES.split()):
            assert word not in text, (path, word)
        assert "Wortlaut" in text
    # the lists hold nothing that is no more so
    assert alone == IN_THE_FILE_ALONE.keys() and otherwise == STATED_OTHERWISE.keys()


def test_no_field_of_the_pages_is_left_out_of_the_files_unsaid(
    client: TestClient, filled: Whole, stranger: Header
) -> None:
    pages = told(client, filled, stranger)

    listed = {name for names in ON_THE_PAGE_ALONE.values() for name in names.split()}
    assert sorted(pages.seen.there - pages.seen.read - listed) == [], (
        "state it in the file, or say here why not"
    )
    assert sorted(listed & pages.seen.read) == []
    assert sorted(listed - pages.seen.there) == []
    # a field that is empty here is not compared: it is filled, or listed
    empty = pages.seen.met - pages.seen.there - EMPTY_FIELDS.keys()
    assert not empty, f"fill them in tests/filled_document.py: {sorted(empty)}"
    assert sorted(EMPTY_FIELDS.keys() - (pages.seen.met - pages.seen.there)) == []


@pytest.mark.parametrize("status", ["unklar", "geschuetzt"])
def test_where_the_page_tells_no_wording_there_is_no_file(
    client: TestClient, url: str, filled: Whole, stranger: Header, status: str
) -> None:
    rights(url, filled, status)

    for path in (KERN, CONCEPTS):
        answer = client.get(at(filled, path), headers=stranger)
        assert (answer.status_code, answer.json()["code"]) == (403, "wording_hidden")
        assert client.get(at(filled, path), headers=filled.header).status_code == 200


def test_what_x1_read_of_a_specification_is_the_editors(
    client: TestClient, url: str, filled: Whole, stranger: Header
) -> None:
    # stated where the editors set no context; the pages tell others of theirs alone
    with psycopg.connect(url, autocommit=True) as connection:
        for table in ("applicability_context", "specification", "level_assignment", "time_span"):
            connection.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        connection.execute("DELETE FROM applicability_context")
        connection.execute("UPDATE specification SET applicability = %s", (Jsonb({"levelText": UNTOLD}),))

    owners, others = (turtle(client, filled, KERN, header) for header in (filled.header, stranger))

    assert f'cur:levelText "{UNTOLD}"' in owners
    assert UNTOLD not in others and "cur:applicability " not in others


def test_who_edits_the_document_exports_all_of_it(
    client: TestClient, filled: Whole, stranger: Header, editor: Header
) -> None:
    # what the test above looks for is there to be found
    for header in (filled.header, editor):
        kern, concepts = (turtle(client, filled, path, header) for path in (KERN, CONCEPTS))
        assert UNTOLD in kern and ADDRESS in kern
        for name in UNTOLD_PROPERTIES.split():
            assert f"cur:{name} " in kern, name
        assert "Vorgeschlagene Zerlegung" in concepts and "reviewedBy" in concepts
