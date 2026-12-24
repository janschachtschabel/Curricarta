"""The links of nodes to area concepts (migration area_link; plan M3c E1): what one may be of and to. The rule
that makes them: tests/pipeline/test_n1_areas.py."""

import psycopg
import pytest
from psycopg import errors

from tests.db.concept_rows import add_concept, confirm
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.db.test_interpretation_schema import Made, a_document, connection, made, refused

pytestmark = pytest.mark.pg
__all__ = ["connection", "made"]  # the fixtures


def test_in_area_takes_a_node_and_an_area_alone(connection: psycopg.Connection, made: Made) -> None:
    decomposition = add_decomposition(connection, made.document, made.statement)
    area = add_concept(connection, made.document, "Urteilskompetenz", concept_class="area")
    content = add_concept(connection, made.document)

    add_link(connection, made.document, "node_id", made.node, area, relation="inArea")

    for holder, row in (("statement_id", made.statement), ("decomposition_id", decomposition)):
        with pytest.raises(errors.CheckViolation) as error:
            add_link(connection, made.document, holder, row, area, relation="inArea")
        assert refused(error) == "concept_link_in_area_of_node"
    for relation, concept in (("inArea", content), ("mentions", area)):
        with pytest.raises(errors.CheckViolation) as error:
            add_link(connection, made.document, "node_id", made.node, concept, relation=relation)
        assert refused(error) == "concept_link_class_fits"


def test_another_document_s_area_is_linked_once_it_is_confirmed(
    connection: psycopg.Connection, made: Made
) -> None:
    area = add_concept(connection, a_document(connection, b"\x02" * 32).document, concept_class="area")

    with pytest.raises(errors.CheckViolation) as error:
        add_link(connection, made.document, "node_id", made.node, area, relation="inArea")
    assert refused(error) == "concept_link_home_fits"

    confirm(connection, area)
    add_link(connection, made.document, "node_id", made.node, area, relation="inArea")
