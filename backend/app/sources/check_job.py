"""The job source.check: every address of the register's candidates looked at once (plan M1, 2.5;
Gesamtplan §7.5).

The candidates are the entries of no account - the seeds - with an address and no file yet. Each
address is asked once, however many entries hold it, unless a check found it out before: what
was found goes to url_check at once (app/db/url_checks.py), so a job run again - another attempt,
a later start - goes on where the last stopped, and a candidate seeded since at an address
checked before takes what was found there. The addresses are taken host by host in turn. Every
address asked, each redirect's too, goes through the gate (app/sources/polite.py): its origin's
robots.txt - what it forbids is not fetched - and then its host's turn. Nothing of a body is stored:
it is streamed and hashed (app/sources/url_probe.py).

Nothing is got round: no other user agent, no archive or mirror instead. A server that asks to
wait (429, 503) is noted and holds its host off for as long as it says (Retry-After, a day at
most), its robots.txt's too; no answer for now (502, 504, a timeout, a broken connection) is
noted as unavailable. Both are asked again by a later check, and the host waits for it - its
other addresses, and every redirect to it - as does a host whose name does not resolve now or
whose robots.txt cannot be had now; their addresses are noted nowhere and stay unchecked. The
candidates at the address follow: reachable for an answer of 2xx, unreachable for any other or
none, unchanged for a request to wait.
"""

import asyncio
from dataclasses import dataclass, replace
from itertools import zip_longest
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx2
import psycopg

from app.db.url_checks import UrlCheck, catch_up, record_check, unchecked_addresses
from app.jobs.context import JobContext
from app.jobs.queue import Job, enqueue, report_progress
from app.sources.polite import (
    ASKED_TO_WAIT,
    MAX_HOST_SIGNS,
    MAX_RETRY_AFTER_S,
    Gate,
    HostRests,
    NotToBeAsked,
    RobotsForbid,
    Sleep,
)
from app.sources.polite import retry_after_s as _retry_after_s
from app.sources.register import CheckOutcome, RegisterStatus
from app.sources.url_fetch import BadAnswer, DownloadError, HostNotResolved, TooManyRedirects, UrlNotAllowed
from app.sources.url_probe import Probe, probe

# with the two names of the gate's by which this job's tests know them
__all__ = ["KIND", "MAX_RETRY_AFTER_S", "REGISTER_STATUS", "_retry_after_s", "check_sources", "enqueue_check"]

KIND = "source.check"
MIB = 2**20
# What the candidates at an address become; a request to wait leaves them as they were
REGISTER_STATUS: dict[CheckOutcome, RegisterStatus | None] = {
    "reachable": "reachable",
    "too_large": "reachable",
    "refused": "unreachable",
    "throttled": None,
    "server_error": "unreachable",
    "unavailable": "unreachable",
    "unreachable": "unreachable",
    "robots": "unreachable",
}
# What a later check asks again; the host's other addresses wait for it
ASKED_AGAIN: frozenset[CheckOutcome] = frozenset({"throttled", "unavailable"})
_NO_ANSWER_NOW = frozenset({502, 504})
# One check at a time: two starts at once would each find none waiting and enqueue one
_START_LOCK = int.from_bytes(b"cca-chk", "big")


async def enqueue_check(connection: psycopg.AsyncConnection, lane: str) -> tuple[UUID | None, UUID | None]:
    """A new check of ``lane``, unless one waits or runs: (the new one, the one there). Called in a
    transaction, whose end releases the lock."""
    await connection.execute("SELECT pg_advisory_xact_lock(%s)", (_START_LOCK,))
    cursor = await connection.execute(
        "SELECT id FROM job WHERE kind = %s AND status IN ('queued', 'running') ORDER BY created_at LIMIT 1",
        (KIND,),
    )
    found = await cursor.fetchone()
    if found is not None:
        return None, found[0]
    return await enqueue(connection, KIND, lane, {}), None


