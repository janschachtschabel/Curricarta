"""What the editors' list shows is what a row is sent on by (plan M4 A2): who froze, set a work or an edition
over a change nobody showed them is refused, a repeat makes nothing twice, and a row says what became of a
check, of a publication, and how much of it a person has looked at."""

from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db.editing import CV
from tests.api.interpreted import editor
from tests.api.settling import Header, Pile, client, ids, listed, pile, row_of, settle, work_off
from tests.api.test_document_units import a_run
from tests.api.test_documents import rows, url
from tests.db.l1 import add_node, add_statement

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "pile", "url"]  # the fixtures, shared
WORK = {
    "title": "Physik, Gymnasium, Klassen 5 bis 10",
    "region": "DE-NW",
    "short_title": "physik-gymnasium-5-10",
}
OTHER = {"title": "Kernlehrplan Physik", "region": "DE-NW", "short_title": "kernlehrplan-physik"}


def at(document: str) -> str:
    return f"/api/v1/documents/{document}"


def refused(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["code"]


def ready(client: TestClient, header: Header, pile: Pile, url: str, store: Path) -> dict[str, Any]:
    document = pile.add()
    settle(client, header, row_of(client, header, document))
    work_off(url, store)
    row = row_of(client, header, document)
    assert row["state"] == "ready"
    return row


def test_a_document_checked_again_since_it_was_shown_is_not_frozen(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    shown = ready(client, editor, pile, url, tmp_path)
    document = shown["id"]
    # another editor changes the edition, and checks it: the row is ready again, of another year
    assert client.patch(at(document), headers=editor, json={"edition": "1999"}).status_code == 200
    unchecked = client.post(
        f"{at(document)}/freeze", headers=editor, json={"checked_run": shown["checked_run"]}
    )
    assert refused(unchecked) == (409, "check_owed")  # until then the check that is owed holds it
    client.post(f"{at(document)}/check", headers=editor)
    work_off(url, tmp_path)
    now = row_of(client, editor, document)
    assert (now["state"], now["edition"]) == ("ready", "1999")

    late = client.post(f"{at(document)}/freeze", headers=editor, json={"checked_run": shown["checked_run"]})

    assert refused(late) == (409, "changed_since")
    assert late.json()["details"] == {"checked_run": now["checked_run"]}
    assert rows(url, "SELECT iri, frozen_at FROM document") == [(None, None)]
    taken = client.post(f"{at(document)}/freeze", headers=editor, json={"checked_run": now["checked_run"]})
    assert taken.status_code == 200, taken.text


def test_a_freeze_that_names_no_check_is_taken_as_before(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    document = ready(client, editor, pile, url, tmp_path)["id"]

    assert client.post(f"{at(document)}/freeze", headers=editor, json={}).status_code == 200


def test_violations_accepted_are_those_that_were_shown(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    shown = ready(client, editor, pile, url, tmp_path)
    client.post(f"{at(shown['id'])}/check", headers=editor)
    work_off(url, tmp_path)

    sent = {"checked_run": shown["checked_run"], "accept_violations": True}
    assert refused(client.post(f"{at(shown['id'])}/freeze", headers=editor, json=sent)) == (
        409,
        "changed_since",
    )


def test_a_work_set_by_another_since_is_not_written_over(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    theirs = client.patch(f"{at(document)}/work", headers=editor, json=OTHER).json()["work"]

    late = client.patch(f"{at(document)}/work", headers=editor, json=WORK | {"instead_of": None})

    assert refused(late) == (409, "work_changed")
    assert late.json()["details"] == {"work": {"id": theirs["id"], **OTHER}}
    assert rows(url, "SELECT short_title FROM work") == [(OTHER["short_title"],)]
    taken = client.patch(f"{at(document)}/work", headers=editor, json=WORK | {"instead_of": theirs["id"]})
    assert taken.json()["work"]["short_title"] == WORK["short_title"]


def test_a_work_asked_for_twice_is_made_once(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    sent = WORK | {"instead_of": None}
    made = client.patch(f"{at(document)}/work", headers=editor, json=sent)
    assert made.status_code == 200, made.text

    again = client.patch(f"{at(document)}/work", headers=editor, json=sent)  # the answer was lost

    assert refused(again) == (409, "work_changed")  # with the very work: the page reads that it was made
    assert again.json()["details"] == {"work": {"id": made.json()["work"]["id"], **WORK}}
    assert rows(url, "SELECT count(*) FROM work") == [(1,)]
    # to set the one it has is no change
    same = {"work_id": made.json()["work"]["id"], "instead_of": None}
    assert client.patch(f"{at(document)}/work", headers=editor, json=same).status_code == 200


def test_issuer_and_edition_set_by_another_since_are_not_written_over(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    assert client.patch(at(document), headers=editor, json={"edition": "2020"}).status_code == 200
    sent = {"issuer": "Ministerium", "edition": "2019", "instead_of": {"issuer": None, "edition": None}}

    late = client.patch(at(document), headers=editor, json=sent)

    assert refused(late) == (409, "metadata_changed")
    assert late.json()["details"] == {"now": {"issuer": None, "edition": "2020"}}
    assert rows(url, "SELECT issuer, edition FROM document") == [(None, "2020")]
    seen = sent | {"instead_of": {"issuer": None, "edition": "2020"}}
    for _ in range(2):  # a repeat changes nothing, and is no conflict
        assert client.patch(at(document), headers=editor, json=seen).status_code == 200
    assert rows(url, "SELECT issuer, edition FROM document") == [("Ministerium", "2019")]


def test_a_check_that_failed_is_told_until_one_ends_well(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    document = pile.add()
    settle(client, editor, row_of(client, editor, document))
    assert row_of(client, editor, document)["check_failed"] is None
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE job SET status = 'failed', finished_at = now(), error = '{\"code\": \"failed_for_good\"}'"
        )

    row = row_of(client, editor, document)
    assert (row["state"], row["check_failed"]) == ("check_owed", "failed_for_good")

    client.post(f"{at(document)}/check", headers=editor)
    assert row_of(client, editor, document)["check_failed"] is None
    work_off(url, tmp_path)
    assert row_of(client, editor, document)["check_failed"] is None


@pytest.mark.parametrize("before", ["null", '{"code": "handler_error"}'])
def test_a_check_somebody_cancelled_is_told(
    client: TestClient, url: str, pile: Pile, editor: Header, before: str
) -> None:
    document = pile.add()
    settle(client, editor, row_of(client, editor, document))
    with psycopg.connect(
        url, autocommit=True
    ) as connection:  # what an attempt before it failed for is no word
        connection.execute("UPDATE job SET status = 'cancelled', finished_at = now(), error = %s", (before,))

    row = row_of(client, editor, document)
    assert (row["state"], row["check_failed"]) == ("check_owed", "cancelled")

    client.post(f"{at(document)}/check", headers=editor)
    assert row_of(client, editor, document)["check_failed"] is None


def test_a_check_that_broke_behind_its_run_did_not_fail(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    settle(client, editor, row_of(client, editor, document))
    run = a_run(url, document, "X5")
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE job SET status = 'failed', finished_at = now(), error = '{\"code\": \"x\"}'"
        )
        connection.execute("UPDATE extraction_run SET job_id = (SELECT id FROM job) WHERE id = %s", (run,))
    client.patch(at(document), headers=editor, json={"edition": "2020"})

    row = row_of(client, editor, document)
    assert (row["state"], row["check_failed"]) == ("check_owed", None)


def test_an_extraction_that_failed_is_no_check(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document = pile.add()
    settle(client, editor, row_of(client, editor, document))
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE job SET status = 'failed', kind = 'extract.repair', finished_at = now(),"
            ' error = \'{"code": "x"}\''
        )

    assert row_of(client, editor, document)["check_failed"] is None


def test_a_publication_taken_back_and_a_later_revision_are_told(
    client: TestClient, url: str, pile: Pile, editor: Header, tmp_path: Path
) -> None:
    document = ready(client, editor, pile, url, tmp_path)["id"]
    assert client.post(f"{at(document)}/freeze", headers=editor).status_code == 200
    fresh = row_of(client, editor, document)
    assert (fresh["withdrawn_at"], fresh["later_revision"]) == (None, None)

    copy = client.post(f"{at(document)}/draft-copy", headers=editor).json()["id"]
    assert row_of(client, editor, document)["later_revision"] is None  # a draft is none yet
    client.post(f"{at(copy)}/check", headers=editor)
    work_off(url, tmp_path)
    assert client.post(f"{at(copy)}/freeze", headers=editor).status_code == 200
    row = row_of(client, editor, document)
    assert (row["withdrawn_at"], row["later_revision"]) == (None, 2)
    assert row_of(client, editor, copy)["later_revision"] is None

    said = []
    for _ in range(2):  # taken back a second time it says the last
        client.put(f"{at(document)}/publication", headers=editor, json={"audience": "accounts"})
        assert ids(listed(client, editor)) == ([copy], 1)
        assert client.delete(f"{at(document)}/publication", headers=editor).status_code == 204
        [(back,)] = rows(url, "SELECT withdrawn_at FROM publication_withdrawn")
        said.append(back)
    assert said[0] < said[1]
    told = {row["id"]: row["withdrawn_at"] for row in listed(client, editor)["entries"]}
    assert told[copy] is None
    assert datetime.fromisoformat(told[document]) == back


def test_a_row_says_how_many_of_its_statements_a_person_has_looked_at(
    client: TestClient, url: str, pile: Pile, editor: Header
) -> None:
    document, none = pile.add(), pile.add()
    with psycopg.connect(url, autocommit=True) as connection:
        node = add_node(connection, UUID(document))
        for position, status in enumerate(("rev_proposed", "rev_confirmed", "rev_rejected", "rev_proposed")):
            add_statement(
                connection, UUID(document), node, position=position + 1, review_status_iri=CV + status
            )

    assert row_of(client, editor, document)["statements"] == {"looked_at": 2, "all": 4}
    assert row_of(client, editor, none)["statements"] == {"looked_at": 0, "all": 0}


def test_the_list_is_read_without_its_proposals(client: TestClient, pile: Pile, editor: Header) -> None:
    document = pile.add()

    [polled] = listed(client, editor, proposals=False)["entries"]
    [row] = listed(client, editor)["entries"]

    assert row["proposal"]["work"] is not None
    assert polled == row | {"proposal": None, "other_editions": None}
    assert polled["id"] == document
