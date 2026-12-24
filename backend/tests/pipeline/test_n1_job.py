"""The job around interpret.run's work (plan M3b E2): which documents it refuses, the switch, the next step
made once, and its place among the worker's handlers. What it does to a document: test_n1_decompose.py."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from app.db import decompositions
from app.jobs.handlers import make_handlers
from app.jobs.outcome import PermanentError
from app.jobs.queue import complete, enqueue, release
from app.jobs.worker import Worker
from app.pipeline import n1_batches
from app.pipeline.interpretation import EMBED_KIND, LINK_KIND, RUN_KIND, interpretation_key
from app.pipeline.n1_decompose import interpret_document
from app.usage.admission import MODEL_JOB_KINDS
from tests.pipeline.n1_support import (
    Decomposer,
    a_plan,
    claimed,
    jobs_made,
    n1_context,
    n1_job,
    n1_runs,
)
from tests.pipeline.test_run import a_document, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture, shared with test_run


@pytest.mark.parametrize(("models", "following"), [("", LINK_KIND), ("moz", EMBED_KIND)])
async def test_the_next_step_is_made_once_and_an_attempt_after_it_does_no_new_work(
    setup: Any, tmp_path: Path, database_url: str, models: str, following: str
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.")
    context = n1_context(pool, tmp_path, Decomposer(), database_url, embedding_models=models)
    job = await n1_job(connection, document)

    await interpret_document(context, job)

    assert await rows(connection, "SELECT payload->>'document_id' FROM job WHERE kind = %s", following) == [
        (str(document.id),)
    ]
    # the attempt broke off before its job ended; the next step has ended; there is work again
    await complete(connection, await claimed(connection, following), None)
    await connection.execute("DELETE FROM decomposition")
    await release(connection, job)
    model = Decomposer()
    again = await claimed(connection, RUN_KIND)

    await interpret_document(n1_context(pool, tmp_path, model, database_url, embedding_models=models), again)

    assert (again.id, model.asked, await jobs_made(connection, following)) == (job.id, [], 1)


async def test_what_is_due_is_read_once_the_taking_over_is_committed(
    setup: Any, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.")
    job = await n1_job(connection, document)
    real, free = decompositions.due_statements, []

    async def looked(*given: Any) -> Any:
        # a cancel would wait for the lock on the job's row, an editor for the tree's
        free.append(await rows(connection, "SELECT id FROM job WHERE id = %s FOR UPDATE NOWAIT", job.id))
        return await real(*given)

    monkeypatch.setattr("app.pipeline.n1_decompose.due_statements", looked)
    await interpret_document(n1_context(pool, tmp_path, Decomposer(), database_url), job)

    assert free == [[(job.id,)]]


class TestRefusals:
    async def refused(self, setup: Any, tmp_path: Path, database_url: str, document: Any) -> str:
        pool, connection = setup
        model = Decomposer()
        with pytest.raises(PermanentError) as ended:
            await interpret_document(
                n1_context(pool, tmp_path, model, database_url), await n1_job(connection, document)
            )
        assert (model.asked, await jobs_made(connection, LINK_KIND)) == ([], 0)
        return ended.value.code

    async def test_a_document_gone(self, setup: Any, tmp_path: Path, database_url: str) -> None:
        gone = type("Gone", (), {"id": uuid4(), "owner_id": uuid4()})
        assert await self.refused(setup, tmp_path, database_url, gone) == "document_gone"

    async def test_a_document_imported_from_mem(self, setup: Any, tmp_path: Path, database_url: str) -> None:
        _, connection = setup
        document = await a_plan(connection, "Sie messen Strom.")
        await connection.execute(
            "UPDATE document SET mem_iri = 'https://example.org/plan/1' WHERE id = %s", (document.id,)
        )
        assert await self.refused(setup, tmp_path, database_url, document) == "not_interpretable"

    async def test_a_document_x5_never_checked(self, setup: Any, tmp_path: Path, database_url: str) -> None:
        document = await a_document(setup[1])
        assert await self.refused(setup, tmp_path, database_url, document) == "document_not_checked"

    async def test_a_document_edited_since_its_check(
        self, setup: Any, tmp_path: Path, database_url: str
    ) -> None:
        _, connection = setup
        document = await a_plan(connection, "Sie messen Strom.")
        await connection.execute("UPDATE document SET edited_at = now() WHERE id = %s", (document.id,))
        assert await self.refused(setup, tmp_path, database_url, document) == "document_not_checked"


async def test_a_job_that_waited_when_the_switch_went_off_ends_locked(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    # the handler as the worker has it, not the look alone
    pool, connection = setup
    document = await a_plan(connection, "Sie messen Strom.")
    job_id = await enqueue(
        connection, RUN_KIND, str(document.owner_id), {"document_id": str(document.id)},
        unique_key=interpretation_key(document.id, RUN_KIND),
    )  # fmt: skip
    model = Decomposer()
    context = n1_context(pool, tmp_path, model, database_url, interpretation_enabled=False)
    handler = make_handlers(context)[RUN_KIND]

    assert await Worker(pool, {RUN_KIND: handler}, owner="w1").run_once() is True

    assert await rows(connection, "SELECT status, error->>'code' FROM job WHERE id = %s", job_id) == [
        ("failed", "interpretation_locked")
    ]
    assert (model.asked, await n1_runs(connection, document)) == ([], [])


async def test_the_decomposition_is_a_model_job_the_worker_has_a_handler_for() -> None:
    assert RUN_KIND in make_handlers(context=None)  # type: ignore[arg-type]
    assert RUN_KIND in MODEL_JOB_KINDS
    assert n1_batches.STATEMENTS_PER_REQUEST == 25
