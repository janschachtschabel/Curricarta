"""What a frozen curriculum is counted by is told alike wherever it is told (plan M4): as its row has it,
which the map counts, though the rules may say otherwise by now."""

from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import editor, stranger
from tests.api.test_documents import url
from tests.api.test_facets import Header, at, client, held
from tests.api.test_facets_of_a_draft import freeze, told

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "held", "stranger", "url"]  # the fixtures, shared


def test_a_frozen_curriculum_is_told_as_the_map_counts_it_wherever_it_stands(
    client: TestClient, url: str, editor: Header, held: tuple[UUID, UUID, Header]
) -> None:
    # frozen under rules that said otherwise: the row stands until it is written again
    frozen, specification = held[:2]
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO specification_facet (specification_id, document_id, subject_key, stages,"
            " school_forms, subject_basis, grades_basis, stages_basis, forms_basis, rule_version, disagrees)"
            " VALUES (%s, %s, 'chemie', '{}', '{}', 'wording', 'none', 'none', 'none', 1, '{subject}')",
            (specification, frozen),
        )
        connection.execute("UPDATE source SET owner_id = NULL")
    freeze(url, frozen)
    page = told(client, editor, frozen)
    assert (page["subject"], page["grades"], page["disagrees"]) == ("chemie", None, ["subject"])

    [row] = client.get("/api/v1/documents/settling", headers=editor).json()["entries"]
    late = client.put(at(frozen, specification), headers=editor, json={"revision": 7, "subject": "deutsch"})

    assert row["facets"] == [page]
    assert row["disagrees"] == ["subject"]
    assert (late.status_code, late.json()["details"]) == (409, {"current": page})
