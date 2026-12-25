"""The job source.fetch_listed: the file of a listed entry - one of no account - fetched as its host
allows (plan M4v, B1): each address of the way first passes its origin's robots.txt and waits for its
host's turn, and a server that asks to wait is left alone.

The network is a mock transport, or the pinned one over recorded connections; the waits for a turn
are kept instead of slept, and the times are the database's. The database and the store are real."""

import asyncio
import socket
from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpcore2
import httpx2
import pytest
from psycopg_pool import AsyncConnectionPool

from app.jobs.context import JobContext
from app.jobs.handlers import make_handlers
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, claim, enqueue
from app.jobs.state import job_state
from app.sources.fetch_job import LISTED_KIND, fetch_listed
from app.sources.polite import HOST_WAIT_S
from app.sources.throttle import hold_host
from app.sources.url_fetch import DownloadError, PinnedBackend, pinned_transport
from tests.jobs.test_source_check import Network, Sleeps, add_entry, reply
from tests.jobs.test_source_fetch import PDF, context, source_row, unresolved
from tests.sources.test_url_fetch import PUBLIC, RecordingBackend, http_answer

__all__ = ["context"]  # the fixture, from test_source_fetch

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

A = "https://a.example"
GIVES_PDF = reply(200, PDF, **{"content-type": "application/pdf"})


async def listed(context: JobContext, url: str = f"{A}/lp.pdf", **columns: Any) -> tuple[UUID, Job]:
    """An entry of no account, and its fetch as a worker holds it."""
    source_id = await add_entry(context, url, **columns)
    async with context.pool.connection() as connection:
        await enqueue(connection, LISTED_KIND, "editor", {"source_id": str(source_id)})
        job = await claim(connection, "w1", [LISTED_KIND], 60)
    assert job is not None
    return source_id, job


async def refused(
    context: JobContext, job: Job, transport: httpx2.AsyncBaseTransport, sleeps: Sleeps | None = None
) -> str:
    """The code the job ends with, for good."""
    with pytest.raises(PermanentError) as failed:
        await fetch_listed(context, job, transport=transport, sleep=sleeps or Sleeps())
    return failed.value.code


async def status_of(context: JobContext, source_id: UUID) -> str:
    return str((await source_row(context, source_id))["register_status"])


async def rest_of(context: JobContext, host: str) -> float:
    """The seconds until ``host`` may be asked again; none or less: now."""
    async with context.pool.connection() as connection:
        cursor = await connection.execute(
            "SELECT extract(epoch FROM next_at - clock_timestamp()) FROM host_throttle WHERE host = %s",
            (host,),
        )
        found = await cursor.fetchone()
    return float(found[0]) if found else 0.0


async def test_a_listed_entry_gets_its_file_and_stays_of_no_account(context: JobContext) -> None:
    source_id, job = await listed(context)
    network = Network({"a.example/lp.pdf": GIVES_PDF})

    await fetch_listed(context, job, transport=network.transport(), sleep=Sleeps())

    row = await source_row(context, source_id)
    assert (row["register_status"], row["file_name"], row["owner_id"]) == ("acquired", "lp.pdf", None)
    assert network.paths() == ["a.example/robots.txt", "a.example/lp.pdf"]
    async with context.pool.connection() as connection:
        cursor = await connection.execute(
            "SELECT method, account_id, chain FROM acquisition WHERE source_id = %s", (source_id,)
        )
        assert await cursor.fetchall() == [("url", None, [f"{A}/lp.pdf"])]


async def test_a_listed_address_robots_forbid_is_not_fetched(context: JobContext) -> None:
    source_id, job = await listed(context, f"{A}/intern/lp.pdf")
    network = Network(
        {
            "a.example/robots.txt": reply(200, b"User-agent: *\nDisallow: /intern/\n"),
            "a.example/intern/lp.pdf": GIVES_PDF,
        }
    )

    assert await refused(context, job, network.transport()) == "robots_forbidden"

    assert network.paths() == ["a.example/robots.txt"]
    assert await status_of(context, source_id) == "unreachable"  # as the check has it


