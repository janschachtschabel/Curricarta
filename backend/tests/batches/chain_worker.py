"""A worker of the acceptance (tests/test_chain_batch.py), a process of its own so that it can be killed
(``started``); the database's address goes to it through its stdin, so that no failure prints it. The pipe
stays open as long as the test lives: with it the worker ends, also where nobody was left to kill it.

The worker, its beat and its handlers are the service's; four things stand in: the network is the test's
server (chain_sources.reaching), nobody waits for a host's turn, Docling is a reader of the test's pages,
and the model is a function. X5's SHACL check runs in this process, as in the pipeline's tests.

The model answers a unit with the wording of its longest block and bills what was reserved at the most. Each
question is written to the table ``asked`` before its answer: who asked, and the question's hash, which no two
questions of different documents share. With HANG the worker's HANG-th unit is never answered.
"""

import asyncio
import hashlib
import logging
import os
import re
import subprocess
import sys
import threading
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import BinaryIO

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

from app.conversion.job import DOCLING_KIND, convert_source
from app.core.logging import configure_logging
from app.core.settings import Settings
from app.core.storage import FileSystemStorage
from app.core.storage_async import AsyncStorage
from app.jobs.context import JobContext
from app.jobs.handlers import beat_for, make_handlers
from app.jobs.worker import Worker
from app.sources import url_fetch
from app.sources.fetch_job import LISTED_KIND, fetch_listed
from tests.batches.chain_sources import MAX_MB, page_read, reaching
from tests.batches.made import World
from tests.llm.test_client import llm_settings
from tests.support import environment_without_settings, make_settings
from tests.test_chain import Quoting

JOBS_AT_ONCE = 2  # both workers work for the batches: more than one leaves to others, but half the time
BACKEND = Path(__file__).resolve().parents[2]
# Not ``-m``: a conversion's child imports its parent's main module anew, and this one takes seconds
_MAIN = "from tests.batches.chain_worker import main; main()"
# What a failure shows of a worker's log: whole, each line written in the service's form, a library's or one
# with an error's first line too, and of a traceback the places and the error's name, not its words. The
# sources are invented, so nobody's wording is among them
_LINE = re.compile(r"\d{4}-\d\d-\d\d [\d:,]+ \| \w+ *\| .*")
_PLACE = re.compile(r' *File "[^"]*", line \d+, in \S+')
_ERROR = re.compile(r"(?:[a-z_]\w*\.)+[A-Z]\w*(?=:|$)|[A-Z]\w*(?:Error|Exception|Exit|Interrupt)(?=:|$)")
log = logging.getLogger("chain")


def told(said: str, secrets: list[str], *, lines: int = 40) -> str:
    """The last ``lines`` of a worker's log a failure may show, without the ``secrets``; a line
    in the service's form is kept whole, whoever wrote it."""
    kept = [found.group() for line in said.splitlines() for found in [_shown(line)] if found]
    text = "\n".join(kept[-lines:])
    for secret in filter(None, secrets):
        text = text.replace(secret, "<secret>")
    return text


def _shown(line: str) -> re.Match[str] | None:
    return _LINE.match(line) or _PLACE.match(line) or _ERROR.match(line)


def started(
    owner: str, world: World, port: int, store: Path, log_file: Path, *, hang: int = 0
) -> subprocess.Popen[bytes]:
    """The worker ``owner`` in a process of its own, its log in ``log_file``. ``ended`` ends it."""
    with log_file.open("wb") as said:
        process = subprocess.Popen(  # noqa: S603 - this interpreter and a fixed module
            [sys.executable, "-c", _MAIN, owner, str(port), str(store), str(hang)],
            cwd=BACKEND,
            env=environment_without_settings(),
            stdin=subprocess.PIPE,
            stdout=said,
            stderr=subprocess.STDOUT,
        )
    assert process.stdin is not None
    process.stdin.write(world.url.encode() + b"\n")
    process.stdin.flush()
    return process


def ended(process: subprocess.Popen[bytes]) -> None:
    process.kill()
    process.wait(30)
    if process.stdin is not None:
        process.stdin.close()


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


async def work(url: str, owner: str, port: int, store: Path, hang: int) -> None:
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
    configure_logging("INFO", "text", stream=sys.stderr)
    # the pipe under another number, nothing in its place: a conversion's child would inherit it, and on
    # Windows wait at its start for the read below
    leash = os.fdopen(os.dup(0), "rb")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    url = leash.readline().decode().strip()
    threading.Thread(target=_end_with, args=(leash,), daemon=True).start()
    asyncio.run(work(url, owner, int(port), Path(store), int(hang)), loop_factory=asyncio.SelectorEventLoop)


def _end_with(leash: BinaryIO) -> None:
    leash.read()
    log.info("the test is gone: this worker ends")
    os._exit(1)
