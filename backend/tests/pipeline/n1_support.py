"""What the tests of N1's decomposition (app/pipeline/n1_decompose.py) share: a checked document, its job,
and a model that decomposes what its question lists - found by the wordings, as requests asked side
by side come in no set order."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo
from pydantic_ai.usage import RequestUsage

from app.db.decompositions import due_statements
from app.db.documents import Document
from app.db.nodes import write_subtree
from app.jobs.context import JobContext
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, account_lane, claim, complete, enqueue
from app.pipeline.interpretation import RUN_KIND, interpretation_key
from app.pipeline.n1_decompose import interpret_document
from tests.db.test_editing import extracted
from tests.db.test_freeze import checked
from tests.db.test_nodes import node, statement
from tests.pipeline.test_run import CV, a_document, context_of, rows
from tests.pipeline.test_x3_frame import prompt_of
from tests.support import make_settings

_ASKED = re.compile(r"^(a\d+) \| (\w+) \| (.*)\nWortlaut: (.*)$", re.M)


def entry(key: str, action: str, object_text: str = "", **changes: Any) -> dict[str, Any]:
    return {
        "statementId": key, "actionText": action, "operatorLemma": action or None, "objectText": object_text,
        "conditionText": None, "qualityCriterion": None, "developmentQualifier": None, "autonomy": None,
        "knowledgeType": None, "competenceDimension": None,
    } | changes  # fmt: skip


class Decomposer:
    """Answers "Sie messen Ströme." with the action "messen" on "Ströme", a wording of ``empty`` with an entry
    that names no action, and leaves those of ``left_out`` out. ``asked`` are the wordings of each request."""

    def __init__(self, *, empty: Sequence[str] = (), left_out: Sequence[str] = ()) -> None:
        self.asked: list[list[str]] = []
        self.prompts: list[str] = []
        self.empty, self.left_out = empty, left_out

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = prompt_of(messages)
        self.prompts.append(prompt)
        self.asked.append(asked_in(messages))
        entries = []
        for key, _, _, wording in _ASKED.findall(prompt):
            if wording in self.left_out:
                continue
            _, action, *rest = wording.rstrip(".").split(" ")
            entries.append(entry(key, "") if wording in self.empty else entry(key, action, " ".join(rest)))
        return answered({"decompositions": entries}, info)


def answered(answer: Mapping[str, Any], info: AgentInfo) -> ModelResponse:
    usage = RequestUsage(input_tokens=1_000, output_tokens=100)
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, json.dumps(answer))], usage=usage)


def asked_in(messages: list[ModelMessage]) -> list[str]:
    """The wordings a request asks about."""
    return [wording for _, _, _, wording in _ASKED.findall(prompt_of(messages))]


def wordings(count: int) -> list[str]:
    return [f"Sie messen Strom {number}." for number in range(1, count + 1)]


async def a_plan(
    connection: psycopg.AsyncConnection, *verbatim: str, token_limit: int | None = None
) -> Document:
    """A document of one node with these learning outcomes, extracted and checked."""
    document = await a_document(connection, token_limit=token_limit)
    said = tuple(statement(wording) for wording in verbatim)
    await write_subtree(connection, document.id, node(original_title="Elektrik", statements=said))
    await extracted(connection, document)
    await checked(connection, document)
    return document


async def n1_job(connection: psycopg.AsyncConnection, document: Any) -> Job:
    """The first step of the document's interpretation, running."""
    await enqueue(
        connection, RUN_KIND, account_lane(document.owner_id), {"document_id": str(document.id)},
        unique_key=interpretation_key(document.id, RUN_KIND),
    )  # fmt: skip
    return await claimed(connection, RUN_KIND)


async def claimed(connection: psycopg.AsyncConnection, kind: str) -> Job:
    job = await claim(connection, "w1", [kind], 60)
    assert job is not None
    return job


def n1_context(pool: Any, tmp_path: Path, model: Any, database_url: str, **settings: Any) -> JobContext:
    """The worker's context with the interpretation switched on; one request at a time unless said."""
    values = {"interpretation_enabled": True, "extract_concurrency": 1} | settings
    return replace(
        context_of(pool, tmp_path, model, database_url),
        settings=make_settings(database_url=database_url, **values),
    )


