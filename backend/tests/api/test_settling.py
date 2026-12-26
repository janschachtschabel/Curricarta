"""The list the editors settle many curricula by (plan M4 A2, app/api/settling.py): whose drafts are on it,
how far each is from its freeze and what is proposed for what it lacks; and the way of a row through the
routes the page asks, with the check a worker runs."""

from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from tests.api.interpreted import editor, stranger
from tests.api.settling import LIST, Header, Pile, client, ids, listed, pile, row_of, settle, work_off
from tests.api.test_documents import PUBLIC, an_account, rows, url
from tests.api.test_node_editing import a_node
from tests.api.test_statement_editing import a_statement
from tests.db.l1 import publish
from tests.support import make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "pile", "stranger", "url"]  # the fixtures, shared


def test_a_row_given_its_work_is_frozen_once_checked(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    document = pile.add()
    a_statement(url, document, a_node(url, document))
    at = f"/api/v1/documents/{document}"

    row = row_of(client, editor, document)
    assert (row["state"], row["missing"]) == ("gaps", ["work", "issuer", "edition"])
    settle(client, editor, row)
    assert row_of(client, editor, document)["state"] == "checking"
    work_off(url, tmp_path)
    row = row_of(client, editor, document)
    assert (row["state"], row["violations"], row["proposal"]) == ("ready", 0, None)
    frozen = client.post(f"{at}/freeze", headers=editor, json={"accept_violations": False})
    assert frozen.status_code == 200, frozen.text
    assert row_of(client, editor, document)["state"] == "frozen"
    shown = {"audience": "accounts", "rights_status": row["rights_status"]}
    published = client.put(f"{at}/publication", headers=editor, json=shown)

    assert published.status_code == 200, published.text
    assert ids(listed(client, editor)) == ([], 0)


def test_a_check_that_finds_a_violation_takes_the_row_out(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    document = pile.add(document_type_iri=None)  # what the shapes ask of every document
    settle(client, editor, row_of(client, editor, document))
    work_off(url, tmp_path)

    row = row_of(client, editor, document)
    refused = client.post(f"/api/v1/documents/{document}/freeze", headers=editor)

    assert row["state"] == "violations" and row["violations"] == 1
    assert refused.json()["details"] == {"violations": 1}
    assert ids(listed(client, editor, state="ready")) == ([], 0)


def test_the_list_is_the_editors(client: TestClient, pile: Pile, stranger: Header, editor: Header) -> None:
    pile.add()

    for header in (stranger, pile.header):
        refused = client.get(LIST, headers=header)
        assert (refused.status_code, refused.json()["code"]) == (403, "not_editor")
    assert client.get(LIST).status_code == 401
    told = listed(client, editor)
    assert (told["iri_base"], told["total"], told["limit"], told["offset"]) == (True, 1, 50, 0)


def test_a_service_without_a_base_says_so(url: str, pile: Pile, editor: Header, tmp_path: Path) -> None:
    document = pile.add()
    app = create_app(make_settings(database_url=url, storage_dir=tmp_path))
    with selector_client(app, base_url=PUBLIC) as bare:
        told = listed(bare, editor)

    assert (told["iri_base"], ids(told)) == (False, ([document], 1))


def test_an_import_and_another_account_s_upload_are_not_listed(
    client: TestClient, url: str, pile: Pile
) -> None:
    editor_id, editor = an_account(url, "Redaktion", ("redaktion",))
    of_another = Pile(url, "Fremde", shared=False)
    of_another.add()
    of_another.add(frozen=True)
    pile.add(mem_iri="https://example.org/lp/1", mem_land_iri="https://example.org/lp/land",
             mem_class_iri="https://example.org/lp/plan", mem_attribution="Erfunden")  # fmt: skip
    pile.add(checked=False)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, pile.add(frozen=True))
    assert ids(listed(client, editor)) == ([], 0)

    another_s_draft = pile.add()  # another account's, of an entry of none
    frozen = pile.add(frozen=True)
    mine = Pile(url, shared=False, owner=editor_id).add()

    found, total = ids(listed(client, editor))
    assert (set(found), total) == ({another_s_draft, frozen, mine}, 3)


def test_the_total_is_that_of_the_state_asked(client: TestClient, pile: Pile, editor: Header) -> None:
    gaps = [pile.add(named=f"Physik Gymnasium Klasse {grade}") for grade in (5, 6, 7)]
    frozen = pile.add(frozen=True)
    elsewhere = pile.add(regions=["DE-BY"])

    assert ids(listed(client, editor, state="frozen")) == ([frozen], 1)
    assert ids(listed(client, editor, state="gaps", region="DE-NW", limit=2)) == (gaps[:0:-1], 3)
    assert ids(listed(client, editor, state="gaps", region="DE-NW", offset=2)) == (gaps[:1], 3)
    assert ids(listed(client, editor, state="gaps", offset=9)) == ([], 4)
    assert ids(listed(client, editor, region="DE-BY")) == ([elsewhere], 1)
    assert ids(listed(client, editor, sector="school"))[1] == 5
    assert ids(listed(client, editor, sector="vocational")) == ([], 0)
    assert client.get(LIST, headers=editor, params={"state": "unread"}).status_code == 422


def test_the_answer_counts_each_state_whatever_state_is_asked(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    def counted(**asked: object) -> object:
        return listed(client, editor, **asked)["counts"]

    none = {"gaps": 0, "check_owed": 0, "checking": 0, "violations": 0, "ready": 0, "frozen": 0}
    assert counted() == none
    bad = pile.add(document_type_iri=None)  # what the shapes ask of every document
    good, owed, waiting = (pile.add() for _ in range(3))
    for document in (bad, good, owed, waiting):
        settle(client, editor, row_of(client, editor, document))
    work_off(url, tmp_path)
    for document in (owed, waiting):
        new = client.patch(f"/api/v1/documents/{document}", headers=editor, json={"title": "Neu"})
        assert new.status_code == 200, new.text
    assert client.post(f"/api/v1/documents/{waiting}/check", headers=editor).status_code == 202
    frozen = [pile.add(frozen=True) for _ in range(2)]
    pile.add(checked=False)  # not on the list
    pile.add(regions=["DE-BY"])
    pile.add()

    all_of_them = {"gaps": 2, "check_owed": 1, "checking": 1, "violations": 1, "ready": 1, "frozen": 2}
    here = all_of_them | {"gaps": 1}
    assert counted() == counted(state="ready") == counted(limit=1, offset=7) == all_of_them
    assert counted(region="DE-NW") == counted(region="DE-NW", state="frozen", sector="school") == here
    assert counted(region="DE-BY") == none | {"gaps": 1}
    assert counted(sector="vocational") == none
    for state, number in all_of_them.items():
        assert listed(client, editor, state=state)["total"] == number
    # who follows some rows, or the states alone, is told none
    assert counted(document=frozen) is counted(proposals=False) is None
    assert counted(document=frozen, proposals=False) is None


def test_a_row_says_what_the_page_sends_back(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add(issuer="Amt")

    row = row_of(client, editor, document)
    [facets] = row.pop("facets")
    [(checked,)] = rows(url, "SELECT id::text FROM extraction_run WHERE stage_iri LIKE '%%X5'")

    assert {name: facets[name] for name in ("revision", "subject", "grades", "disagrees")} == {
        "revision": None, "subject": "physik", "grades": {"grade_from": 5, "grade_to": 10}, "disagrees": [],
    }  # fmt: skip
    [(source, specification)] = rows(
        url,
        "SELECT d.source_id::text, s.id::text FROM document d JOIN specification s ON s.document_id = d.id",
    )
    assert facets["specification_id"] == specification
    assert row == {
        "id": document, "source_id": source, "title": "Kernlehrplan Physik", "sector": "school",
        "regions": ["DE-NW"], "state": "gaps", "missing": ["work", "edition"], "violations": 0,
        "rights_status": "amtlich", "named": False, "revision": 1, "work": None, "issuer": "Amt",
        "edition": None, "disagrees": [], "at_odds": [], "other_editions": [],
        "valid_from": None, "issued": "2019",
        "checked_run": checked, "check_failed": None, "statements": {"looked_at": 0, "all": 0},
        "later_revision": None, "withdrawn_at": None,
        "proposal": {
            "work": {"id": None, "title": "Physik, Gymnasium, Klassen 5 bis 10", "region": "DE-NW",
                     "short_title": "physik-gymnasium-5-10"},
            "issuer": None, "edition": "2019", "unsure": [], "similar_works": [], "same_work": [],
            "unfinished_work": None,
        },
    }  # fmt: skip