async def test_two_fetches_of_one_host_keep_their_distance(context: JobContext, database_url: str) -> None:
    first, second = await listed(context, f"{A}/1.pdf"), await listed(context, f"{A}/2.pdf")
    network = Network({"a.example/1.pdf": GIVES_PDF, "a.example/2.pdf": GIVES_PDF})
    sleeps = Sleeps()
    # a worker of its own beside the first: another pool, another connection
    async with AsyncConnectionPool(database_url, min_size=1, max_size=2, open=False) as pool:
        beside = JobContext(pool=pool, storage=context.storage, settings=context.settings)
        await asyncio.gather(
            fetch_listed(context, first[1], transport=network.transport(), sleep=sleeps),
            fetch_listed(beside, second[1], transport=network.transport(), sleep=sleeps),
        )

    # four requests, robots.txt twice: the first at once, each next one CHECK_HOST_INTERVAL_S (2 s) later
    assert len(network.asked) == 4
    assert [round(wait) for wait in sorted(sleeps.waits)] == [2, 4, 6]


async def test_a_fetch_goes_through_the_gate_at_every_redirect(context: JobContext) -> None:
    source_id, job = await listed(context, f"{A}/start")
    network = Network(
        {
            "a.example/start": reply(302, location="/weiter"),
            "a.example/weiter": reply(302, location="https://b.example/geheim/lp.pdf"),
            "b.example/robots.txt": reply(200, b"User-agent: *\nDisallow: /geheim/\n"),
            "b.example/geheim/lp.pdf": GIVES_PDF,
        }
    )
    sleeps = Sleeps()

    assert await refused(context, job, network.transport(), sleeps) == "robots_forbidden"

    assert network.paths() == [
        "a.example/robots.txt",
        "a.example/start",
        "a.example/weiter",
        "b.example/robots.txt",
    ]
    assert [round(wait) for wait in sleeps.waits] == [2, 4]  # a.example's second and third turn
    assert await status_of(context, source_id) == "unreachable"


async def test_the_gate_opens_no_way_into_the_network(context: JobContext) -> None:
    # robots.txt allows everything and the host's turn is there: where a redirect leads is still
    # checked at the connection, for robots.txt of the next host too
    source_id, job = await listed(context, "http://a.example/start")
    addresses = {"a.example": PUBLIC, "intern.example": "10.0.0.7"}
    network = RecordingBackend(
        [
            http_answer("404 Not Found", b""),
            http_answer("302 Found", b"", Location="http://intern.example/lp.pdf"),
            http_answer(),
        ]
    )
    pinned = pinned_transport(PinnedBackend(lambda host: [addresses[host]], network))

    assert await refused(context, job, pinned) == "url_not_allowed"

    assert [connection["host"] for connection in network.connections] == [PUBLIC, PUBLIC]
    assert await status_of(context, source_id) == "unreachable"


async def test_an_entry_inside_the_network_is_never_asked(context: JobContext) -> None:
    source_id, job = await listed(context, "http://intern.example/lp.pdf")
    nowhere = pinned_transport(PinnedBackend(lambda host: ["10.0.0.7"], httpcore2.AsyncMockBackend([])))

    assert await refused(context, job, nowhere) == "url_not_allowed"

    assert await status_of(context, source_id) == "unreachable"


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize("asked_for", ["3600", None], ids=["an-hour", "no-time"])
async def test_a_host_that_asks_to_wait_rests_and_the_job_says_so(
    context: JobContext, status: int, asked_for: str | None
) -> None:
    source_id, job = await listed(context)
    headers = {} if asked_for is None else {"retry-after": asked_for}
    network = Network({"a.example/lp.pdf": reply(status, **headers)})

    # the first attempt ends it: the queue's next ones, seconds later, would only press the server
    assert job.attempts < job.max_attempts
    assert await refused(context, job, network.transport()) == "host_resting"

    rest = await rest_of(context, "a.example")
    assert 3500 < rest <= 3600 if asked_for else rest < 10
    assert await status_of(context, source_id) == "unchecked"  # a request to wait says nothing of the file
    async with context.pool.connection() as connection:
        state = await job_state(connection, job.id, None)
    # the host that rests, for whoever asks from when on: a redirect may have led to another's
    assert state is not None and state.progress == {"code": "host_resting", "params": {"host": "a.example"}}


async def test_the_host_a_redirect_led_to_is_the_one_that_rests(context: JobContext) -> None:
    _, job = await listed(context)
    network = Network(
        {
            "a.example/lp.pdf": reply(302, location="https://b.example/lp.pdf"),
            "b.example/lp.pdf": reply(429, **{"retry-after": "3600"}),
        }
    )

    assert await refused(context, job, network.transport()) == "host_resting"

    assert await rest_of(context, "b.example") > 3500
    assert await rest_of(context, "a.example") < 10


