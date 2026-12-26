"""A frozen document stays as it was written (migration freeze; plan M1 9.6, Paket 9b H1): the database
refuses every change to its nodes, statements and their addressees, anchors and their blocks, frame parts and
the links of rules, specifications and their variants, its profile and its values (workloads, time spans,
levels, applicability contexts), its assessments and what they assess, its placements and their values, and to
the document's own row but its rights status; a document not frozen changes as before. One draft at most is
open under an IRI, and what a statement's origin and run said of a hand-written one before is kept as its own
mark."""

import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.migrate import MIGRATIONS, migrate
from tests.db.l1 import (
    CV,
    add_conversion,
    add_document,
    add_entity,
    add_node,
    add_run,
    add_specification,
    add_statement,
    add_variant,
    seed_vocabulary,
)
from tests.db.l2 import add_value, seed_l2_vocabulary

pytestmark = pytest.mark.pg

FROZEN = "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s"
IRI = "https://example.org/doc/de/amt/lehrplan/2024"


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_l2_vocabulary(opened)
        yield opened


def filled(connection: psycopg.Connection, of: dict[str, uuid.UUID] | None = None) -> dict[str, Any]:
    """A document with one row of every kind it holds: a node with a statement, anchors with a block, a
    frame part, a specification with a variant, its profile, a workload with its period and a level - of the
    conversion ``of``, else of one of its own."""
    made: dict[str, Any] = dict(of or add_conversion(connection))
    document = made["document"] = add_document(connection, made)
    made["node"] = add_node(connection, document)
    made["statement"] = add_statement(connection, document, made["node"])
    made["anchor"] = add_entity(connection, "anchor")
    connection.execute(
        "INSERT INTO anchor (id, document_id, conversion_id, node_id, page_start) VALUES (%s, %s, %s, %s, 1)",
        (made["anchor"], document, made["conversion"], made["node"]),
    )
    connection.execute(
        "INSERT INTO anchor_block (anchor_id, conversion_id, block_id) VALUES (%s, %s, 'p1-b1')",
        (made["anchor"], made["conversion"]),
    )
    made["frame_part"] = add_entity(connection, "frame_part")
    connection.execute(
        "INSERT INTO frame_part (id, document_id, part_kind, content, origin_scheme, origin_iri,"
        " review_status_scheme, review_status_iri, position)"
        " VALUES (%s, %s, 'operators', '{}', %s, %s, %s, %s, 1)",
        (made["frame_part"], document, CV + "Origins", CV + "orig_source", CV + "ReviewStatuses",
         CV + "rev_proposed"),
    )  # fmt: skip
    made["specification"] = add_specification(connection, document)
    made["variant"] = add_variant(connection, made["specification"])
    connection.execute("INSERT INTO document_profile (document_id) VALUES (%s)", (document,))
    made["workload"] = add_value(connection, "workload", document, "node_id", made["node"])
    made["time_span"] = add_value(connection, "time_span", document, "workload_id", made["workload"])
    made["level_assignment"] = add_value(
        connection, "level_assignment", document, "statement_id", made["statement"]
    )
    made["applicability_context"] = add_value(
        connection, "applicability_context", document, "specification_id", made["specification"]
    )
    connection.execute(
        "INSERT INTO rule_link (frame_part_id, document_id, role, position, node_id)"
        " VALUES (%s, %s, 'option', 1, %s)",
        (made["frame_part"], document, made["node"]),
    )
    made["assessment"] = add_value(
        connection, "assessment", document, "specification_id", made["specification"]
    )
    connection.execute(
        "INSERT INTO assessment_target (document_id, assessment_id, node_id, position)"
        " VALUES (%s, %s, %s, 1)",
        (document, made["assessment"], made["node"]),
    )
    made["placement"] = add_value(
        connection, "placement", document, "node_id", made["node"], specification_id=made["specification"]
    )
    made["placement_span"] = add_value(connection, "time_span", document, "placement_id", made["placement"])
    return made


