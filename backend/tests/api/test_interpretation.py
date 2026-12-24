"""The interpretation of a document through the API (app/api/interpretation.py; plan M3b F2): started by its
owner, one chain at a time and only where the service has it switched on; how far it has come, told to who
reads the document's content."""

import threading
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.pipeline.interpretation import EMBED_KIND, LINK_KIND, RUN_KIND, interpretation_keys
from tests.api.interpreted import Interpreted, editor, interpreting, made, stranger
from tests.api.test_documents import client, end_job, hidden_from_its_owner, rows, spend_all, url
from tests.api.test_sources_edit import until_waiting
from tests.db.concept_rows import add_competency, add_concept
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.db.l1 import CV, add_run, add_statement
from tests.support import lock_held

pytestmark = pytest.mark.pg
__all__ = ["client", "editor", "interpreting", "made", "stranger", "url"]  # the fixtures, shared


def at(made: Interpreted) -> str:
    return f"/api/v1/documents/{made.document}/interpretation"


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


def test_a_start_is_admitted_as_any_model_job(interpreting: TestClient, url: str, made: Interpreted) -> None:
    spend_all(url, made.owner)

    refused = interpreting.post(at(made), headers=made.header)

    assert (refused.status_code, refused.json()["code"]) == (403, "no_budget")
    assert rows(url, "SELECT count(*) FROM job") == [(0,)]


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


def test_the_status_names_the_step_that_waits(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str]
) -> None:
    assert interpreting.get(at(made), headers=made.header).json()["step"] is None
    run, embed, _, _ = interpretation_keys(made.document)
    a_step(url, made, run, RUN_KIND, "done")
    job = a_step(url, made, embed, EMBED_KIND)

    step = interpreting.get(at(made), headers=made.header).json()["step"]

    assert (step["kind"], step["status"], step["job_id"]) == (EMBED_KIND, "queued", str(job))
    by_editor = interpreting.get(at(made), headers=editor).json()["step"]
    assert (by_editor["kind"], by_editor["job_id"]) == (EMBED_KIND, None)  # not theirs to follow
    cancelled = interpreting.post(f"/api/v1/jobs/{job}/cancel", headers=made.header)
    assert cancelled.status_code == 200
    step = interpreting.get(at(made), headers=made.header).json()["step"]
    assert (step["kind"], step["status"]) == (EMBED_KIND, "cancelled")


def test_the_step_that_ended_last_is_named_with_its_error(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    run, _, link, _ = interpretation_keys(made.document)
    a_step(url, made, link, LINK_KIND, "done")
    failed = a_step(url, made, run, RUN_KIND)
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "UPDATE job SET status = 'failed', finished_at = now(), error = %s WHERE id = %s",
            (Jsonb({"code": "answer_cut", "message": "said to the operator alone"}), failed),
        )

    step = interpreting.get(at(made), headers=made.header).json()["step"]

    assert (step["kind"], step["status"], step["error_code"]) == (RUN_KIND, "failed", "answer_cut")


