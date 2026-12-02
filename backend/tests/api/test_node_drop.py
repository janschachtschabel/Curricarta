"""A node dropped through the API (DELETE /nodes/{id}): the answer and the audit name what went - the nodes
under it, their statements, the assessments at them - and the links cut at what stays
(app/db/drop_cascade.py)."""

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.test_document_tree import a_document
from tests.api.test_documents import client, rows, url
from tests.api.test_node_editing import a_node
from tests.db.l1 import CV, add_statement

pytestmark = pytest.mark.pg
__all__ = ["client", "url"]  # the fixtures, shared with test_documents


def test_the_answer_and_the_audit_count_what_went_and_what_lost_a_link(client: TestClient, url: str) -> None:
    document, owner = a_document(client, url)
    top = a_node(url, document)
    child = a_node(url, document, parent=uuid.UUID(top))
    stays = a_node(url, document, position=2)
    with psycopg.connect(url, autocommit=True) as connection:
        add_statement(connection, uuid.UUID(document), uuid.UUID(child))
    for parent, targets in ((child, []), (stays, [top])):  # one goes with the node, one loses it
        exam = {"parent_id": parent, "assessment_kind": CV + "ak_exam", "targets": targets}
        made = client.post(f"/api/v1/documents/{document}/assessments", headers=owner, json=exam)
        assert made.status_code == 201, made.text

    dropped = client.delete(f"/api/v1/nodes/{top}", headers=owner, params={"expected_revision": 1})

    counts = {"nodes": 2, "statements": 1, "assessments": 1, "links": 1}
    assert (dropped.status_code, dropped.json()) == (200, counts)
    assert rows(url, "SELECT details FROM audit_log WHERE action = 'node.drop'") == [
        ({"document": document, **counts},)
    ]