# Each a change to one table of the document's rows: a statement's own, and what it is passed
CHANGES = {
    "node added": (
        "INSERT INTO node (id, document_id, position, function_scheme, function_iri, origin_scheme,"
        " origin_iri, review_status_scheme, review_status_iri) SELECT %(entity_node)s, %(document)s, 2,"
        " function_scheme, function_iri, origin_scheme, origin_iri, review_status_scheme, review_status_iri"
        " FROM node WHERE id = %(node)s"
    ),
    "node changed": "UPDATE node SET original_title = 'Neu' WHERE id = %(node)s",
    "node taken away": "DELETE FROM node WHERE id = %(node)s",
    "statement changed": "UPDATE statement SET lead_in = 'Die' WHERE id = %(statement)s",
    "statement taken away": "DELETE FROM statement WHERE id = %(statement)s",
    "addressee added": (
        "INSERT INTO statement_addressee (statement_id, addressee_scheme, addressee_iri)"
        " VALUES (%(statement)s, %(addressees)s, %(teacher)s)"
    ),
    "addressee taken away": "DELETE FROM statement_addressee WHERE statement_id = %(statement)s",
    "anchor changed": "UPDATE anchor SET printed_page = '7' WHERE id = %(anchor)s",
    "anchor taken away": "DELETE FROM anchor WHERE id = %(anchor)s",
    "block taken away": "DELETE FROM anchor_block WHERE anchor_id = %(anchor)s",
    "block added": (
        "INSERT INTO anchor_block (anchor_id, conversion_id, block_id)"
        " VALUES (%(anchor)s, %(conversion)s, 'p2-b1')"
    ),
    "frame part changed": "UPDATE frame_part SET content = '{\"a\": 1}' WHERE id = %(frame_part)s",
    "specification changed": "UPDATE specification SET title = 'Neu' WHERE id = %(specification)s",
    "specification revised": "UPDATE specification SET revision = revision + 1 WHERE id = %(specification)s",
    # an IRI it lacks alone is what it may take (python -m app.db.name_frozen): never with another change
    "specification named and changed": (
        "UPDATE specification SET iri = 'https://example.org/d/spec/a', title = 'Neu'"
        " WHERE id = %(specification)s"
    ),
    "variant changed": "UPDATE variant SET label = 'Neu' WHERE id = %(variant)s",
    "variant named and changed": (
        "UPDATE variant SET iri = 'https://example.org/d/spec/a/variant/b', label = 'Neu'"
        " WHERE id = %(variant)s"
    ),
    "variant taken away": "DELETE FROM variant WHERE id = %(variant)s",
    "profile changed": "UPDATE document_profile SET new_terms = '[1]' WHERE document_id = %(document)s",
    "frame part named and changed": (
        "UPDATE frame_part SET iri = 'https://example.org/d/rule-1', by_hand = true WHERE id = %(frame_part)s"
    ),
    "rule link added": (
        "INSERT INTO rule_link (frame_part_id, document_id, role, position, statement_id)"
        " VALUES (%(frame_part)s, %(document)s, 'option', 2, %(statement)s)"
    ),
    "rule link changed": "UPDATE rule_link SET position = 3 WHERE frame_part_id = %(frame_part)s",
    "rule link taken away": "DELETE FROM rule_link WHERE frame_part_id = %(frame_part)s",
    **{
        f"{table} {name}": query.format(table=table)
        for table in ("workload", "time_span", "level_assignment", "applicability_context")
        for name, query in (
            # a copy of the row at the next position, under an entity of its own
            (
                "added",
                "INSERT INTO {table} SELECT (jsonb_populate_record(NULL::{table}, to_jsonb(t)"
                " || jsonb_build_object('id', %(entity_{table})s::uuid, 'position', 2))).*"
                " FROM {table} t WHERE id = %({table})s",
            ),
            ("changed", "UPDATE {table} SET position = 3 WHERE id = %({table})s"),
            ("taken away", "DELETE FROM {table} WHERE id = %({table})s"),
        )
    },
    # an assessment and what it assesses (plan M3a J)
    **{
        f"assessment {name}": query.format(table="assessment")
        for name, query in (
            (
                "added",
                "INSERT INTO {table} SELECT (jsonb_populate_record(NULL::{table}, to_jsonb(t)"
                " || jsonb_build_object('id', %(entity_{table})s::uuid, 'position', 2))).*"
                " FROM {table} t WHERE id = %({table})s",
            ),
            ("changed", "UPDATE {table} SET label = 'Neu' WHERE id = %({table})s"),
            ("taken away", "DELETE FROM {table} WHERE id = %({table})s"),
        )
    },
    "assessment target added": (
        "INSERT INTO assessment_target (document_id, assessment_id, statement_id, position)"
        " VALUES (%(document)s, %(assessment)s, %(statement)s, 2)"
    ),
    "assessment target changed": (
        "UPDATE assessment_target SET position = 3 WHERE assessment_id = %(assessment)s"
    ),
    "assessment target taken away": "DELETE FROM assessment_target WHERE assessment_id = %(assessment)s",
    # a placement and a value at it (plan M3a K)
    **{
        f"placement {name}": query.format(table="placement")
        for name, query in (
            (
                "added",
                "INSERT INTO {table} SELECT (jsonb_populate_record(NULL::{table}, to_jsonb(t)"
                " || jsonb_build_object('id', %(entity_{table})s::uuid, 'position', 2))).*"
                " FROM {table} t WHERE id = %({table})s",
            ),
            ("changed", "UPDATE {table} SET grade_weight = 2 WHERE id = %({table})s"),
            ("taken away", "DELETE FROM {table} WHERE id = %({table})s"),
        )
    },
    "placement's time span changed": "UPDATE time_span SET span_from = 1 WHERE id = %(placement_span)s",
    "document renamed": "UPDATE document SET title = 'Neu' WHERE id = %(document)s",
    "document's supersedes changed": "UPDATE document SET supersedes_id = %(other)s WHERE id = %(document)s",
    "document's serials changed": "UPDATE document SET serials = '{\"rule\": 1}' WHERE id = %(document)s",
    "document unfrozen": "UPDATE document SET frozen_at = NULL WHERE id = %(document)s",
    "document taken away": "DELETE FROM document WHERE id = %(document)s",
}