def test_the_status_counts_the_statements(interpreting: TestClient, url: str, made: Interpreted) -> None:
    def counts() -> dict[str, int]:
        return dict(interpreting.get(at(made), headers=made.header).json()["statements"])

    assert counts() == {"decomposed": 1, "due": 0, "stale": 0, "unreviewed": 1}
    with psycopg.connect(url, autocommit=True) as connection:
        add_statement(connection, made.document, made.node, position=2, verbatim="Sie prüfen.")  # due
        outdated = add_statement(connection, made.document, made.node, position=3, verbatim="Sie wählen.")
        add_decomposition(connection, made.document, outdated)  # of another wording
        down = add_statement(
            connection, made.document, made.node, position=4, review_status_iri=CV + "rev_rejected"
        )
        add_decomposition(connection, made.document, down)
        content = add_statement(
            connection, made.document, made.node, position=5, statement_kind_iri=CV + "kind_content"
        )
        concept = add_concept(connection, None)
        add_link(connection, made.document, "statement_id", content, concept)

    assert counts() == {"decomposed": 1, "due": 2, "stale": 1, "unreviewed": 2}

    with psycopg.connect(url, autocommit=True) as connection:
        decide = "UPDATE decomposition SET review_status_iri = %s WHERE id = %s"
        connection.execute(decide, (CV + "rev_confirmed", made.decomposition))
        connection.execute("UPDATE concept_link SET review_status_iri = %s", (CV + "rev_confirmed",))
        assert counts()["unreviewed"] == 0
        add_link(connection, made.document, "decomposition_id", made.decomposition, concept)
        assert counts()["unreviewed"] == 1
        # what was turned down leaves nothing to review, nor does what nobody is asked any more
        connection.execute(decide, (CV + "rev_rejected", made.decomposition))
        assert counts()["unreviewed"] == 0
        connection.execute(decide, (CV + "rev_confirmed", made.decomposition))
        connection.execute("DELETE FROM concept_link")
        add_link(
            connection, made.document, "decomposition_id", made.decomposition,
            add_competency(connection, None, concept), relation="expresses",
        )  # fmt: skip
        assert counts()["unreviewed"] == 1
        connection.execute(
            "UPDATE statement_addressee SET addressee_iri = %s WHERE statement_id = %s",
            (CV + "addr_educator", made.statement),
        )
        assert counts()["unreviewed"] == 0


def test_the_last_run_of_each_part_says_what_it_left(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    assert interpreting.get(at(made), headers=made.header).json()["runs"] == []
    became = {"decomposed": 3, "empty": 1, "cut": 2, "unformed": 1, "unanswered": 1, "too_long": 1}
    done = {"part": "decompose", "asked": 9, "cut": [], "unformed": [], "counts": became}
    link = {"part": "link", "counts": {"linked": 5, "cut": 1}}
    said = {"statement": str(made.statement), "text_hash": "0" * 64}
    broken = {"part": "decompose", "answered": True, "empty": [], "cut": [said | {"cap": 1}], "unformed": []}
    with psycopg.connect(url, autocommit=True) as connection:

        def ran(result: dict[str, Any], outcome: str | None) -> None:
            run = add_run(connection, made.document, "stage_N1")
            connection.execute(
                "UPDATE extraction_run SET outcome = %s, result = %s,"
                " finished_at = CASE WHEN %s::text IS NOT NULL THEN now() END WHERE id = %s",
                (outcome, Jsonb(result), outcome, run),
            )

        ran(broken, "failed")
        ran(done, "done")
        ran(link, "done")
        decomposed, linked = interpreting.get(at(made), headers=made.header).json()["runs"]
        assert (decomposed["part"], decomposed["outcome"], decomposed["counts"]) == (
            "decompose", "done", became,
        )  # fmt: skip
        assert decomposed["finished_at"] is not None
        assert (linked["part"], linked["counts"]) == ("link", {"linked": 5, "cut": 1})

        ran(broken, "failed")  # its counts are not told, its notes are
        (decomposed, _) = interpreting.get(at(made), headers=made.header).json()["runs"]
        assert (decomposed["outcome"], decomposed["counts"]) == (
            "failed", {"empty": 0, "cut": 1, "unformed": 0},
        )  # fmt: skip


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
        client.get(f"{at(made)}/statements/{made.statement}", headers=header),
        client.post(f"{at(made)}/review", headers=header, json={"status": "confirmed", "items": [item]}),
        client.put(
            f"{at(made)}/links", headers=header, json={"holder": holder, "concept_id": str(made.node)}
        ),
    ]


def a_step(url: str, made: Interpreted, key: str, kind: str, ended: str | None = None) -> UUID:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO job_lane (lane) VALUES (%s) ON CONFLICT DO NOTHING", (str(made.owner),)
        )
        cursor = connection.execute(
            "INSERT INTO job (id, kind, lane, payload, unique_key) VALUES (gen_random_uuid(), %s, %s, %s, %s)"
            " RETURNING id",
            (kind, str(made.owner), Jsonb({"document_id": str(made.document)}), key),
        )
        found = cursor.fetchone()
    assert found is not None
    if ended is not None:
        end_job(url, str(found[0]), ended)
    return UUID(str(found[0]))
