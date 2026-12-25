"""How far an extraction has come, as its job reports it (plan M1 6.6): a code the interface words
(frontend JobProgress.vue, ``jobs.progress.<code>``; a test holds the two to each other) with its
parameters, numbers only, reported before the slow step it names and only forward."""

from typing import Literal

import psycopg

from app.jobs.queue import Job, report_progress

ProgressCode = Literal[
    "extract_profile",
    "extract_outline",
    "extract_segments",
    "extract_frame",
    "extract_statements",
    "check_document",
    "repair_units",
    # extract.mem_import (app/sources/mem/import_job.py): the plan read, its wordings looked for
    "mem_read",
    "mem_anchor",
    # the interpretation's steps (app/pipeline/interpretation.py report_step)
    "interpret_decompose",
    "interpret_embed",
    "interpret_link",
    # align.run (app/pipeline/alignment.py)
    "align_concepts",
    # align.choose (app/pipeline/n2_write.py)
    "align_choose",
]


async def report(connection: psycopg.AsyncConnection, job: Job, code: ProgressCode, **params: int) -> None:
    """Note the step the job takes now; LeaseLost where the job is another attempt's."""
    await report_progress(connection, job, code, dict(params))