def change(connection: psycopg.Connection, made: dict[str, Any], name: str) -> None:
    passed = {"entity_node": add_entity(connection, "node"), "addressees": CV + "Addressees",
              "teacher": CV + "addr_teacher", "other": add_document(connection, made)}  # fmt: skip
    for table in (
        "workload",
        "time_span",
        "level_assignment",
        "applicability_context",
        "assessment",
        "placement",
    ):
        passed[f"entity_{table}"] = add_entity(connection, table)
    connection.execute(CHANGES[name], made | passed)


@pytest.mark.parametrize("name", list(CHANGES), ids=list(CHANGES))
def test_no_row_of_a_frozen_document_changes(connection: psycopg.Connection, name: str) -> None:
    made = filled(connection)
    connection.execute(FROZEN, (IRI, made["document"]))

    with pytest.raises(errors.ObjectNotInPrerequisiteState):
        change(connection, made, name)


@pytest.mark.parametrize("name", [name for name in CHANGES if name != "document unfrozen"])
def test_the_rows_of_a_document_not_frozen_change_as_before(
    connection: psycopg.Connection, name: str
) -> None:
    # rolled back: the deferred guards (an addressee and an anchor at least) are not what this is about
    made = filled(connection)

    with connection.transaction(force_rollback=True):
        change(connection, made, name)


# The tables of a document's rows that change though it is frozen, and why
CHANGING = {
    "extraction_run": "how it was read, not what it says: a run may end after",
    "extraction_unit": "a run's work packages",
    "validation_finding": "what the checks found on it",
    "gold_sample": "the gold standard's judgements on a revision",
    "decomposition": "N1's reading beside the document, run again and reviewed at any time (plan M3b V1)",
    "concept_link": "as a decomposition: what it, a title or a content statement names (plan M3b V1)",
    "occupation_link": "as a link to a concept: which occupation a specification names (plan M3c F1)",
    "publication": "who reads it beside its owner and the editors: given and taken back once it is frozen"
    " (plan M4v A1)",
    "publication_withdrawn": "when that was last taken back (plan M4 A2)",
    "specification_facet": "what it is counted by on the map: told anew with new rules, and set by hand at"
    " any time (plan M4 A1)",
    "document_measure": "its numbers on the map: counted anew with new rules (plan M4 A3)",
    "section_words": "the words it is searched by: told anew with new rules (plan M4 A5)",
    "batch_item": "the step of a batch of sources that led to it, not its content (plan M4v B2)",
    "embedding": "the vectors of its texts: made anew with each model's version (plan M3b B3)",
}


def test_each_table_of_a_document_s_rows_is_kept_or_named_with_its_reason(
    connection: psycopg.Connection,
) -> None:
    found = connection.execute(
        "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t"
        " USING (table_schema, table_name) WHERE c.column_name = 'document_id'"
        " AND t.table_schema = 'public' AND t.table_type = 'BASE TABLE' AND NOT EXISTS ("
        " SELECT FROM pg_trigger g WHERE g.tgrelid = c.table_name::regclass"
        " AND g.tgfoid = 'keep_frozen_rows'::regproc)"
    ).fetchall()

    assert {table for (table,) in found} == CHANGING.keys()


