"""A worker of the acceptance (tests/test_chain_batch.py), a process of its own so that it can be killed
(``started``); the database's address goes to it in its environment, where no failure prints it.

The worker, its beat and its handlers are the service's; four things stand in: the network is the test's
server (chain_sources.reaching), nobody waits for a host's turn, Docling is a reader of the test's pages,
and the model is a function. X5's SHACL check runs in this process, as in the pipeline's tests.

The model answers a unit with the wording of its longest block and bills what was reserved at the most. Each
question is written to the table ``asked`` before its answer: who asked, and the question's hash, which no two
questions of different documents share. With HANG the worker's HANG-th unit is never answered.
"""

import asyncio
import hashlib
import os
import subprocess
import sys
from dataclasses import replace
from functools import partial
from pathlib import Path

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

from app.conversion.job import DOCLING_KIND, convert_source
from app.core.settings import Settings
from app.core.storage import FileSystemStorage
from app.core.storage_async import AsyncStorage
from app.jobs.context import JobContext
from app.jobs.handlers import beat_for, make_handlers
from app.jobs.worker import Worker
from app.sources import url_fetch
from app.sources.fetch_job import LISTED_KIND, fetch_listed
from tests.batches.chain_sources import MAX_MB, page_read, reaching
from tests.llm.test_client import llm_settings
from tests.support import environment_without_settings, make_settings
from tests.test_chain import Quoting

JOBS_AT_ONCE = 2  # both workers work for the batches: more than one leaves to others, but half the time
BACKEND = Path(__file__).resolve().parents[2]
# Not ``-m``: a conversion's child imports its parent's main module anew, and this one takes seconds
_MAIN = "from tests.batches.chain_worker import main; main()"


def started(
    owner: str, url: str, port: int, store: Path, log: Path, *, hang: int = 0
) -> subprocess.Popen[bytes]:
    """The worker ``owner`` in a process of its own, what it says written to ``log``."""
    with log.open("wb") as said:
        return subprocess.Popen(  # noqa: S603 - this interpreter and a fixed module
            [sys.executable, "-c", _MAIN, owner, str(port), str(store), str(hang)],
            cwd=BACKEND,
            env=environment_without_settings() | {"CHAIN_DATABASE_URL": url},
            stdout=said,
            stderr=subprocess.STDOUT,
        )


def chain_settings(url: str, store: Path) -> Settings:
    """Of the API and the workers alike. The limits of a minute are out of the way: with those the service has
    as shipped, fifty sources wait for minutes, and that is all they do."""
    return make_settings(
        database_url=url,
        storage_dir=store,
        conversion_engines="pdfplumber,docling",
        max_upload_mb=MAX_MB,
        batch_jobs_at_once=JOBS_AT_ONCE,
        url_imports_per_minute=10_000,
        conversions_per_minute=10_000,
        model_starts_per_minute=10_000,
    )


class Billing:
    def __init__(self, url: str, owner: str, hang: int) -> None:
        self.url, self.owner, self.hang = url, owner, hang
        self.model = Quoting()

    async def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        answer: ModelResponse = self.model(messages, info)
        said = "\n".join(str(getattr(part, "content", "")) for message in messages for part in message.parts)
        hangs = "=== EINHEIT ===" in said and len(self.model.units) == self.hang
        async with await psycopg.AsyncConnection.connect(self.url, autocommit=True) as connection:
            await connection.execute(
                "INSERT INTO asked (owner, question, hangs) VALUES (%s, %s, %s)",
                (self.owner, hashlib.sha256(said.encode()).hexdigest(), hangs),
            )
            # of this worker's one job, the least any request under way holds: never more than its own
            cursor = await connection.execute(
                "SELECT min(r.input_tokens) FROM usage_reservation r JOIN job j ON j.id = r.job_id"
                " WHERE j.lease_owner = %s",
                (self.owner,),
            )
            [held] = await cursor.fetchone() or (0,)
        if hangs:
            await asyncio.Event().wait()
        return replace(answer, usage=RequestUsage(input_tokens=held, output_tokens=1_358))


async def nobody_waits(_seconds: float) -> None:
    pass


async def work(owner: str, port: int, store: Path, hang: int) -> None:
    url = os.environ["CHAIN_DATABASE_URL"]
    async with AsyncConnectionPool(url, min_size=1, max_size=8, open=False) as pool:
        model = FunctionModel(Billing(url, owner, hang), settings={"max_tokens": 4_000})
        context = JobContext(
            pool,
            AsyncStorage(FileSystemStorage(store)),
            chain_settings(url, store),
            llm=llm_settings(),
            model=lambda: model,
        )
        handlers = make_handlers(context)
        handlers[LISTED_KIND] = partial(fetch_listed, context, sleep=nobody_waits)
        handlers[DOCLING_KIND] = partial(convert_source, context, convert=page_read)
        worker = Worker(
            pool, handlers, owner=owner, poll_s=0.05, beat=beat_for(context, handlers), beat_s=0.1
        )
        patched = pytest.MonkeyPatch()  # in this process, which ends with the worker: never undone
        patched.setattr(url_fetch, "pinned_transport", lambda: reaching(port))
        _shacl_here(patched)
        await worker.run(asyncio.Event())


def _shacl_here(patched: pytest.MonkeyPatch) -> None:
    """As the fixture in_process_shacl (tests/conftest.py) does it."""
    from app.pipeline import shacl_child, x5_stage
    from tests.shacl_in_process import parsed_once, shacl_in_process

    patched.setattr(shacl_child, "_parsed", parsed_once)
    patched.setattr(x5_stage, "shacl_check", shacl_in_process)


def main() -> None:
    owner, port, store, hang = sys.argv[1:]
    asyncio.run(work(owner, int(port), Path(store), int(hang)), loop_factory=asyncio.SelectorEventLoop)