@dataclass(frozen=True)
class Deferral:
    """The address waits for a later check, and so do the other addresses of ``host``."""

    host: str


async def check_sources(
    context: JobContext,
    job: Job,
    *,
    transport: httpx2.AsyncBaseTransport | None = None,
    sleep: Sleep = asyncio.sleep,
) -> dict[str, Any]:
    """Look at every address not checked for good; ``transport`` is the network and ``sleep`` the
    wait for a host's turn (tests). ``checked`` counts what was found for good, ``deferred`` what
    a later check asks again."""
    async with context.pool.connection() as connection:
        await catch_up(connection, REGISTER_STATUS)
        addresses = in_turn(await unchecked_addresses(connection, ASKED_AGAIN))
    gate = Gate(context, transport, sleep)
    checked = deferred = 0
    for done, url in enumerate(addresses, start=1):
        host = urlsplit(url).hostname or ""
        found = Deferral(host) if host in gate.deferred else await _look_at(gate, url, host)
        async with context.pool.connection() as connection:
            if isinstance(found, Deferral):
                gate.deferred.add(found.host)
                deferred += 1
            else:
                await record_check(connection, found, REGISTER_STATUS[found.outcome])
                if found.outcome in ASKED_AGAIN:
                    gate.deferred.add(gate.host_asked)
                    deferred += 1
                else:
                    checked += 1
            await report_progress(connection, job, "checking", {"done": done, "total": len(addresses)})
    return {"checked": checked, "deferred": deferred, "deferred_hosts": sorted(gate.deferred)}


def in_turn(addresses: list[str]) -> list[str]:
    """The addresses host by host in turn: a host's next one comes after every other host's."""
    by_host: dict[str, list[str]] = {}
    for url in addresses:
        by_host.setdefault(urlsplit(url).hostname or "", []).append(url)
    return [url for turn in zip_longest(*by_host.values()) for url in turn if url is not None]


async def _look_at(gate: Gate, url: str, host: str) -> UrlCheck | Deferral:
    """What was found at ``url``, or that it waits for a later check."""
    gate.host_asked = host
    if not host or len(host) > MAX_HOST_SIGNS:
        return UrlCheck(url, "unreachable")
    settings = gate.context.settings
    try:
        found = await probe(
            url,
            max_bytes=settings.max_upload_mb * MIB,
            transport=gate.transport,
            user_agent=settings.fetch_user_agent,
            before_hop=gate.hop,
        )
    except RobotsForbid:
        return UrlCheck(url, "robots")
    except HostRests as waiting:
        return Deferral(waiting.host)
    except HostNotResolved as error:
        return Deferral(gate.host_asked) if error.transient else UrlCheck(url, "unreachable")
    except (NotToBeAsked, UrlNotAllowed, BadAnswer, TooManyRedirects):
        return UrlCheck(url, "unreachable")  # no answer there can be, or none that can be used
    except DownloadError:
        return UrlCheck(url, "unavailable")  # no answer for now: a timeout, a broken connection
    checked = _found(url, found)
    if checked.outcome == "throttled":
        await gate.hold(gate.host_asked, found.retry_after)
    return checked


def _found(url: str, found: Probe) -> UrlCheck:
    last = found.chain[-1]
    answered = UrlCheck(
        url,
        "refused",
        status_code=found.status_code,
        final_url=last if len(found.chain) > 1 else None,
        content_type=found.content_type,
        last_modified=found.last_modified,
    )
    if 200 <= found.status_code < 300:
        if found.too_large:
            return replace(answered, outcome="too_large", detected_type=found.kind)
        return replace(
            answered, outcome="reachable", detected_type=found.kind, size=found.size, sha256=found.sha256
        )
    if found.status_code in ASKED_TO_WAIT:
        return replace(answered, outcome="throttled")
    if found.status_code in _NO_ANSWER_NOW:
        return replace(answered, outcome="unavailable")
    if found.status_code >= 500:
        return replace(answered, outcome="server_error")
    return answered  # 4xx, or a 1xx: the server answered, with no document
