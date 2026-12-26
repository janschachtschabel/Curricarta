"""Whether another took a curriculum's place, and which (plan M4): told alike by the document, by the list of
documents and by the search - by what is published, and by nothing else."""

from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.held import PAGE, Holdings
from tests.api.interpreted import editor, stranger
from tests.api.test_documents import url
from tests.api.test_search import client, found
from tests.db.searched_plans import LIGHT, a_plan, an_entry

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "stranger", "url"]  # the fixtures, shared
type Header = dict[str, str]
type Said = tuple[bool, int | None, str | None]  # superseded, by which published revision, where to go
OLD, NEW, NEWEST = (f"https://example.org/doc/{year}" for year in (2009, 2021, 2030))
CURRENT: Said = (False, None, None)


@pytest.fixture
def held(url: str) -> Holdings:
    return Holdings(url)


def of(answer: dict[str, Any]) -> Said:
    current = answer["current"]
    return answer["superseded"], answer["newer_revision"], None if current is None else current["id"]


def told(client: TestClient, header: Header, *documents: str) -> list[Said]:
    """What the documents say, each alone and in the lists alike."""
    listed = {row["id"]: of(row) for row in client.get(PAGE, headers=header).json()["entries"]}
    plain = {row["id"]: of(row) for row in client.get("/api/v1/documents", headers=header).json()}
    alone = [of(client.get(f"/api/v1/documents/{each}", headers=header).json()) for each in documents]
    assert [listed[each] for each in documents] == alone == [plain[each] for each in documents]
    return alone


def test_a_later_edition_and_a_later_revision_are_told_with_the_one_to_go_to(
    client: TestClient, held: Holdings, stranger: Header
) -> None:
    old = held.add(iri=OLD, edition="2009")
    first = held.add(iri=NEW, edition="2021", supersedes_id=UUID(old))
    assert told(client, stranger, old, first) == [(True, None, first), CURRENT]

    second = held.add(iri=NEW, edition="2021", revision=2, supersedes_id=UUID(old))
    assert told(client, stranger, old, first, second) == [(True, None, second), (False, 2, second), CURRENT]

    # over the editions between, to the one that counts
    newest = held.add(iri=NEWEST, edition="2030", supersedes_id=UUID(first))
    assert told(client, stranger, old, first, second, newest) == [
        (True, None, newest), (True, 2, newest), (True, None, newest), CURRENT,
    ]  # fmt: skip
    current = client.get(f"/api/v1/documents/{old}", headers=stranger).json()["current"]
    assert current == {"id": newest, "iri": NEWEST, "edition": "2030", "revision": 1}
    # though the one between is published once more, and last
    held.execute(
        "UPDATE publication SET published_at = now() + interval '1 day' WHERE document_id = %s", second
    )
    assert told(client, stranger, old) == [(True, None, newest)]


def test_what_is_not_published_takes_no_place(
    client: TestClient, held: Holdings, stranger: Header, editor: Header
) -> None:
    old = held.add(iri=OLD)
    edition = held.add(iri=NEW, supersedes_id=UUID(old), shown=False)
    revision = held.add(iri=OLD, revision=2, shown=False)

    # not even to who knows of both
    for header in (stranger, editor, held.header):
        assert told(client, header, old) == [CURRENT]
    assert told(client, editor, edition, revision) == [CURRENT, CURRENT]

    held.execute("INSERT INTO publication (document_id, audience) VALUES (%s, 'accounts')", edition)
    assert told(client, stranger, old) == [(True, None, edition)]
    # the edition is replaced, whichever of its revisions is asked: also one that waits
    assert told(client, held.header, revision) == [(True, None, edition)]
    held.execute("DELETE FROM publication WHERE document_id = %s", edition)
    assert told(client, stranger, old) == [CURRENT]


def test_a_draft_is_told_of_nothing_but_what_took_its_edition_s_place(
    client: TestClient, held: Holdings, editor: Header
) -> None:
    old = held.add(iri=OLD)
    made = client.post(f"/api/v1/documents/{old}/draft-copy", headers=editor)
    assert made.status_code == 201, made.text
    assert of(made.json()) == CURRENT  # the published one is the older

    new = held.add(iri=NEW, supersedes_id=UUID(old))
    assert told(client, editor, made.json()["id"]) == [(True, None, new)]


def test_the_search_tells_the_same_of_an_owners_older_revision(
    client: TestClient, url: str, stranger: Header, held: Holdings
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        entry = an_entry(connection, owner=held.owner)
        plans = [a_plan(connection, LIGHT, made=entry, iri=OLD, revision=number) for number in (1, 2)]
        plans.append(a_plan(connection, LIGHT, made=entry, iri=NEW, supersedes_id=plans[0]))

    def hits(header: Header) -> dict[str, tuple[bool, int | None]]:
        rows = found(client, header, "Brechung")["documents"]
        return {row["id"]: (row["superseded"], row["newer_revision"]) for row in rows}

    first, second, new = map(str, plans)
    assert hits(held.header) == {first: (True, 2), second: (True, None), new: (False, None)}
    assert hits(stranger) == {second: (True, None), new: (False, None)}
