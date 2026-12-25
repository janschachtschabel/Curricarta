"""The gate before each address a job asks other people's hosts for on the register's own account: the
check of its candidates (app/sources/check_job.py) and the fetch of a listed entry
(app/sources/fetch_job.py).

``Gate.hop`` goes before each address of a way, each redirect's too (url_fetch.follow, ``before_hop``):
its origin's robots.txt (app/sources/robots.py) - what it forbids is not asked - and then its host's
turn (CHECK_HOST_INTERVAL_S across all workers, app/sources/throttle.py); so does each address
robots.txt is asked at, its redirects followed. A host that asked to wait (Retry-After, a day at most)
gives no turn meanwhile, and a host the caller put into ``deferred`` is not asked.

Nothing is got round, and no way into the network is opened: which hosts may be asked at all is
checked where each request connects (app/sources/url_fetch.py), after the gate as without it. A gate
serves one job's run: what it read of robots.txt goes with it.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx2

from app.jobs.context import JobContext
from app.sources.robots import MAX_ADDRESS_SIGNS, HostDeferred, Rules, product_token, read_robots
from app.sources.throttle import hold_host, wait_turn
from app.sources.url_fetch import HostNotResolved, UrlNotAllowed

MAX_HOST_SIGNS = 253  # what DNS holds: a longer name resolves nowhere (and host_throttle refuses it)
# What url_check.final_url holds - one number with the longest address robots.txt is matched
# against: a longer one would be asked and its answer not kept, a shorter one forbid seeds
MAX_URL_SIGNS = MAX_ADDRESS_SIGNS
# The answers that ask to wait; their Retry-After says how long
ASKED_TO_WAIT = frozenset({429, 503})
# A server's Retry-After holds its host off this long at most; a host whose next turn lies further
# off than HOST_WAIT_S gives no turn, its addresses waiting for later
MAX_RETRY_AFTER_S = 86_400.0
HOST_WAIT_S = 120.0
Sleep = Callable[[float], Awaitable[None]]


class _NoHost:
    """An origin whose host is not to be asked at all: none of its addresses is."""


class RobotsForbid(Exception):
    """robots.txt forbids the address the way leads to."""


class NotToBeAsked(Exception):
    """The way leads to a host that is not to be asked."""


@dataclass(frozen=True)
class _Deferred:
    """An origin that waits for later, its robots.txt not to be had now for ``resting``: the origin's
    host, or the one a redirect of robots.txt led to."""

    resting: str


class HostRests(Exception):
    """The way leads to a host that is not to be asked now: ``host``. ``resting`` is the one that rests:
    another than ``host`` where its robots.txt led there."""

    def __init__(self, host: str, resting: str | None = None) -> None:
        super().__init__(host)
        self.host = host
        self.resting = resting or host


@dataclass
class Gate:
    context: JobContext
    transport: httpx2.AsyncBaseTransport | None  # the network (tests); None: url_fetch's own
    sleep: Sleep = asyncio.sleep  # the wait for a host's turn
    robots: dict[str, Rules | _NoHost | _Deferred] = field(default_factory=dict)
    host_asked: str = ""  # the host of the address asked last, redirects followed
    # the hosts that wait for later, however the way leads to them
    deferred: set[str] = field(default_factory=set)

    async def hop(self, address: str) -> None:
        """Before each address the way asks: whether its host waits, its origin's robots.txt, then
        its host's turn. An address longer than the register holds (a redirect's: the register's are
        no longer) is not asked, and the address it came from is unreachable: its server set it,
        and the rules of robots.txt are matched against all of it. No address of the way is
        longer than url_check.final_url holds, then."""
        parts = urlsplit(address)
        host = parts.hostname or ""
        self.host_asked = host
        if not host or len(host) > MAX_HOST_SIGNS or len(address) > MAX_URL_SIGNS:
            raise NotToBeAsked
        if host in self.deferred:
            raise HostRests(host)
        # one origin however the address spells it: "WWW.Example.de" is where a redirect to
        # "www.example.de" leads
        rules = await self._rules(f"{parts.scheme.lower()}://{parts.netloc.lower()}")
        if isinstance(rules, _Deferred):
            raise HostRests(host, rules.resting)
        if isinstance(rules, _NoHost):
            raise NotToBeAsked
        if not rules.allows(address):
            raise RobotsForbid
        if not await self._turn(host):
            raise HostRests(host)

    async def hold(self, host: str, retry_after: str | None) -> None:
        """Give ``host`` no turn, in any worker, for as long as its server asked; as before where it
        did not say how long."""
        if (seconds := retry_after_s(retry_after)) is not None:
            async with self.context.pool.connection() as connection:
                await hold_host(connection, host, seconds)

    async def _rules(self, origin: str) -> Rules | _NoHost | _Deferred:
        if origin not in self.robots:
            self.robots[origin] = await self._read_rules(origin)
        return self.robots[origin]

    async def _read_rules(self, origin: str) -> Rules | _NoHost | _Deferred:
        """The origin's rules, robots.txt asked as a document is: each hop of its way in its
        host's turn, no host that waits asked. _Deferred: the origin waits for later, as does
        the host on the way asked last where robots.txt could not be had - the one that asked to
        wait or gave no answer now, the one refused where a redirect led, or, where the
        redirect's address may not be asked at all, the one that sent it on."""
        settings = self.context.settings
        asked = ""  # the host robots.txt was asked of last, its redirects followed

        async def hop(address: str) -> None:
            nonlocal asked
            asked = urlsplit(address).hostname or ""
            askable = asked and len(asked) <= MAX_HOST_SIGNS and asked not in self.deferred
            if not askable or not await self._turn(asked):
                raise HostRests(asked)

        try:
            return await read_robots(
                origin,
                product_token(settings.fetch_user_agent),
                transport=self.transport,
                user_agent=settings.fetch_user_agent,
                before_hop=hop,
            )
        except HostRests as waiting:
            return _Deferred(waiting.resting)
        except HostDeferred as deferred:
            self.deferred.add(asked)
            await self.hold(asked, deferred.retry_after)
            return _Deferred(asked)
        except HostNotResolved as error:
            return _Deferred(asked) if error.transient else _NoHost()
        except UrlNotAllowed:
            return _NoHost()

    async def _turn(self, host: str) -> bool:
        return await wait_turn(
            self.context.pool,
            host,
            self.context.settings.check_host_interval_s,
            sleep=self.sleep,
            max_wait_s=HOST_WAIT_S,
        )


def retry_after_s(value: str | None) -> float | None:
    """How long the server asked to wait (seconds, or a date), within a day; None if it said nothing
    that reads as either."""
    if value is None:
        return None
    if value.isascii() and value.isdigit():  # isdigit alone takes "²", which float() refuses
        seconds = float(value)
    else:
        try:
            until = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):  # OverflowError: a year past any datetime
            return None
        until = until if until.tzinfo else until.replace(tzinfo=UTC)
        seconds = (until - datetime.now(UTC)).total_seconds()
    return min(max(seconds, 0.0), MAX_RETRY_AFTER_S)
