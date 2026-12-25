"""That a published document's files for others hold what its pages show them, neither more nor less (plan M4v
A3): the facts of kern.ttl and concepts.ttl against those of every route that reads a document, asked as an
account that has no part in it, of a document with a row of every kind - confirmed, proposed and rejected -, a
confirmed row under a rejected node, a confirmed decomposition of an older wording, and a word in each column
the pages have no field for. What remains between the two is listed here, each with its reason."""

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from rdflib import Graph

from app.db.decompositions import REJECTED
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
from tests.db.alignment_rows import ITEM, add_alignment
from tests.db.concept_rows import add_competency, add_concept
from tests.db.interpretation_rows import add_link
from tests.db.l1 import CV
from tests.page_facts import CUR, stated
from tests.page_told import Told

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url", "whole"]  # the fixtures, shared
KERN, CONCEPTS = f"{DOCUMENT}/kern.ttl", f"{DOCUMENT}/concepts.ttl"
CONFIRMED = CV + "rev_confirmed"
# what the files say and no page: (the holder's class, the property) and why
IN_THE_FILE_ALONE = {
    ("Document", "rights"): "the rights status its wordings are told by, which a file has to say of itself",
    ("Alignment", "method"): "an alignment has to state it (cur-shapes.ttl, AlignmentShape); of no document",
    ("Alignment", "confidence"): "the same: the pages tell it as a step",
    ("Alignment", "targetSystem"): "the pages have the system's short name",
    ("ContentConcept", "closeMatch"): "the alignment beside it, said once more at the concept itself",
    ("Occupation", "source"): "whom its code is of: the classification's own notice",
}
# what the pages say and no file, by the answer's row and field
ON_THE_PAGE_ALONE = {
    "a row's id, revision and place in the service": """
        Document.id Document.source_id Document.conversion_id Document.created_at Document.wording Work.id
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
        Occupations.wording Occupations.directory Document.own Document.may_edit Concept.labels
        Target.kind Target.label Decomposition.stale Decomposition.applies Link.stale Link.applies
    """,
    "said by the row it names": """
        ConceptBrief.concept_class ConceptBrief.label ConceptBrief.language
        ConceptBrief.state Concept.state Trained.title Trained.field_text Assessment.parent_kind
        Specification.spec_kind Concept.language Name.language Alignment.Target.label
    """,
    "the core has no property for it": """
        Work.region Work.short_title Context.institution_text Context.target_group_text Statement.position
        Assessment.position Placement.position Occupation.version
    """,
    "the core states it at a row or a level alone": "TimeSpan.origin Workload.origin Context.origin",
    "a link is a property there: the confirmed alone are stated": """
        Link.origin Link.method Link.review_status Link.mention_text OccupationLink.origin
        OccupationLink.review_status Concept.origin
    """,
    "a step, where the file could only say the number": "Decomposition.confidence Alignment.confidence",
}  # fmt: skip
UNTOLD = "Unbekannt"  # in each column no page tells others
UNTOLD_PROPERTIES = """
    legalForm documentBinding lifecycle issued validFrom validUntil supersedes SourceFile checksum scopeShare
    extractionDepth appliesTo checkedAbsent layoutMarker crossCuttingMarker targetsContent charStart charEnd
    tableCell sectionPath
"""


