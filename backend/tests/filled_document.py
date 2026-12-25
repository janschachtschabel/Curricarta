"""The whole document (tests/api/whole_document.py) with something in every column an export reads: what no
page tells others in the columns there are for it, a proposed, a confirmed and a rejected row of every kind,
rules of the kinds that say more, and concepts that have names, a definition, a content, what is broader, and
alignments. What tests/test_page_and_export.py compares (plan M4v A3); that nothing in it is empty, and why a
column may be: tests/test_filled_document.py."""

from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.db.decompositions import PROPOSED, REJECTED
from tests.api.reading import rights
from tests.api.whole_document import DOC, Whole
from tests.db.alignment_rows import ITEM, add_alignment
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.interpretation_rows import add_link
from tests.db.l1 import CUR, CV, add_entity
from tests.db.l2 import FKF, LVL, ValueTable, add_value

CONFIRMED = CV + "rev_confirmed"
UNTOLD = "Unbekannt"  # in each column no page tells others
# the tables whose rows stay as they are once the document is frozen, as it is here
FROZEN = ("document", "node", "statement", "anchor", "extraction_unit", "specification", "frame_part",
          "rule_link", "applicability_context", "level_assignment", "time_span", "workload", "assessment",
          "placement")  # fmt: skip


@pytest.fixture
def filled(url: str, whole: Whole) -> Whole:
    """The whole document, its wording open, with what no page tells others in the columns there are for it,
    and concepts that have names, a content, what is broader, and alignments."""
    rights(url, whole, "amtlich")
    made = fill(url, whole)
    # as one MEM-Schule wrote, though none of those can be published: what is told of it is told by the query
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("ALTER TABLE document DISABLE TRIGGER USER")
        _said(connection, "document", whole.document, mem_iri=f"https://example.org/{UNTOLD}",
              mem_attribution=UNTOLD, mem_licence=f"https://example.org/licence/{UNTOLD}")  # fmt: skip
        connection.execute("ALTER TABLE document ENABLE TRIGGER USER")
    return made


def fill(url: str, whole: Whole) -> Whole:
    """The document filled, but for what an import from MEM-Schule alone has."""
    rows, document = dict(whole.rows), whole.document
    with psycopg.connect(url, autocommit=True) as connection:
        for table in FROZEN:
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
        _more_said(connection, document, rows)
        _proposals(connection, document, rows)
        _rules(connection, document, rows)
        for table in FROZEN:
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
        rows["link to a competency"] = add_link(
            connection, document, "decomposition_id", rows["decomposition"], competency, relation="expresses",
            review_status_iri=CONFIRMED, text_hash=_hash(connection, "decomposition", rows["decomposition"]),
        )  # fmt: skip
        add_alignment(connection, content, review_status_iri=CONFIRMED, reviewed_by_role="redaktion")
        add_alignment(connection, broader, target_iri=ITEM + "2", target_label="Vorgeschlagen")
        add_alignment(connection, broader, target_iri=ITEM + "3", review_status_iri=REJECTED)
        _interpreted(connection, document, rows)
    return replace(whole, rows=rows)


def _said(connection: psycopg.Connection, table: str, row: UUID, **columns: Any) -> None:
    """What the row says beside: a value of a list with its scheme, where the table names that."""
    names = ", ".join(f"{name} = %s" for name in columns)
    connection.execute(f"UPDATE {table} SET {names} WHERE id = %s", (*columns.values(), row))  # noqa: S608


def _of_a_list(column: str, scheme: str, value: str) -> dict[str, str]:
    return {f"{column}_scheme": CV + scheme, f"{column}_iri": CV + value}


