"""The rows of the editors' list asked for by their documents, as a page follows those it has chosen, and the
check a single document's page names as it freezes (plan M4 A2)."""

from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import editor, stranger
from tests.api.settling import LIST, Header, Pile, client, ids, listed, pile
from tests.api.test_documents import rows, url
from tests.db.l1 import publish

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "pile", "stranger", "url"]  # the fixtures, shared


@pytest.mark.parametrize("proposals", [True, False])
def test_the_rows_asked_for_are_those_told(
    client: TestClient, pile: Pile, editor: Header, proposals: bool
) -> None:
    first, second, third = (pile.add(named=f"Physik Gymnasium Klasse {grade}") for grade in (5, 6, 7))

    def told(*documents: str, **params: object) -> tuple[list[str], int]:
        return ids(listed(client, editor, document=list(documents), proposals=proposals, **params))

    assert told(first) == ([first], 1)
    assert told(first, third, third) == ([third, first], 2)
    assert told(second, str(uuid4())) == ([second], 1)  # one that is no more is missing
    assert told(str(uuid4())) == ([], 0)
    assert told(first, second, state="gaps", region="DE-NW") == ([second, first], 2)
    assert told(first, state="ready") == ([], 0)
    assert told(first, region="DE-BY") == ([], 0)


def test_all_the_rows_asked_for_are_told_where_no_limit_is(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    documents = [pile.add(frozen=True) for _ in range(51)]

    assert len(listed(client, editor)["entries"]) == 50
    told = listed(client, editor, document=documents, proposals=False)
    assert (len(told["entries"]), told["total"], told["limit"]) == (51, 51, 200)
    assert len(listed(client, editor, document=documents, limit=2)["entries"]) == 2


@pytest.mark.parametrize("proposals", [True, False])
def test_what_the_list_does_not_name_is_not_told_by_its_id(
    client: TestClient, url: str, pile: Pile, editor: Header, stranger: Header, proposals: bool
) -> None:
    of_another = Pile(url, "Andere", shared=False).add()
    unchecked, gone = pile.add(checked=False), pile.add(frozen=True)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, gone)
    pile.add()  # on the list, and not asked for
    asked: dict[str, Any] = {"document": [of_another, unchecked, gone], "proposals": proposals}

    assert ids(listed(client, editor, **asked)) == ([], 0)
    assert client.get(LIST, headers=stranger, params=asked).status_code == 403


def test_a_row_asked_for_is_proposed_as_in_the_whole_list(
    client: TestClient, pile: Pile, editor: Header
) -> None:
    asked, other = pile.add(), pile.add()

    [row] = listed(client, editor, document=asked)["entries"]

    assert [draft["id"] for draft in row["proposal"]["same_work"]] == [other]
    assert row in listed(client, editor)["entries"]


def test_at_most_two_hundred_rows_are_asked_for(client: TestClient, pile: Pile, editor: Header) -> None:
    document = pile.add()

    def answer(*documents: str) -> int:
        return client.get(LIST, headers=editor, params={"document": list(documents)}).status_code

    assert answer(document, *(str(uuid4()) for _ in range(199))) == 200
    assert answer(document, *(str(uuid4()) for _ in range(200))) == 422
    assert answer("settling") == 422


def test_who_edits_a_document_is_told_its_last_check(
    client: TestClient, url: str, pile: Pile, editor: Header, stranger: Header
) -> None:
    document, unchecked = pile.add(), pile.add(checked=False)
    own = Pile(url, "Andere", shared=False)
    owned = own.add()
    runs = dict(
        rows(url, "SELECT document_id::text, id::text FROM extraction_run WHERE stage_iri LIKE '%%X5'")
    )

    def told(header: Header, of: str) -> tuple[object, object]:
        page = client.get("/api/v1/documents/page", headers=header).json()["entries"]
        one = client.get(f"/api/v1/documents/{of}", headers=header).json()
        return one["checked_run"], next(each["checked_run"] for each in page if each["id"] == of)

    [row] = listed(client, editor)["entries"]
    assert row["checked_run"] == runs[document]
    assert told(editor, document) == (runs[document], runs[document])
    assert told(editor, unchecked) == (None, None)
    assert told(own.header, owned) == (runs[owned], runs[owned])

    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE document SET iri = 'https://example.org/doc/1', frozen_at = now() WHERE id = %s",
            (document,),
        )
        publish(connection, document)
    assert told(stranger, document) == (None, None)  # working state, as its runs are
    assert told(editor, document) == (runs[document], runs[document])