async def n1_runs(connection: psycopg.AsyncConnection, document: Any) -> list[tuple[Any, ...]]:
    """The document's runs of N1 as (outcome, result), in the order they began."""
    return await rows(
        connection,
        "SELECT outcome, result FROM extraction_run WHERE document_id = %s AND stage_iri = %s"
        " ORDER BY started_at, id",
        document.id, CV + "stage_N1",
    )  # fmt: skip


async def decomposed(connection: psycopg.AsyncConnection, document: Any) -> list[str]:
    """The wordings of the statements that have a decomposition, in the document's order."""
    found = await rows(
        connection,
        "SELECT s.verbatim FROM statement s WHERE s.document_id = %s"
        " AND EXISTS (SELECT FROM decomposition d WHERE d.statement_id = s.id) ORDER BY s.position",
        document.id,
    )
    return [verbatim for (verbatim,) in found]


async def statement_named(
    connection: psycopg.AsyncConnection, document: Any, verbatim: str
) -> tuple[UUID, int, str]:
    """The id, revision and hash of the document's statement of this wording."""
    [found] = await rows(
        connection,
        "SELECT id, revision, text_hash FROM statement WHERE document_id = %s AND verbatim = %s",
        document.id, verbatim,
    )  # fmt: skip
    return found[0], found[1], found[2]


async def jobs_made(connection: psycopg.AsyncConnection, kind: str) -> int:
    [(count,)] = await rows(connection, "SELECT count(*) FROM job WHERE kind = %s", kind)
    return int(count)


async def a_model_of(connection: Any, document: Any, *labels: str) -> None:
    """A competency model with these dimensions, as X3 keeps one."""
    [(made,)] = await rows(connection, "SELECT gen_random_uuid()")
    await connection.execute("INSERT INTO entity (id, kind) VALUES (%s, 'frame_part')", (made,))
    dimensions = [{"code": None, "label": label, "parentLabel": None} for label in labels]
    await connection.execute(
        "INSERT INTO frame_part (id, document_id, part_kind, content, origin_scheme, origin_iri,"
        " review_status_scheme, review_status_iri, position)"
        " VALUES (%s, %s, 'competencyModels', %s, %s, %s, %s, %s, 1)",
        (
            made, document.id, Jsonb({"title": "Kompetenzbereiche", "dimensions": dimensions}),
            CV + "Origins", CV + "orig_model", CV + "ReviewStatuses", CV + "rev_proposed",
        ),
    )  # fmt: skip


def cut(info: AgentInfo) -> ModelResponse:
    """An answer cut at the output cap, mid-way."""
    part = ToolCallPart(info.output_tools[0].name, '{"decompositions": [')
    usage = RequestUsage(input_tokens=1_000, output_tokens=4_000)
    return ModelResponse(parts=[part], usage=usage, finish_reason="length")


async def due(connection: Any, document: Any) -> list[str]:
    return [found.verbatim for found in await due_statements(connection, document.id)]


Fails = Callable[[AgentInfo], ModelResponse]


def unformed(info: AgentInfo) -> ModelResponse:
    return answered({}, info)


class Failing:
    """``fails`` where a request asks for one of ``hard``, any where None; else decomposes. ``asked`` counts
    the statements of each request, those asked again for their form with them."""

    def __init__(self, fails: Fails, hard: list[str] | None) -> None:
        self.fails, self.hard, self.model = fails, hard, Decomposer()
        self.asked: list[int] = []

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked = asked_in(messages)
        self.asked.append(len(asked))
        if self.hard is None or any(wording in asked for wording in self.hard):
            return self.fails(info)
        return self.model(messages, info)


async def started(connection: Any, document: Any, context: Any) -> str:
    """How a start of the job ended; the job done with, for the next."""
    job = await n1_job(connection, document)
    try:
        await interpret_document(context, job)
    except PermanentError as ended:
        return ended.code
    finally:
        await complete(connection, job, None)
    return "done"
