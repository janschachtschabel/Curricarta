"""Whose account a stage's requests are charged to (app/pipeline/asking.py)."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from app.pipeline.run import extract_document
from tests.pipeline.test_run import Model, a_document, a_job, context_of, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture, shared with test_run


async def test_a_document_s_requests_are_charged_to_its_owner_whoever_s_lane_the_job_is_in(
    in_process_shacl: None, setup: Any, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    job = await a_job(connection, document.id, uuid4())  # the lane of another account

    await extract_document(context_of(pool, tmp_path, Model(), database_url), job)

    booked = await rows(
        connection,
        "SELECT DISTINCT usage.account_id, usage.purpose, stage_iri FROM llm_usage AS usage"
        " JOIN extraction_run AS run ON run.id = usage.run_id WHERE usage.job_id = %s ORDER BY purpose",
        job.id,
    )
    stage = "https://w3id.org/wlo/curriculum/vocab#stage_"
    assert booked == [
        (document.owner_id, "x1.outline", stage + "X1"),
        (document.owner_id, "x1.profile", stage + "X1"),
        (document.owner_id, "x3.frame", stage + "X3"),
        (document.owner_id, "x4.unit", stage + "X4"),
    ]
