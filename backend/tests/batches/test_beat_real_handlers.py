"""A batch through the handlers themselves (plan M4v B2): a worker with its beat fetches from mock hosts and
converts with pdfplumber, from waiting to the finished conversion. What the other tests write by hand - the
end of a job, the host it met at rest - is written by the jobs here."""

import asyncio
from datetime import timedelta
from functools import partial
from pathlib import Path

import pytest
from psycopg_pool import AsyncConnectionPool

from app.batches.beat import beat
from app.core.storage import FileSystemStorage
from app.core.storage_async import AsyncStorage
from app.jobs.context import JobContext
from app.jobs.handlers import make_handlers
from app.jobs.worker import Worker
from app.sources.fetch_job import LISTED_KIND, fetch_listed
from tests.batches.made import World
from tests.jobs.test_source_check import Network, Sleeps, reply
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

PROSE = Path(__file__).parents[1] / "conversion" / "fixtures" / "prose.pdf"


async def test_a_batch_goes_from_waiting_to_its_conversion_by_the_real_jobs(
    pool: AsyncConnectionPool, world: World, tmp_path: Path
) -> None:
    settings = make_settings(database_url=world.url, convert_timeout_s=60)
    context = JobContext(
        pool=pool, storage=AsyncStorage(FileSystemStorage(tmp_path / "store")), settings=settings
    )
    pdf = reply(200, PROSE.read_bytes(), **{"content-type": "application/pdf"})
    network = Network({"a.example/lp.pdf": pdf, "ruht.example/lp.pdf": reply(429)})
    handlers = make_handlers(context)
    handlers[LISTED_KIND] = partial(fetch_listed, context, transport=network.transport(), sleep=Sleeps())
    batch = world.batch(
        *(world.entry(url=f"https://{host}/lp.pdf") for host in ("a.example", "ruht.example", "weg.example"))
    )
    stop = asyncio.Event()
    worker = Worker(pool, handlers, owner="w", poll_s=0.05, beat=lambda: beat(pool, settings), beat_s=0.05)
    running = asyncio.create_task(worker.run(stop))

    def through() -> bool:
        found = world.rows("SELECT status FROM conversion")
        return found == [{"status": "done"}] and not world.jobs() and not world.jobs(status="running")

    async with asyncio.timeout(60):
        while not through() or world.states(batch)[2][0] != "failed":
            await asyncio.sleep(0.1)
    stop.set()
    await running

    assert world.states(batch) == [
        ("converting", None),  # done: its reckoning is the next step
        ("waiting", "host_resting"),
        ("failed", "download_refused"),
    ]
    [blocks] = world.rows(
        "SELECT count(*) AS count FROM document_block WHERE conversion_id = %s",
        world.item(batch)["conversion_id"],
    )
    assert blocks["count"] > 0
    [rest] = world.rows("SELECT rests, wait_until - now() AS wait FROM batch_item WHERE position = 2")
    assert rest["rests"] == 1 and timedelta(minutes=9) < rest["wait"] <= timedelta(minutes=10)
    assert network.paths().count("ruht.example/lp.pdf") == 1
