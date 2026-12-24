"""How far a document's interpretation has come, as the API tells who reads the document's content
(app/api/interpretation.py; plan M3b F2): its step, its statements counted, the last run of each part."""

from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.domain.wording import text_hash
from app.pipeline.interpretation import EMBED_KIND, LINK_KIND, RUN_KIND, interpretation_keys
from tests.api.interpreted import Interpreted, a_step, admin, at, editor, interpreting, made
from tests.api.test_documents import url
from tests.db.concept_rows import add_competency, add_concept
from tests.db.interpretation_rows import add_decomposition, add_link
from tests.db.l1 import CV, add_run, add_statement
from tests.pipeline.n1_link_support import NONE, Asked, Chooser, a_plan_of, choice, linked, new_label
from tests.pipeline.n1_support import n1_context
from tests.pipeline.test_run import setup

pytestmark = pytest.mark.pg
__all__ = ["admin", "editor", "interpreting", "made", "setup", "url"]  # the fixtures, shared


def test_the_status_names_the_step_that_waits(
    interpreting: TestClient, url: str, made: Interpreted, editor: dict[str, str], admin: dict[str, str]
) -> None:
    assert interpreting.get(at(made), headers=made.header).json()["step"] is None
    run, embed, _, _ = interpretation_keys(made.document)
    a_step(url, made, run, RUN_KIND, "done")
    job = a_step(url, made, embed, EMBED_KIND)

    step = interpreting.get(at(made), headers=made.header).json()["step"]

    assert (step["kind"], step["status"], step["job_id"]) == (EMBED_KIND, "queued", str(job))
    by_editor = interpreting.get(at(made), headers=editor).json()["step"]
    assert (by_editor["kind"], by_editor["job_id"]) == (EMBED_KIND, None)  # not theirs to follow
    by_admin = interpreting.get(at(made), headers=admin).json()["step"]
    assert by_admin["job_id"] == str(job)
    cancelled = interpreting.post(f"/api/v1/jobs/{job}/cancel", headers=admin)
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

    assert counts() == {
        "decomposed": 1, "due": 0, "cut": 0, "unformed": 0, "too_long": 0, "stale": 0, "unreviewed": 1,
    }  # fmt: skip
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

    assert counts() == {
        "decomposed": 1, "due": 2, "cut": 0, "unformed": 0, "too_long": 0, "stale": 1, "unreviewed": 2,
    }  # fmt: skip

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


def test_what_the_model_failed_on_is_counted_whichever_run_noted_it(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    with psycopg.connect(url, autocommit=True) as connection:

        def statement(position: int, verbatim: str) -> dict[str, str]:
            made_now = add_statement(
                connection, made.document, made.node, position=position, verbatim=verbatim
            )
            return {"statement": str(made_now), "text_hash": text_hash(verbatim)}

        def ran(cut: list[Any], unformed: list[Any], part: str = "decompose") -> None:
            run = add_run(connection, made.document, "stage_N1")
            result = {"part": part, "empty": [], "cut": cut, "unformed": unformed}
            connection.execute("UPDATE extraction_run SET result = %s WHERE id = %s", (Jsonb(result), run))

        cut, unformed, both, linked, reworded = (statement(n, f"Sie prüfen {n}.") for n in range(2, 7))
        done = {"statement": str(made.statement), "text_hash": text_hash("Die Lernenden planen ihre Arbeit.")}
        ran([each | {"cap": 1} for each in (cut, both, done, reworded | {"text_hash": "0" * 64})],
            [unformed, both])  # fmt: skip
        ran([linked | {"cap": 1}], [], "link")  # of the other part
        ran([], [])  # the next run asked none of them, and says nothing of them

    told = interpreting.get(at(made), headers=made.header).json()["statements"]

    assert {name: told[name] for name in ("decomposed", "due", "cut", "unformed")} == {
        "decomposed": 1, "due": 2, "cut": 2, "unformed": 1,
    }  # fmt: skip


def test_the_last_run_of_each_part_says_what_it_left(
    interpreting: TestClient, url: str, made: Interpreted
) -> None:
    assert interpreting.get(at(made), headers=made.header).json()["runs"] == []
    became = {"decomposed": 3, "empty": 1, "cut": 2, "unformed": 1, "unanswered": 1, "too_long": 1}
    done = {"part": "decompose", "asked": 9, "cut": [], "unformed": [], "counts": became}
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
        (decomposed,) = interpreting.get(at(made), headers=made.header).json()["runs"]
        assert (decomposed["part"], decomposed["outcome"], decomposed["counts"]) == (
            "decompose", "done", became,
        )  # fmt: skip
        assert decomposed["finished_at"] is not None

        ran(broken, "failed")  # its counts are not told, its notes are
        (decomposed,) = interpreting.get(at(made), headers=made.header).json()["runs"]
        assert (decomposed["outcome"], decomposed["counts"]) == (
            "failed", {"empty": 0, "cut": 1, "unformed": 0},
        )  # fmt: skip


@pytest.mark.anyio
async def test_the_step_that_links_tells_its_texts_and_none_of_the_statements(
    setup: Any, interpreting: TestClient, admin: dict[str, str], url: str, tmp_path: Path
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Licht", "Kraft", titles=["Aufgaben"])
    await connection.execute("DELETE FROM decomposition WHERE object_text = 'Kraft'")  # due again
    with psycopg.connect(url, autocommit=True) as sync:
        down = add_concept(sync, document.id, "Schall", review_status_iri=CV + "rev_rejected")

    def choose(entry: Asked) -> Any:
        if entry.text == "Aufgaben":
            return choice(entry)  # it names no concept
        return (
            choice(entry, newLabel="Schall", granularity="topic")
            if entry.text == "Licht"
            else (new_label(entry))
        )

    assert await linked(connection, document, n1_context(pool, tmp_path, Chooser(choose), url)) == "done"

    cursor = await connection.execute("SELECT result -> 'empty' FROM extraction_run")
    ((noted,),) = await cursor.fetchall()
    assert [each["rejected"] for each in noted if "rejected" in each] == [[str(down)]]
    answer = interpreting.get(f"/api/v1/documents/{document.id}/interpretation", headers=admin)
    assert answer.status_code == 200, answer.text
    (run,) = answer.json()["runs"]
    assert (run["part"], run["outcome"], run["counts"]) == (
        "link", "done", NONE | {"linked": 1, "none": 1, "rejected": 1},
    )  # fmt: skip
    assert answer.json()["statements"] == {
        "decomposed": 2, "due": 1, "cut": 0, "unformed": 0, "too_long": 0, "stale": 0, "unreviewed": 2,
    }  # fmt: skip
