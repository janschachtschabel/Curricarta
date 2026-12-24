"""The job around interpret.link's work (plan M3b E5): the documents it refuses, the switch, the last step
made once, and its place among the worker's handlers."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from app.jobs.handlers import make_handlers
from app.jobs.queue import enqueue
from app.jobs.worker import Worker
from app.pipeline import n1_link_batches
from app.pipeline.interpretation import EMBED_KIND, LINK_KIND, interpretation_key
from app.pipeline.n1_link import link_document
from app.usage.admission import MODEL_JOB_KINDS
from tests.pipeline.n1_link_support import (
    Chooser,
    a_plan_of,
    link_job,
    linked,
    links_of,
)
from tests.pipeline.n1_support import jobs_made, n1_context, n1_runs
from tests.pipeline.test_run import a_document, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixtures


@pytest.mark.parametrize(("models", "embeds"), [("", 0), ("m2v", 1)])
async def test_the_last_step_is_made_once(
    setup: Any, tmp_path: Path, database_url: str, models: str, embeds: int
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom")
    context = n1_context(pool, tmp_path, Chooser(), database_url, embedding_models=models)
    job = await link_job(connection, document)

    await link_document(context, job)
    assert await jobs_made(connection, EMBED_KIND) == embeds
    if embeds:
        await connection.execute("DELETE FROM concept_link")
        await link_document(context, job)  # an attempt after it does no new work
        assert await jobs_made(connection, EMBED_KIND) == 1
        assert await links_of(connection, document) == []


async def test_a_document_gone_or_imported_is_refused(setup: Any, tmp_path: Path, database_url: str) -> None:
    pool, connection = setup
    context = n1_context(pool, tmp_path, Chooser(), database_url)
    gone = type("Gone", (), {"id": uuid4(), "owner_id": uuid4()})
    assert await linked(connection, gone, context) == "document_gone"
    document = await a_document(connection)
    await connection.execute(
        "UPDATE document SET mem_iri = 'https://example.org/plan/1' WHERE id = %s", (document.id,)
    )
    assert await linked(connection, document, context) == "not_interpretable"
    assert await n1_runs(connection, document) == []


async def test_a_job_that_waited_when_the_switch_went_off_ends_locked(
    setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom")
    job_id = await enqueue(
        connection, LINK_KIND, str(document.owner_id), {"document_id": str(document.id)},
        unique_key=interpretation_key(document.id, LINK_KIND),
    )  # fmt: skip
    model = Chooser()
    handler = make_handlers(n1_context(pool, tmp_path, model, database_url, interpretation_enabled=False))

    assert await Worker(pool, {LINK_KIND: handler[LINK_KIND]}, owner="w1").run_once() is True

    assert await rows(connection, "SELECT status, error->>'code' FROM job WHERE id = %s", job_id) == [
        ("failed", "interpretation_locked")
    ]
    assert (model.asked, await n1_runs(connection, document)) == ([], [])


async def test_the_choice_is_a_model_job_the_worker_has_a_handler_for() -> None:
    assert LINK_KIND in make_handlers(context=None)  # type: ignore[arg-type]
    assert LINK_KIND in MODEL_JOB_KINDS
    assert n1_link_batches.ENTRIES_PER_REQUEST == 10
