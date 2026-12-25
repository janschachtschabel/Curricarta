"""``python -m app.authority.fetch <folder> [wikidata] [gnd] [esco] [kldb] [wikipedia] [--pins <file.json>]``:
the dumps of authority data (app/authority/files.py) fetched into ``<folder>`` and checked against their list,
by size and SHA-256; where none is named, every source of the list but the optional one, Wikipedia. Run by the
operator, with the net and without the database or any setting: app/authority/load.py has it the other way
round.

It asks the net only for a file that is not as pinned: run again, or after the files were copied into the
folder by hand, it checks, offline. A file without an address (ESCO's) is never fetched: the log names it, to
be copied. A fetch is written to ``<name>.part`` and takes the file's name once it is as pinned; until then,
and where it fails, what was there stays. A redirect is followed to another host too, by https alone: some
sources keep their files on one, and it is the size and the SHA-256 that say whether it is the file. Exit code
0 when every file is as pinned, 1 when one is not (each named on stderr) or a source has none pinned, 2 for a
call amiss.

``--pins`` names the operator's own list, whose sources take the place of the pinned ones
(app/authority/pins.py); one that is amiss is a call amiss.
"""

import argparse
import asyncio
import contextlib
import logging
import sys
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, get_args

import httpx2

from app.authority.files import DUMPS, NEXT_STEP, Dump, DumpFile, unasked
from app.authority.pins import PinsRefused, with_pins
from app.conversion.models import ModelFile, differing
from app.core.logging import configure_logging
from app.db.authority import Source

log = logging.getLogger("app.authority.fetch")  # also when run as __main__

SOURCES: Final[tuple[Source, ...]] = get_args(Source)
READ_TIMEOUT_S = 30.0
# One file, redirects included: a server sending a byte every 29 s would hold the command for ever. A file
# that needs longer is copied by hand
TOTAL_TIMEOUT_S = 3600.0
MAX_REDIRECTS = 3
# On Windows a virus scanner may hold a new file for a moment, and it cannot take its name meanwhile
REPLACE_TRIES: Final = 10
REPLACE_PAUSE_S = 0.5
# The name alone: whose installation asks is none of a source's business. And the file as it lies there:
# packed for the way, its bytes would not be those pinned
HEADERS: Final = {"User-Agent": "Curricarta", "Accept-Encoding": "identity"}
_GONE: Final = f": the source no longer has this edition; {NEXT_STEP}"
# An address may name no edition (the KldB's): it has the new file one day, and no 404
_OTHER: Final = f": the source may have a newer edition there; {NEXT_STEP}"


class Refused(Exception):
    """An answer that is not the pinned file, in words without its address: that may be a signed one."""


class NotGiven(Refused):
    """An answer without a file, by its status."""

    def __init__(self, status: int) -> None:
        super().__init__(f"the server answered {status}")
        self.status = status


