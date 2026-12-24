"""The interpretation of a document through the API (app/api/interpretation.py; plan M3b F2): started by its
owner, one chain at a time and only where the service has it switched on. How far it has come:
test_interpretation_status.py."""

import threading
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.pipeline.extraction import CHECK_KIND, REPAIR_KIND, unique_key
from app.pipeline.interpretation import EMBED_KIND, RUN_KIND, interpretation_keys
from tests.api.interpreted import Interpreted, a_step, admin, at, editor, interpreting, made, stranger
from tests.api.test_documents import client, hidden_from_its_owner, rows, spend_all, url
from tests.api.test_sources_edit import until_waiting
from tests.support import lock_held

pytestmark = pytest.mark.pg
__all__ = ["admin", "client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared


def test_its_owner_starts_the_interpretation(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    started = interpreting.post(at(made), headers=made.header)

    assert started.status_code == 202, started.text
    assert (started.json()["kind"], started.json()["status"]) == (RUN_KIND, "queued")
    job = started.json()["id"]
    assert rows(url, "SELECT lane, payload, unique_key FROM job") == [
        (str(made.owner), {"document_id": str(made.document)}, interpretation_keys(made.document)[0])
    ]
    audited = "SELECT subject, details FROM audit_log WHERE action = 'interpretation.start'"
    assert rows(url, audited) == [(f"document:{made.document}", {"job": job})]

    spend_all(url, made.owner)  # following the one that waits asks for nothing
    again = interpreting.post(at(made), headers=made.header)
    assert (again.status_code, again.json()["id"]) == (200, job)
    by_editor = interpreting.post(at(made), headers=editor)
    assert (by_editor.status_code, by_editor.json()["code"]) == (403, "not_owner")


def test_a_step_further_on_is_followed_too(interpreting: TestClient, url: str, made: Interpreted) -> None:
    job = a_step(url, made, interpretation_keys(made.document)[3], EMBED_KIND)

    started = interpreting.post(at(made), headers=made.header)

    assert (started.status_code, started.json()["id"]) == (200, str(job))


def test_a_locked_interpretation_starts_nothing(client: TestClient, url: str, made: Interpreted) -> None:
    refused = client.post(at(made), headers=made.header)

    assert (refused.status_code, refused.json()["code"]) == (409, "interpretation_locked")
    assert rows(url, "SELECT count(*) FROM job") == [(0,)]
    assert rows(url, "SELECT count(*) FROM rate_event") == [(0,)]
    # what was read before goes on being read
    read = client.get(at(made), headers=made.header).json()
    assert (read["enabled"], read["closed"]) == (False, "interpretation_locked")
    assert read["statements"]["unreviewed"] == 1


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("DELETE FROM extraction_run WHERE document_id = %s", "not_checked"),
        ("UPDATE document SET edited_at = now() WHERE id = %s", "not_checked"),
        ("UPDATE document SET mem_iri = 'https://example.org/plan' WHERE id = %s", "not_interpretable"),
    ],
    ids=["never checked", "edited since", "import"],
)
def test_what_is_not_to_be_interpreted_is_refused(
    interpreting: TestClient, url: str, made: Interpreted, change: str, code: str
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(change, (made.document,))
    spend_all(url, made.owner)  # the document's reason goes first

    refused = interpreting.post(at(made), headers=made.header)

    assert (refused.status_code, refused.json()["code"]) == (409, code)
    assert interpreting.get(at(made), headers=made.header).json()["closed"] == code
    assert rows(url, "SELECT count(*) FROM job") == [(0,)]


def test_a_start_is_refused_while_a_repair_waits_or_runs(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    # X5 has checked the document still: only the job tells that its statements are about to be written anew
    job = a_step(url, made, unique_key(made.document), REPAIR_KIND)
    spend_all(url, made.owner)

    refused = interpreting.post(at(made), headers=made.header)

    assert (refused.status_code, refused.json()["code"]) == (409, "job_open")
    assert refused.json()["details"] == {"job_id": str(job)}
    assert rows(url, "SELECT count(*) FROM job") == [(1,)]


def test_a_check_waiting_keeps_no_interpretation_from_starting(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    a_step(url, made, unique_key(made.document), CHECK_KIND)  # it writes no statement

    started = interpreting.post(at(made), headers=made.header)

    assert started.status_code == 202, started.text


def test_a_start_is_admitted_as_any_model_job(interpreting: TestClient, url: str, made: Interpreted) -> None:
    spend_all(url, made.owner)

    refused = interpreting.post(at(made), headers=made.header)

    assert (refused.status_code, refused.json()["code"]) == (403, "no_budget")
    assert rows(url, "SELECT count(*) FROM job") == [(0,)]


def test_a_step_waiting_when_the_switch_goes_off_is_not_followed(
    client: TestClient, url: str, made: Interpreted
) -> None:
    a_step(url, made, interpretation_keys(made.document)[0], RUN_KIND)

    refused = client.post(at(made), headers=made.header)

    assert (refused.status_code, refused.json()["code"]) == (409, "interpretation_locked")


def test_an_open_step_is_followed_though_the_check_is_owed_by_now(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    job = a_step(url, made, interpretation_keys(made.document)[0], RUN_KIND)
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("UPDATE document SET edited_at = now() WHERE id = %s", (made.document,))

    followed = interpreting.post(at(made), headers=made.header)

    assert (followed.status_code, followed.json()["id"]) == (200, str(job))


def test_a_frozen_document_is_interpreted(interpreting: TestClient, url: str, made: Interpreted) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s",
            ("https://example.org/plan/1", made.document),
        )

    assert interpreting.get(at(made), headers=made.header).json()["closed"] is None
    started = interpreting.post(at(made), headers=made.header)
    assert started.status_code == 202, started.text


def test_two_starts_at_once_make_one_job(interpreting: TestClient, url: str, made: Interpreted) -> None:
    answers: list[Any] = []

    def start() -> None:
        answers.append(interpreting.post(at(made), headers=made.header))

    starting = [threading.Thread(target=start) for _ in range(2)]
    with lock_held(url, f"SELECT lock_node_tree('{made.document}')", at_most_s=30):
        for each in starting:
            each.start()
        until_waiting(url, 2)
    for each in starting:
        each.join(30)

    assert sorted(answer.status_code for answer in answers) == [200, 202]
    assert len({answer.json()["id"] for answer in answers}) == 1
    assert rows(url, "SELECT count(*) FROM job") == [(1,)]


def test_a_stranger_sees_no_interpretation(
    interpreting: TestClient, url: str, made: Interpreted, stranger: dict[str, str]
) -> None:
    for answer in every_way(interpreting, made, stranger):
        assert (answer.status_code, answer.json()["code"]) == (404, "no_document")
    for answer in every_way(interpreting, made, {}):
        assert answer.status_code == 401
    assert rows(url, "SELECT count(*) FROM job") == [(0,)]


def test_a_hidden_entry_hides_its_interpretation(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    hidden_from_its_owner(url, str(made.document))

    for answer in every_way(interpreting, made, made.header):
        assert (answer.status_code, answer.json()["code"]) == (403, "file_hidden")
    assert interpreting.get(at(made), headers=editor).status_code == 200


def every_way(client: TestClient, made: Interpreted, header: dict[str, str]) -> list[Any]:
    item = {"kind": "decomposition", "id": str(made.decomposition), "revision": 1}
    holder = {"kind": "decomposition", "id": str(made.decomposition)}
    return [
        client.post(at(made), headers=header),
        client.get(at(made), headers=header),
        client.get(f"{at(made)}/next", headers=header, params={"kind": "unreviewed"}),
        client.get(f"{at(made)}/statements/{made.statement}", headers=header),
        client.get(f"{at(made)}/nodes/{made.node}", headers=header),
        client.post(f"{at(made)}/review", headers=header, json={"status": "confirmed", "items": [item]}),
        client.put(
            f"{at(made)}/links", headers=header, json={"holder": holder, "concept_id": str(made.node)}
        ),
    ]
