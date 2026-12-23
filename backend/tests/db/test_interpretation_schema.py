"""The interpretation beside a document (migration interpretation; plan M3b B2): a statement's decompositions
and the links to concepts. Each is of its document, changes though that is frozen, goes with what it reads,
and what is written fits - while a statement, its addressees and a concept go on changing after."""

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, get_args

import psycopg
import pytest
from psycopg import errors

from app.db.concept_links import Relation
from app.db.migrate import migrate
from app.domain.interpretation import DECOMPOSED_KINDS, Check
from tests.db.concept_rows import OP, add_competency, add_concept, confirm, merge
from tests.db.interpretation_rows import (
    FKF,
    add_decomposition,
    add_link,
    seed_interpretation_vocabulary,
)
from tests.db.l1 import (
    CV,
    add_conversion,
    add_document,
    add_node,
    add_run,
    add_statement,
    listed_values,
)

pytestmark = pytest.mark.pg


@dataclass(frozen=True)
class Made:
    document: uuid.UUID
    node: uuid.UUID
    statement: uuid.UUID


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_interpretation_vocabulary(opened)
        yield opened


def a_document(connection: psycopg.Connection, digest: bytes = b"\x01" * 32) -> Made:
    document = add_document(connection, add_conversion(connection, digest))
    node = add_node(connection, document)
    return Made(document, node, add_statement(connection, document, node))


@pytest.fixture
def made(connection: psycopg.Connection) -> Made:
    return a_document(connection)


def interpreted(connection: psycopg.Connection, made: Made) -> tuple[uuid.UUID, uuid.UUID]:
    """The statement decomposed, with what it mentions and expresses, its node's topic and its own; the
    decomposition and the proposed content all of them name."""
    decomposition = add_decomposition(connection, made.document, made.statement)
    content = add_concept(connection, made.document)
    competency = add_competency(connection, made.document, content)
    add_link(connection, made.document, "decomposition_id", decomposition, content)
    add_link(connection, made.document, "decomposition_id", decomposition, competency, relation="expresses")
    add_link(connection, made.document, "node_id", made.node, content)
    add_link(connection, made.document, "statement_id", made.statement, content)
    return decomposition, content


def counts(connection: psycopg.Connection) -> tuple[Any, ...] | None:
    return connection.execute(
        "SELECT (SELECT count(*) FROM decomposition), (SELECT count(*) FROM concept_link)"
    ).fetchone()


def refused(error: pytest.ExceptionInfo[psycopg.Error]) -> str | None:
    return error.value.diag.constraint_name


def freeze(connection: psycopg.Connection, document: uuid.UUID) -> None:
    connection.execute(
        "UPDATE document SET iri = 'https://example.org/doc/1', frozen_at = now() WHERE id = %s", (document,)
    )


def test_a_frozen_document_s_statements_take_a_decomposition(
    connection: psycopg.Connection, made: Made
) -> None:
    freeze(connection, made.document)

    interpreted(connection, made)
    for table in ("decomposition", "concept_link"):
        connection.execute(f"UPDATE {table} SET review_status_iri = %s", (CV + "rev_confirmed",))  # noqa: S608

    assert counts(connection) == (1, 4)
    connection.execute("DELETE FROM decomposition")
    assert counts(connection) == (0, 2)


DECOMPOSITION_REFUSED: dict[str, tuple[dict[str, Any], str]] = {
    "no action": ({"action_text": " "}, "decomposition_action_text_check"),
    "an object of spaces": ({"object_text": "\u00a0"}, "decomposition_object_text_check"),
    "a hash that is none": ({"text_hash": "abc"}, "decomposition_text_hash_check"),
    "a place before the first": ({"position": 0}, "decomposition_position_check"),
    "a check of no name": ({"checks": ["fine"]}, "decomposition_checks_check"),
    "a check that is NULL": ({"checks": [None]}, "decomposition_checks_check"),
    "a confidence that is no number": ({"confidence": float("nan")}, "decomposition_confidence_check"),
    "an operator of another list": ({"operator_iri": CV + "orig_model"}, "decomposition_operator_fits"),
    "a dimension of no model": (
        {"competence_dimension_iri": CV + "orig_model"},
        "decomposition_competence_dimension_fits",
    ),
    "an autonomy of no scheme": ({"autonomy_iri": CV + "aut_guided"}, "decomposition_autonomy_named"),
    "a knowledge type of no scheme": (
        {"knowledge_type_iri": CV + "kt_factual"},
        "decomposition_knowledge_type_named",
    ),
}