def _more_said(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    """What the rows of the whole document leave open: a value in every column a value may stand in."""

    def one(kind: str) -> str:
        found = connection.execute(
            "SELECT iri FROM vocab_concept WHERE %s = ANY (types) ORDER BY iri LIMIT 1", (CUR + kind,)
        ).fetchone()
        assert found is not None
        return str(found[0])

    _said(connection, "document", document, document_type_iri=one("DocumentType"))
    _said(connection, "node", rows["node open"], code="2", code_assigned=True)
    obligation = _of_a_list("obligation", "Obligations", "obl_binding")
    _said(connection, "node", rows["node"], node_type_iri=one("NodeType"), **obligation)
    _said(connection, "statement", rows["statement"], subkind_iri=one("StatementSubkind"), **obligation)
    for name in ("statement", "rule"):
        _said(connection, "anchor", rows[f"anchor of {name}"], page_end=2)
    _said(connection, "frame_part", rows["rule"], by_hand=True)
    _said(connection, "assessment", rows["assessment"], graded=True, weight_percent=40)
    _said(connection, "applicability_context", rows["context"],
          **_of_a_list("formality", "Formalities", "form_formal"))  # fmt: skip
    _said(connection, "level_assignment", rows["level_assignment of statement"], level_to_iri=LVL + "EQF-5",
          competence_dimension_iri=FKF + "fkf-kenntnisse",
          **_of_a_list("relation", "LevelRelations", "lrel_target"),
          **_of_a_list("dimension", "LevelDimensions", "dim_qualification"))  # fmt: skip
    _said(connection, "time_span", rows["time_span of node"], rule_id="x2.zeit",
          **_of_a_list("origin", "Origins", "orig_rule"),
          **_of_a_list("time_relation", "TimeRelations", "trel_during"))  # fmt: skip
    _said(connection, "workload", rows["workload of node"], is_recommendation=True, minutes_per_unit=45,
          total=True, **_of_a_list("workload_kind", "WorkloadKinds", "wl_guidanceValue"))  # fmt: skip
    _said(connection, "placement", rows["placement"], grade_weight=2, variant_id=rows["variant"],
          variant_specification_id=rows["specification"])  # fmt: skip


def _interpreted(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    """What the concepts and the decomposition leave open, a concept merged into another, whose exact match
    the other's own contests, and what was rejected."""
    content = rows["concept"]
    _said(connection, "concept", content, definition="Wortlaut concept.definition", qualifier="Physik",
          **_of_a_list("granularity", "ContentGranularities", "gran_topic"))  # fmt: skip
    _said(connection, "decomposition", rows["decomposition"], checks=["lemma_unknown"],
          competence_dimension_iri=FKF + "fkf-kenntnisse",
          **_of_a_list("autonomy", "Autonomies", "aut_guided"),
          **_of_a_list("knowledge_type", "KnowledgeTypes", "kt_factual"))  # fmt: skip
    for table, name in (("concept_link", "link of the statement"), ("occupation_link", "occupation link")):
        _said(connection, table, rows[name], confidence=0.8)
    add_alignment(
        connection, rows["occupation of occupation link"], system="esco", review_status_iri=CONFIRMED,
        target_iri="http://data.europa.eu/esco/occupation/erfunden", target_version="1.2.0",
    )  # fmt: skip
    merged = rows["concept merged"] = add_concept(connection, None, "Strömung")
    exact = _of_a_list("relation", "AlignmentRelations", "rel_exactMatch") | {"review_status_iri": CONFIRMED}
    add_alignment(connection, content, target_iri=ITEM + "4", **exact)
    rows["alignment merged"] = add_alignment(connection, merged, target_iri=ITEM + "5", **exact)
    merge(connection, merged, content, uuid4())
    turned = add_concept(connection, document, "Verworfenes Konzept", review_status_iri=REJECTED)
    read = _hash(connection, "statement", rows["statement"])
    for name, concept, said, status in (
        ("link to what was merged", merged, "Strömung", CONFIRMED),
        ("link rejected", turned, "Verworfen", REJECTED),
    ):
        rows[name] = add_link(
            connection, document, "statement_id", rows["statement"], concept, text_hash=read,
            mention_text=said, review_status_iri=status,
        )  # fmt: skip
    occupation, link = add_entity(connection, "occupation"), add_entity(connection, "occupation_link")
    rows["occupation link rejected"] = link
    connection.execute(
        "INSERT INTO occupation (id, name, label_key, kldb_code, kldb_version)"
        " VALUES (%s, 'Verworfener Beruf', 'verworfener beruf', '99997', '2020')",
        (occupation,),
    )
    connection.execute(
        "INSERT INTO occupation_link (id, document_id, specification_id, occupation_id, mention_text,"
        " origin_scheme, origin_iri, rule_id, method_scheme, method_iri, review_status_scheme,"
        " review_status_iri) SELECT %s, document_id, specification_id, %s, 'Verworfener Beruf',"
        " origin_scheme, origin_iri, rule_id, method_scheme, method_iri, review_status_scheme, %s"
        " FROM occupation_link WHERE id = %s",
        (link, occupation, REJECTED, rows["occupation link"]),
    )


def _proposals(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    """What nobody decided on yet, of each kind the whole document has confirmed and rejected alone."""
    held: list[tuple[ValueTable, str, str]] = [
        ("workload", "node_id", "node"), ("time_span", "node_id", "node"),
        ("level_assignment", "statement_id", "statement"),
        ("applicability_context", "specification_id", "specification"), ("placement", "node_id", "node"),
    ]  # fmt: skip
    for table, column, holder in held:
        more: dict[str, Any] = {"specification_id": rows["specification"]} if table == "placement" else {}
        rows[f"{table} open"] = add_value(
            connection, table, document, column, rows[holder], position=7, review_status_iri=PROPOSED, **more
        )
    connection.execute(
        "UPDATE placement SET iri = %s, in_node_id = %s WHERE id = %s",
        (f"{DOC}/placement-open", rows["node open"], rows["placement open"]),
    )


def _rules(connection: psycopg.Connection, document: UUID, rows: dict[str, UUID]) -> None:
    """A proposed rule that has a share and a kind of requirement which are not its kind's to have, and one of
    each kind that has them."""
    told: list[tuple[str, dict[str, Any]]] = [
        ("open", {"ruleKind": "completion", "maxShare": 0.5, "requirementKind": "formal"}),
        ("recognition", {"ruleKind": "recognition", "maxShare": 0.25, "minAmount": 2, "maxAmount": 3.5}),
        ("prerequisite", {"ruleKind": "prerequisite", "requirementKind": "formal"}),
    ]
    for position, (name, content) in enumerate(told, 7):
        rule = rows[f"rule {name}"] = add_entity(connection, "frame_part")
        connection.execute(
            "INSERT INTO frame_part (id, document_id, part_kind, content, origin_scheme, origin_iri,"
            " review_status_scheme, review_status_iri, position, iri)"
            " VALUES (%s, %s, 'rules', %s, %s, %s, %s, %s, %s, %s)",
            (rule, document, Jsonb({"verbatim": f"Wortlaut Regel {name}"} | content), CV + "Origins",
             CV + "orig_source", CV + "ReviewStatuses", PROPOSED if name == "open" else CONFIRMED, position,
             f"{DOC}/rule-{name}"),
        )  # fmt: skip
    connection.execute(
        "INSERT INTO rule_link (frame_part_id, document_id, role, position, node_id)"
        " VALUES (%s, %s, 'requires', 1, %s)",
        (rows["rule prerequisite"], document, rows["node"]),
    )
    connection.execute(
        "INSERT INTO rule_link (frame_part_id, document_id, role, position, variant_id,"
        " variant_specification_id) VALUES (%s, %s, 'applies_to', 1, %s, %s)",
        (rows["rule recognition"], document, rows["variant"], rows["specification"]),
    )


def _hash(connection: psycopg.Connection, table: str, row: object) -> str:
    found = connection.execute(f"SELECT text_hash FROM {table} WHERE id = %s", (row,)).fetchone()  # noqa: S608
    assert found is not None
    return str(found[0])