async def test_a_host_at_rest_is_not_asked(context: JobContext) -> None:
    _, job = await listed(context)
    async with context.pool.connection() as connection:
        await hold_host(connection, "a.example", HOST_WAIT_S + 60)
    network = Network({"a.example/lp.pdf": GIVES_PDF})
    sleeps = Sleeps()

    assert await refused(context, job, network.transport(), sleeps) == "host_resting"

    assert (network.asked, sleeps.waits) == ([], [])


async def test_a_host_whose_robots_txt_cannot_be_had_now_rests(context: JobContext) -> None:
    source_id, job = await listed(context)
    network = Network(
        {"a.example/robots.txt": reply(503, **{"retry-after": "600"}), "a.example/lp.pdf": GIVES_PDF}
    )

    assert await refused(context, job, network.transport()) == "host_resting"

    assert network.paths() == ["a.example/robots.txt"]
    assert 500 < await rest_of(context, "a.example") <= 600
    assert await status_of(context, source_id) == "unchecked"


async def test_the_host_robots_txt_led_to_is_named_as_the_one_that_rests(context: JobContext) -> None:
    _, job = await listed(context)
    network = Network(
        {
            "a.example/robots.txt": reply(302, location="https://b.example/robots.txt"),
            "b.example/robots.txt": reply(503, **{"retry-after": "600"}),
        }
    )

    assert await refused(context, job, network.transport()) == "host_resting"

    assert await rest_of(context, "b.example") > 500
    async with context.pool.connection() as connection:
        state = await job_state(connection, job.id, None)
    assert state is not None and state.progress == {"code": "host_resting", "params": {"host": "b.example"}}


async def test_a_host_that_came_to_rest_during_the_wait_is_not_asked(context: JobContext) -> None:
    # another worker's request was answered with a request to wait while this one slept for its turn
    source_id, job = await listed(context)
    network = Network({"a.example/lp.pdf": GIVES_PDF})

    async def meanwhile(seconds: float) -> None:
        async with context.pool.connection() as connection:
            await hold_host(connection, "a.example", 3600)

    with pytest.raises(PermanentError) as failed:
        await fetch_listed(context, job, transport=network.transport(), sleep=meanwhile)

    assert failed.value.code == "host_resting"
    assert network.paths() == ["a.example/robots.txt"]  # its first turn came without a wait
    assert await status_of(context, source_id) == "unchecked"


async def test_a_name_that_never_resolves_ends_the_job(context: JobContext) -> None:
    source_id, job = await listed(context)

    assert await refused(context, job, unresolved(socket.EAI_NONAME)) == "url_not_allowed"

    assert await status_of(context, source_id) == "unreachable"


@pytest.mark.parametrize(
    ("answer", "code", "status"),
    [
        (reply(404), "download_refused", "unreachable"),
        (
            reply(200, b"\x89PNG\r\n no document", **{"content-type": "image/png"}),
            "unsupported_type",
            "reachable",
        ),
        (reply(302, location="/lp.pdf"), "too_many_redirects", "reachable"),
    ],
    ids=["refused", "no-document", "loop"],
)
async def test_any_other_answer_ends_as_the_fetch_of_an_import_does(
    context: JobContext, answer: Callable[[httpx2.Request], httpx2.Response], code: str, status: str
) -> None:
    source_id, job = await listed(context)

    assert await refused(context, job, Network({"a.example/lp.pdf": answer}).transport()) == code

    assert await status_of(context, source_id) == status


async def test_a_server_s_error_is_tried_again_by_the_queue(context: JobContext) -> None:
    source_id, job = await listed(context)
    network = Network({"a.example/lp.pdf": reply(500)})

    with pytest.raises(DownloadError):
        await fetch_listed(context, job, transport=network.transport(), sleep=Sleeps())

    assert await status_of(context, source_id) == "unchecked"


async def test_the_worker_runs_the_fetch_of_a_listed_entry(context: JobContext) -> None:
    # a kind of its own: a worker of an older image, which knows no gate, does not take it
    assert LISTED_KIND == "source.fetch_listed"
    assert LISTED_KIND in make_handlers(context)