@pytest.mark.parametrize(
    ("columns", "constraint"), DECOMPOSITION_REFUSED.values(), ids=DECOMPOSITION_REFUSED.keys()
)
def test_what_no_decomposition_may_say_is_refused(
    connection: psycopg.Connection, made: Made, columns: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(errors.CheckViolation) as error:
        add_decomposition(connection, made.document, made.statement, **columns)

    assert refused(error) == constraint


def test_a_decomposition_says_all_the_model_reads(connection: psycopg.Connection, made: Made) -> None:
    add_decomposition(
        connection, made.document, made.statement, operator_iri=OP + "anwenden", condition_text="im Team",
        quality_criterion="sachgerecht", development_qualifier="zunehmend",
        autonomy_scheme=CV + "Autonomies", autonomy_iri=CV + "aut_guided",
        knowledge_type_scheme=CV + "KnowledgeTypes", knowledge_type_iri=CV + "kt_factual",
        competence_dimension_iri=FKF + "fkf-kenntnisse", checks=list(get_args(Check)), confidence="0.4",
    )  # fmt: skip

    # and one without an object: the core's shape warns of it alone
    add_decomposition(connection, made.document, made.statement, position=2, object_text=None)
    assert counts(connection) == (2, 0)


def test_the_kinds_decomposed_are_the_pipeline_s(connection: psycopg.Connection, made: Made) -> None:
    kinds = ("developmentGoal", "standard", "mandate", "guidance", "reference", "unclassified")
    for kind in kinds:
        connection.execute(
            "INSERT INTO vocab_concept (iri, scheme_iri, types, pref_labels, alt_labels, definitions,"
            " broader, properties) VALUES (%s, %s, '{}', '{}', '{}', '{}', '{}', '{}')",
            (CV + "kind_" + kind, CV + "StatementKinds"),
        )
    taken = set()
    for position, kind in enumerate(("learningOutcome", "content", *kinds), 2):
        statement = add_statement(
            connection, made.document, made.node, position=position, statement_kind_iri=CV + "kind_" + kind
        )
        try:
            add_decomposition(connection, made.document, statement)
            taken.add(kind)
        except errors.CheckViolation as error:
            assert error.diag.constraint_name == "decomposition_kind_fits"

    assert taken == DECOMPOSED_KINDS


def test_a_place_in_a_statement_is_one_decomposition_s(connection: psycopg.Connection, made: Made) -> None:
    add_decomposition(connection, made.document, made.statement)

    with pytest.raises(errors.UniqueViolation) as error:
        add_decomposition(connection, made.document, made.statement)

    assert refused(error) == "decomposition_place"


def test_a_competency_for_teachers_is_refused(connection: psycopg.Connection, made: Made) -> None:
    statement = add_statement(connection, made.document, made.node, position=2, addressees=("addr_teacher",))
    decomposition = add_decomposition(connection, made.document, statement)
    content = add_concept(connection, made.document)
    competency = add_competency(connection, made.document, content)

    with pytest.raises(errors.CheckViolation) as error:
        add_link(
            connection, made.document, "decomposition_id", decomposition, competency, relation="expresses"
        )

    assert refused(error) == "concept_link_addressee_fits"
    add_link(connection, made.document, "decomposition_id", decomposition, content)  # what it is about is


def test_a_link_s_concept_is_of_the_class_its_relation_asks(
    connection: psycopg.Connection, made: Made
) -> None:
    decomposition = add_decomposition(connection, made.document, made.statement)
    content = add_concept(connection, made.document)
    competency = add_competency(connection, made.document, content)
    area = add_concept(connection, made.document, "Technik", concept_class="area")

    for relation, concept in (("expresses", content), ("mentions", competency), ("mentions", area)):
        with pytest.raises(errors.CheckViolation) as error:
            add_link(connection, made.document, "decomposition_id", decomposition, concept, relation=relation)
        assert refused(error) == "concept_link_class_fits"


def test_a_proposal_of_another_document_is_no_concept_to_link(
    connection: psycopg.Connection, made: Made
) -> None:
    other = a_document(connection, b"\x02" * 32)
    concept = add_concept(connection, other.document)

    with pytest.raises(errors.CheckViolation) as error:
        add_link(connection, made.document, "node_id", made.node, concept)
    assert refused(error) == "concept_link_home_fits"

    confirm(connection, concept)
    add_link(connection, made.document, "node_id", made.node, concept)


LINK_REFUSED: dict[str, tuple[dict[str, Any], str]] = {
    "a competency of a node": ({"relation": "expresses"}, "concept_link_expresses_of_decomposition"),
    "no holder": ({"node_id": None}, "concept_link_one_holder"),
    "an unknown relation": ({"relation": "names"}, "concept_link_relation_check"),
    "a mention of spaces": ({"mention_text": " "}, "concept_link_mention_text_check"),
    "a hash that is none": ({"text_hash": "abc"}, "concept_link_text_hash_check"),
    "a rank before the first": ({"candidate_rank": 0}, "concept_link_candidate_rank_check"),
    "a confidence past one": ({"confidence": 1.1}, "concept_link_confidence_check"),
    "a rule not named": ({"origin_iri": CV + "orig_rule"}, "concept_link_rule_named"),
}


@pytest.mark.parametrize(("columns", "constraint"), LINK_REFUSED.values(), ids=LINK_REFUSED.keys())
def test_what_no_link_may_say_is_refused(
    connection: psycopg.Connection, made: Made, columns: dict[str, Any], constraint: str
) -> None:
    content = add_concept(connection, made.document)
    concept = add_competency(connection, made.document, content) if "relation" in columns else content

    with pytest.raises(errors.CheckViolation) as error:
        add_link(connection, made.document, "node_id", made.node, concept, **columns)

    assert refused(error) == constraint


def test_a_link_has_one_holder_and_names_a_concept_there_once(
    connection: psycopg.Connection, made: Made
) -> None:
    content = add_concept(connection, made.document)
    with pytest.raises(errors.CheckViolation) as two:
        add_link(connection, made.document, "node_id", made.node, content, statement_id=made.statement)
    assert refused(two) == "concept_link_one_holder"

    add_link(connection, made.document, "node_id", made.node, content)
    with pytest.raises(errors.UniqueViolation) as again:
        add_link(connection, made.document, "node_id", made.node, content)
    assert refused(again) == "concept_link_once"


def test_what_is_read_is_of_the_document(connection: psycopg.Connection, made: Made) -> None:
    other = a_document(connection, b"\x02" * 32)
    content = add_concept(connection, made.document)
    foreign = add_decomposition(connection, other.document, other.statement)
    run = add_run(connection, other.document)

    for holder, row in (
        ("node_id", other.node), ("statement_id", other.statement), ("decomposition_id", foreign),
    ):  # fmt: skip
        with pytest.raises(errors.ForeignKeyViolation):
            add_link(connection, made.document, holder, row, content)
    with pytest.raises(errors.ForeignKeyViolation):
        add_link(connection, made.document, "node_id", made.node, content, run_id=run)
    with pytest.raises(errors.ForeignKeyViolation):
        add_decomposition(connection, made.document, made.statement, run_id=run)
    with pytest.raises(errors.ForeignKeyViolation):
        add_decomposition(connection, made.document, other.statement, position=2)


def test_a_statement_changes_its_kind_and_addressee_after_it_was_interpreted(
    connection: psycopg.Connection, made: Made
) -> None:
    interpreted(connection, made)

    connection.execute(
        "UPDATE statement SET statement_kind_iri = %s WHERE id = %s", (CV + "kind_content", made.statement)
    )
    connection.execute(
        "UPDATE statement_addressee SET addressee_iri = %s WHERE statement_id = %s",
        (CV + "addr_teacher", made.statement),
    )

    # what stands stays, and is reviewed still
    connection.execute("UPDATE decomposition SET review_status_iri = %s", (CV + "rev_rejected",))
    connection.execute("UPDATE concept_link SET review_status_iri = %s", (CV + "rev_rejected",))
    assert counts(connection) == (1, 4)


@pytest.mark.parametrize("fate", ["confirmed", "rejected", "merged", "confirmed, then merged"])
def test_a_concept_linked_is_reviewed_as_before(
    connection: psycopg.Connection, made: Made, fate: str
) -> None:
    _, content = interpreted(connection, made)
    links = "SELECT id, concept_id FROM concept_link ORDER BY id"
    before = connection.execute(links).fetchall()
    target = add_concept(connection, None, "Strom")

    if fate == "rejected":
        connection.execute(
            "UPDATE concept SET review_status_iri = %s WHERE id = %s", (CV + "rev_rejected", content)
        )
    if fate.startswith("confirmed"):
        confirm(connection, content)
    if fate.endswith("merged"):
        merge(connection, content, target, uuid.uuid4())
        merge(connection, content, None)
        merge(connection, content, target, uuid.uuid4())

    assert connection.execute(links).fetchall() == before


@pytest.mark.parametrize(("taken", "left"), [("document", (0, 0)), ("node", (0, 0)), ("statement", (0, 1))])
def test_what_is_taken_away_takes_its_interpretation(
    connection: psycopg.Connection, made: Made, taken: str, left: tuple[int, int]
) -> None:
    interpreted(connection, made)

    connection.execute(f"DELETE FROM {taken} WHERE id = %s", (getattr(made, taken),))  # noqa: S608

    assert counts(connection) == left


def test_a_run_taken_away_leaves_what_it_read(connection: psycopg.Connection, made: Made) -> None:
    run = add_run(connection, made.document)
    decomposition = add_decomposition(connection, made.document, made.statement, run_id=run)
    content = add_concept(connection, made.document)
    add_link(connection, made.document, "decomposition_id", decomposition, content, run_id=run)

    connection.execute("DELETE FROM extraction_run WHERE id = %s", (run,))

    found = connection.execute(
        "SELECT document_id, run_id FROM decomposition UNION ALL SELECT document_id, run_id FROM concept_link"
    ).fetchall()
    assert found == [(made.document, None)] * 2


def test_the_codes_listed_are_the_app_s(connection: psycopg.Connection) -> None:
    assert listed_values(connection, "concept_link", "relation") == set(get_args(Relation))
    found = connection.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'decomposition_checks_check'"
    ).fetchone()
    assert found is not None
    assert set(re.findall(r"'([a-z_]+)'::text", found[0])) == set(get_args(Check))
