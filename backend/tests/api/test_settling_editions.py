"""Two editions of one work that would both count as current (plan M4): each draft of them names the other in
the editors' list until one supersedes the other; nothing is refused for it."""

from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.interpreted import editor
from tests.api.settling import Header, Pile, client, listed, pile, row_of
from tests.api.test_documents import url
from tests.db.l1 import publish

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "pile", "url"]  # the fixtures, shared


@pytest.fixture
def work(url: str) -> UUID:
    made = uuid4()
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'work')", (made,))
        connection.execute(
            "INSERT INTO work (id, title, region, short_title) VALUES (%s, 'Geschichte', 'DE-NW', 'g')",
            (made,),
        )
    return made


def others(client: TestClient, header: Header) -> dict[str, list[str]]:
    """The other editions each row names, by its title."""
    rows = listed(client, header)["entries"]
    return {row["title"]: [other["title"] for other in row["other_editions"]] for row in rows}


def replace(client: TestClient, header: Header, newer: str, older: str | None) -> None:
    answer = client.patch(f"/api/v1/documents/{newer}", headers=header, json={"supersedes": older})
    assert answer.status_code == 200, answer.text


def test_two_drafts_of_a_work_name_each_other(
    client: TestClient, pile: Pile, editor: Header, work: UUID
) -> None:
    ready: dict[str, Any] = {"work_id": work, "issuer": "Ministerium"}
    old = pile.add("2009", edition="2009", **ready)
    pile.add("2021", edition="2021", **ready)
    pile.add("ohne Werk")

    told = listed(client, editor)

    assert others(client, editor) == {"2021": ["2009"], "2009": ["2021"], "ohne Werk": []}
    [row] = [row for row in told["entries"] if row["title"] == "2021"]
    assert row["other_editions"] == [{"id": old, "title": "2009", "edition": "2009", "frozen": False}]
    # a doubt, and no state of its own: what is ready stays so, and nothing is proposed for it
    assert (row["state"], row["at_odds"], row["proposal"]) == ("ready", [], None)
    assert (told["counts"]["ready"], told["counts"]["gaps"], told["total"]) == (2, 1, 3)


@pytest.mark.parametrize("published", [True, False])
def test_a_frozen_edition_is_named_until_the_draft_supersedes_it(
    client: TestClient, url: str, pile: Pile, editor: Header, work: UUID, published: bool
) -> None:
    old = pile.add("2009", frozen=True, work_id=work, edition="2009")
    new = pile.add("2021", work_id=work)
    if published:
        with psycopg.connect(url, autocommit=True) as connection:
            publish(connection, UUID(old))

    other = {"id": old, "title": "2009", "edition": "2009", "frozen": True}
    assert row_of(client, editor, new)["other_editions"] == [other]
    if not published:  # nothing is to be done to one that is frozen
        assert row_of(client, editor, old)["other_editions"] == []

    replace(client, editor, new, old)
    assert row_of(client, editor, new)["other_editions"] == []
    replace(client, editor, new, None)
    assert row_of(client, editor, new)["other_editions"] == [other]


def test_an_edition_whose_place_was_taken_is_no_doubt_of_a_third(
    client: TestClient, pile: Pile, editor: Header, work: UUID
) -> None:
    oldest = pile.add("2009", frozen=True, work_id=work)
    middle = pile.add("2015", frozen=True, work_id=work, supersedes_id=UUID(oldest))
    newest = pile.add("2021", work_id=work)
    assert row_of(client, editor, newest)["other_editions"][0]["title"] == "2015"
    assert len(row_of(client, editor, newest)["other_editions"]) == 1

    replace(client, editor, newest, middle)
    assert row_of(client, editor, newest)["other_editions"] == []


def test_revisions_of_one_iri_are_one_edition(
    client: TestClient, pile: Pile, editor: Header, work: UUID
) -> None:
    first = pile.add("2021", frozen=True, work_id=work)
    made = client.post(f"/api/v1/documents/{first}/draft-copy", headers=editor)
    assert made.status_code == 201, made.text
    copy = made.json()["id"]
    assert row_of(client, editor, copy)["other_editions"] == []

    # an edition of its own beside them is doubted of the copy, and names the later of the two
    other = pile.add("2030", work_id=work)
    assert [one["id"] for one in row_of(client, editor, copy)["other_editions"]] == [other]
    assert [one["id"] for one in row_of(client, editor, other)["other_editions"]] == [copy]
    # superseding the first revision supersedes the edition
    replace(client, editor, other, first)
    assert row_of(client, editor, other)["other_editions"] == []
    assert row_of(client, editor, copy)["other_editions"] == []


def test_what_the_list_does_not_tell_of_is_not_named(
    client: TestClient, url: str, pile: Pile, editor: Header, work: UUID
) -> None:
    hidden = Pile(url, "Andere", shared=False)
    hidden.add("fremder Entwurf", work_id=work)
    foreign = hidden.add("fremd festgeschrieben", work_id=work, frozen=True)
    pile.add("nie geprüft", work_id=work, checked=False)
    draft = pile.add("2021", work_id=work)
    assert row_of(client, editor, draft)["other_editions"] == []

    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, UUID(foreign))  # by its owner: everybody reads it
    assert [one["title"] for one in row_of(client, editor, draft)["other_editions"]] == [
        "fremd festgeschrieben"
    ]


def test_who_follows_some_rows_alone_is_told_the_same_or_nothing(
    client: TestClient, pile: Pile, editor: Header, work: UUID
) -> None:
    pile.add("2009", work_id=work, regions=["DE-BY"])
    new = pile.add("2021", work_id=work)

    # the other is found though the filters leave it out
    for asked in ({"document": new}, {"region": "DE-NW"}, {"limit": 1}):
        [row] = listed(client, editor, **asked)["entries"]
        assert [one["title"] for one in row["other_editions"]] == ["2009"], asked
    [row] = listed(client, editor, document=new, proposals=False)["entries"]
    assert row["other_editions"] is None  # not asked, as no proposal is