def main(
    argv: Sequence[str] | None = None,
    *,
    dumps: Mapping[Source, Dump] = DUMPS,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> int:
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("--pins")
    try:
        options, args = parser.parse_known_args(sys.argv[1:] if argv is None else list(argv))
    except argparse.ArgumentError:  # --pins without its file
        options, args = argparse.Namespace(pins=None), []
    # a source first: the folder was forgotten, and every source would go into one of that name
    if not args or args[0] in SOURCES or set(args[1:]) - set(SOURCES):
        log.error(
            "usage: python -m app.authority.fetch <folder> %s [--pins <file.json>]",
            " ".join(f"[{source}]" for source in SOURCES),
        )
        return 2
    if options.pins is not None:
        try:
            dumps = with_pins(dumps, Path(options.pins), datetime.now(UTC).date())
        except PinsRefused as refused:
            log.error("--pins: %s", refused)
            return 2
    folder = Path(args[0])
    wanted = [source for source in SOURCES if source in (args[1:] or unasked(dumps))]
    if not wanted:
        log.error("no dump is pinned in this version")
        return 1
    done = [_complete(source, folder, dumps.get(source), transport) for source in wanted]
    return 0 if all(done) else 1


def _complete(
    source: Source, folder: Path, dump: Dump | None, transport: httpx2.AsyncBaseTransport | None
) -> bool:
    """Whether every file of ``dump`` is in ``folder`` as pinned, those that were not fetched where they
    have an address."""
    if dump is None:
        log.error("%s: no dump is pinned in this version", source)
        return False
    done = [_in_place(folder, file, transport) for file in dump.files]  # each tried, whatever one met
    if all(done):
        log.info("%s: %d files in %s, each as pinned", source, len(dump.files), folder)
    return all(done)


def _in_place(folder: Path, file: DumpFile, transport: httpx2.AsyncBaseTransport | None) -> bool:
    try:
        as_pinned = _as_pinned(folder, file.path, file)
    except OSError as error:  # there, but another account's or held: the operator's to mend, not to replace
        log.error("%s cannot be read: %s", folder / file.path, type(error).__name__)
        return False
    if not as_pinned:
        return _fetched(folder, file, transport)
    with contextlib.suppress(OSError):  # a killed run's: no fetch would write over it any more
        (folder / f"{file.path}.part").unlink(missing_ok=True)
    return True


def _fetched(folder: Path, file: DumpFile, transport: httpx2.AsyncBaseTransport | None) -> bool:
    if file.url is None:
        log.error("%s is absent or not as pinned, and has no address: copy it there", folder / file.path)
        return False
    try:
        asyncio.run(_fetch(folder, file, file.url, transport))
    except Refused as refused:
        log.error("%s was not fetched: %s", file.path, refused)
    except Exception as error:  # the net down, the disk full: the next file is tried too
        log.error("%s was not fetched: %s", file.path, cause_of(error))
    else:
        return True
    return False


async def _fetch(folder: Path, file: DumpFile, url: str, transport: httpx2.AsyncBaseTransport | None) -> None:
    part = f"{file.path}.part"
    (folder / part).parent.mkdir(parents=True, exist_ok=True)
    try:
        async with (
            asyncio.timeout(TOTAL_TIMEOUT_S),
            client_of(transport) as client,
        ):
            await _download(client, url, folder / part, file.size)
        if not _as_pinned(folder, part, file):  # read back: what counts is what the disk holds
            raise Refused(f"its size or SHA-256 is not the one pinned{_OTHER}")
        await renamed(folder / part, folder / file.path)
    finally:
        (folder / part).unlink(missing_ok=True)


def cause_of(error: Exception) -> str:
    """The error's class, and the system's words where it has some ("No space left on device"): never the
    whole of it, which names a path or an address."""
    words = error.strerror if isinstance(error, OSError) else None
    return f"{type(error).__name__} ({words})" if words else type(error).__name__


async def renamed(part: Path, target: Path) -> None:
    """``part`` in the place of ``target``, tried again for some seconds where another program holds it."""
    for left in reversed(range(REPLACE_TRIES)):
        try:
            part.replace(target)
            return
        except PermissionError:
            if not left:
                raise
        await asyncio.sleep(REPLACE_PAUSE_S)


async def _download(client: httpx2.AsyncClient, url: str, part: Path, size: int) -> None:
    """The answer of ``url`` written to ``part``, ``size`` bytes at most."""
    try:
        async with answer_of(client, url, elsewhere=True) as response:
            written = 0
            with part.open("wb") as opened:
                async for chunk in response.aiter_raw():
                    written += len(chunk)
                    if written > size:
                        raise Refused(f"the answer is longer than the file pinned{_OTHER}")
                    opened.write(chunk)
    except NotGiven as refused:
        raise Refused(f"{refused}{_GONE if refused.status in (404, 410) else ''}") from refused


def client_of(transport: httpx2.AsyncBaseTransport | None) -> httpx2.AsyncClient:
    # trust_env: no proxy, and no password from a .netrc
    return httpx2.AsyncClient(transport=transport, headers=HEADERS, timeout=READ_TIMEOUT_S, trust_env=False)


@contextlib.asynccontextmanager
async def answer_of(
    client: httpx2.AsyncClient, url: str, *, elsewhere: bool = False
) -> AsyncIterator[httpx2.Response]:
    """The answer of ``url`` that gives the file, its bytes not read yet; its redirects followed by hand, by
    https alone, and to another host only with ``elsewhere``: for a caller that knows the file's SHA-256. One
    that does not trusts the host. The caller reads ``aiter_raw``: some servers tell a file's own packing as
    the answer's, and it would be unpacked."""
    address = httpx2.URL(url)
    host = address.host
    for _ in range(MAX_REDIRECTS + 1):
        if address.scheme != "https":
            raise Refused("its address leads away from https")
        if address.host != host and not elsewhere:
            raise Refused("its address leads to another host")
        async with client.stream("GET", address) as response:
            if response.has_redirect_location:
                address = address.join(response.headers["location"])
                continue
            if response.status_code != 200:
                raise NotGiven(response.status_code)
            yield response
            return
    raise Refused("too many redirects")


def _as_pinned(folder: Path, path: str, file: DumpFile) -> bool:
    """Whether what lies at ``path`` has the size and the bytes of ``file``."""
    return not differing(folder, [ModelFile(path, file.size, file.sha256)])


if __name__ == "__main__":
    # the HTTP client quiet: the addresses it is sent on to may be signed
    configure_logging("INFO", "text", stream=sys.stderr)
    sys.exit(main())
