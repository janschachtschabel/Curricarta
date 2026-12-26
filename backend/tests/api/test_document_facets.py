"""What a document's curricula are counted by, as its page tells it (app/api/facets.py; plan M4 A4): of a
published one what the map counts, of a draft what its freeze would write."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.held import Header, Holdings
from tests.api.interpreted import editor, stranger
from tests.api.test_documents import client, url
from tests.db.l1 import add_document, add_specification

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url"]  # the fixtures, shared


@pytest.fixture
def held(url: str) -> Holdings:
    return Holdings(url)


def facets(client: TestClient, header: Header, document: str) -> list[dict[str, Any]]:
    answer = client.get(f"/api/v1/documents/{document}/facets", headers=header)
    assert answer.status_code == 200, answer.text
    return list(answer.json())


def test_a_published_document_tells_what_the_map_counts_it_by(
    client: TestClient, held: Holdings, editor: Header, stranger: Header
) -> None:
    """The rules would tell another subject by now: the map holds what was written."""
    document = held.add("physik", beside=("chemie",), forms=("realschule",))
    held.execute("UPDATE specification_facet SET grade_from = 5, grade_to = 9, disagrees = '{subject}'")

    for header in (stranger, editor):
        found = facets(client, header, document)
        assert [(one["subject"], one["grades"], one["stages"], one["school_forms"]) for one in found] == [
            (subject, {"grade_from": 5, "grade_to": 9}, ["lower_secondary"], ["realschule"])
            for subject in ("physik", "chemie")
        ]
        assert [one["revision"] for one in found] == [1, 1]
    # what the editors should look at is theirs to know
    assert [one["disagrees"] for one in facets(client, stranger, document)] == [[], []]
    assert [one["disagrees"] for one in facets(client, editor, document)] == [["subject"], ["subject"]]


def test_a_draft_tells_what_its_freeze_would_write_to_who_reads_it(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    with psycopg.connect(held.url, autocommit=True) as connection:
        draft = add_document(connection, held.made, regions=["DE-NW"])
        add_specification(connection, draft, title="Physik Klassen 5-9")
    document = str(draft)

    [one] = facets(client, held.header, document)

    assert (one["subject"], one["revision"]) == ("physik", None)
    path = f"/api/v1/documents/{document}/facets"
    assert client.get(path, headers=stranger).json()["code"] == "no_document"
    assert client.get(path).status_code == 401


def test_what_an_editor_sets_is_told_at_once(client: TestClient, held: Holdings, editor: Header) -> None:
    document = held.add("physik")
    [one] = facets(client, editor, document)

    body = {"revision": one["revision"], "subject": "chemie"}
    path = f"/api/v1/documents/{document}/facets/{one['specification_id']}"
    answer = client.put(path, headers=editor, json=body)

    assert facets(client, editor, document) == [answer.json()]
    assert answer.json()["subject"] == "chemie"