def test_a_frozen_document_s_rights_status_changes_still(connection: psycopg.Connection) -> None:
    made = filled(connection)
    connection.execute(FROZEN, (IRI, made["document"]))

    connection.execute("UPDATE document SET rights_status = 'amtlich', updated_at = now() WHERE id = %s",
                       (made["document"],))  # fmt: skip

    found = connection.execute(
        "SELECT rights_status FROM document WHERE id = %s", (made["document"],)
    ).fetchone()
    assert found == ("amtlich",)


def test_a_frozen_frame_part_takes_the_iri_it_lacks_and_keeps_it(connection: psycopg.Connection) -> None:
    # a rule frozen before migration 0038: python -m app.db.name_frozen names it once
    made = filled(connection)
    connection.execute(FROZEN, (IRI, made["document"]))

    connection.execute("UPDATE frame_part SET iri = %s WHERE id = %s", (IRI + "/rule-1", made["frame_part"]))

    with pytest.raises(errors.ObjectNotInPrerequisiteState):
        connection.execute(
            "UPDATE frame_part SET iri = %s WHERE id = %s", (IRI + "/rule-2", made["frame_part"])
        )


def test_another_document_s_rows_change_beside_a_frozen_one(connection: psycopg.Connection) -> None:
    made = filled(connection)
    connection.execute(FROZEN, (IRI, made["document"]))
    other = add_document(connection, made)

    node = add_node(connection, other)
    add_statement(connection, other, node)
    connection.execute("UPDATE node SET original_title = 'Neu' WHERE id = %s", (node,))


def test_one_draft_at_most_is_open_under_an_iri(connection: psycopg.Connection) -> None:
    made = add_conversion(connection)
    frozen = add_document(connection, made, iri=IRI)
    connection.execute("UPDATE document SET frozen_at = now() WHERE id = %s", (frozen,))
    add_document(connection, made, iri=IRI, revision=2, copy_of=frozen)

    with pytest.raises(errors.UniqueViolation):
        add_document(connection, made, iri=IRI, revision=3, copy_of=frozen)


def test_a_copy_carries_the_iri_of_the_revision_it_copies(connection: psycopg.Connection) -> None:
    made = add_conversion(connection)
    frozen = add_document(connection, made, iri=IRI)

    with pytest.raises(errors.CheckViolation):
        add_document(connection, made, copy_of=frozen)


def test_a_node_or_statement_iri_names_one_row_of_its_document(connection: psycopg.Connection) -> None:
    made = add_conversion(connection)
    document = add_document(connection, made)
    first = add_node(connection, document, iri=IRI + "/1")
    add_statement(connection, document, first, iri=IRI + "/1/s-1")

    with pytest.raises(errors.UniqueViolation):
        add_node(connection, document, position=2, iri=IRI + "/1")
    with pytest.raises(errors.UniqueViolation):
        add_statement(connection, document, first, position=2, iri=IRI + "/1/s-1")
    with pytest.raises(errors.CheckViolation):
        add_node(connection, document, position=3, iri="urn:uuid:" + str(uuid.uuid4()))


def test_a_statement_written_by_hand_before_keeps_that_mark(empty_database_url: str, tmp_path: Path) -> None:
    # by origin and run, as drop_or_reject_statement told them apart before (app/db/statement_editing.py)
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.iterdir():
        if migration.name.endswith(".sql") and migration.name < "0022":
            shutil.copyfile(str(migration), before / migration.name)
    migrate(empty_database_url, before)
    with psycopg.connect(empty_database_url, autocommit=True) as connection:
        seed_vocabulary(connection)
        made = add_conversion(connection)
        document = add_document(connection, made)
        node = add_node(connection, document)
        run = add_run(connection, document)
        by_hand = add_statement(connection, document, node, origin_iri=CV + "orig_human")
        edited = add_statement(
            connection, document, node, position=2, origin_iri=CV + "orig_human", run_id=run
        )
        modelled = add_statement(connection, document, node, position=3, origin_iri=CV + "orig_model")

        migrate(empty_database_url)

        rows = connection.execute("SELECT id, by_hand FROM statement").fetchall()
    assert dict(rows) == {by_hand: True, edited: False, modelled: False}