@pytest.fixture
def filled(url: str, whole: Whole) -> Whole:
    """The whole document, its wording open, with what no page tells others in the columns there are for it,
    and concepts that have names, a content, what is broader, and alignments."""
    rights(url, whole, "amtlich")
    rows, document = whole.rows, whole.document
    tables = ("document", "node", "statement", "anchor", "extraction_unit")
    with psycopg.connect(url, autocommit=True) as connection:
        for table in tables:
            connection.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")  # the document is frozen
        connection.execute(
            "UPDATE document SET valid_from = '1901', valid_until = '1902', issued = '1903',"
            " legal_form_scheme = %s, legal_form_iri = %s, binding_scheme = %s, binding_iri = %s,"
            " lifecycle_scheme = %s, lifecycle_iri = %s WHERE id = %s",
            (CV + "LegalForms", CV + "lf_administrativeRegulation", CV + "DocumentBindings",
             CV + "bind_binding", CV + "Lifecycles", CV + "life_inForce", document),
        )  # fmt: skip
        connection.execute(
            "INSERT INTO extraction_unit (document_id, unit_key, node_id, statements, checked_absent)"
            " VALUES (%s, 'E1', %s, 1, %s)",
            (document, rows["node"], [CV + "dock_time"]),
        )
        connection.execute(
            "UPDATE node SET scope_share_scheme = %s, scope_share_iri = %s, extraction_depth_scheme = %s,"
            " extraction_depth_iri = %s, applies_to = %s WHERE id = %s",
            (CV + "ScopeShares", CV + "share_common", CV + "ExtractionDepths", CV + "depth_full",
             [rows["specification"]], rows["node"]),
        )  # fmt: skip
        connection.execute(
            "UPDATE statement SET details = details || %s WHERE id = %s",
            (Jsonb({"crossCuttingMarkers": [UNTOLD], "targetsContent": [2]}), rows["statement"]),
        )
        connection.execute(
            "UPDATE anchor SET char_start = 1, char_end = 5, table_cell = %s, section_path = %s"
            " WHERE document_id = %s",
            ("T9:r2c3", UNTOLD, document),
        )
        for table in tables:
            connection.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
        content = rows["concept"]
        connection.execute(
            "INSERT INTO concept_label (concept_id, role, label, label_key, language)"
            " VALUES (%s, 'alt', 'Elektrischer Strom', 'elektrischer strom', 'de'),"
            " (%s, 'hidden', 'Verworfener Name', 'verworfener name', 'de')",
            (content, content),
        )
        broader = add_concept(connection, None, "Physik")
        connection.execute(
            "INSERT INTO concept_broader (concept_id, broader_id) VALUES (%s, %s)", (content, broader)
        )
        competency = add_competency(connection, None, content)
        add_link(connection, document, "decomposition_id", rows["decomposition"], competency,
                 relation="expresses", review_status_iri=CONFIRMED,
                 text_hash=_hash(connection, "decomposition", rows["decomposition"]))  # fmt: skip
        add_alignment(connection, content, review_status_iri=CONFIRMED, reviewed_by_role="redaktion")
        add_alignment(connection, broader, target_iri=ITEM + "2", target_label="Vorgeschlagen")
        add_alignment(connection, broader, target_iri=ITEM + "3", review_status_iri=REJECTED)
    return whole


def _hash(connection: psycopg.Connection, table: str, row: object) -> str:
    found = connection.execute(f"SELECT text_hash FROM {table} WHERE id = %s", (row,)).fetchone()  # noqa: S608
    assert found is not None
    return str(found[0])


def told(client: TestClient, whole: Whole, header: Header) -> Told:
    """The facts of every page of the document."""

    def asked(path: str) -> object:
        answer = client.get(at(whole, path), headers=header)
        assert answer.status_code == 200, (path, answer.text)
        return answer.json()

    def concept(named: str) -> object:
        return asked(f"/api/v1/concepts/{named}")

    iri = "https://example.org/doc/ganz/"
    # what no page tells: the IRI of a specification, a variant and an occupation
    pages = Told({
        str(whole.rows["specification"]): iri + "specification", str(whole.rows["variant"]): iri + "variant",
        str(whole.rows["occupation of occupation link"]): "https://example.org/occupation/1",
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


def test_the_export_holds_what_the_page_shows(client: TestClient, filled: Whole, stranger: Header) -> None:
    pages = told(client, filled, stranger)
    alone = set()
    for path, shown in ((KERN, pages.kern), (CONCEPTS, pages.concepts)):
        text = turtle(client, filled, path, stranger)
        file = stated(Graph().parse(data=text, format="turtle"))
        kinds = {holder: kind.removeprefix(CUR) for holder, name, kind in file if name == "type"}

        # nothing the pages tell is missing, and each fact as often as there
        assert dict(shown - file) == {}, path
        # and nothing is there that they do not tell, but what is listed
        more = {(kinds[holder], name) for holder, name, _ in file - shown}
        assert more <= IN_THE_FILE_ALONE.keys(), path
        alone |= more

        for word in (*HIDDEN_WORDS, UNTOLD, ADDRESS, "reviewedBy", *UNTOLD_PROPERTIES.split()):
            assert word not in text, (path, word)
        assert "Wortlaut" in text
    assert alone == IN_THE_FILE_ALONE.keys()  # the list holds nothing that is no more so


def test_no_field_of_the_pages_is_left_out_of_the_files_unsaid(
    client: TestClient, filled: Whole, stranger: Header
) -> None:
    pages = told(client, filled, stranger)

    listed = {name for names in ON_THE_PAGE_ALONE.values() for name in names.split()}
    assert sorted(pages.there - pages.read - listed) == [], "state it in the file, or say here why not"
    assert sorted(listed & pages.read) == []
    assert sorted(listed - pages.there) == []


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
