"""``python -m app.authority.intros <folder> <YYYYMMDD>``: the introductions of the German Wikipedia's
articles, taken out of the search dump of that day into ``<folder>/wikipedia/<YYYYMMDD>/``. Run by the
operator, with the net and without the database or any setting.

The dump has some 20 parts of 600 MB, asked for one after the other. Each is unpacked as it comes and never
lies on the disk; what stays of it is a packed file of the lines app/authority/wikipedia.py reads. It is
written to ``<name>.part`` and takes its name once the part has come whole and is of the shape known. So a
break in the net costs the part under way: the command ends there, and run again it goes on behind the parts
that are finished. The dump is there for some four weeks.

At the end stdout has the list for ``--pins`` (app/authority/pins.py) of all parts. Each part's end and what
was left out is told on stderr, by numbers alone. Exit code 0 when every part is there, 1 when one is not or
the dump is unfinished or gone (stdout is empty then), 2 for a call amiss.
"""

import asyncio
import contextlib
import gzip
import hashlib
import itertools
import json
import logging
import re
import sys
from collections import Counter
from collections.abc import AsyncIterable, AsyncIterator, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, Final

import httpx2

from app.authority import dump_lines, fetch
from app.authority.dump_lines import Count, entry_label
from app.authority.dump_stream import unpacked_lines
from app.authority.fetch import NotGiven, Refused, answer_of, client_of
from app.authority.files import DumpUnreadable
from app.authority.wikipedia import ENDING, QID
from app.core.logging import configure_logging
from app.domain.introductions import cleaned

log = logging.getLogger("app.authority.intros")  # also when run as __main__

TEXT_SIGNS: Final = 5000  # of an opening at most; the longest seen had 3653
_RUN: Final = "https://dumps.wikimedia.org/other/cirrus_search_index/{day}/index_name=dewiki_content"
_DAY = re.compile(r"[0-9]{8}")
# Of a part's articles about two in three have an item and an introduction. Where fewer than one in this many
# has, a field has another name or meaning by now
_FEWEST: Final = 10


def main(argv: Sequence[str] | None = None, *, transport: httpx2.AsyncBaseTransport | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    day = _day(args[1]) if len(args) == 2 else None
    if day is None:
        log.error("usage: python -m app.authority.intros <folder> <YYYYMMDD>")
        return 2
    try:
        files = asyncio.run(_taken(Path(args[0]), day, transport))
    except (Refused, DumpUnreadable) as refused:
        log.error("%s", refused)
        return 1
    version = f"dewiki_content-{day:%Y%m%d}"
    listed = {"wikipedia": {"version": version, "released_on": day.isoformat(), "files": files}}
    sys.stdout.write(json.dumps(listed, indent=2) + "\n")
    return 0


def _day(text: str) -> date | None:
    with contextlib.suppress(ValueError):
        if _DAY.fullmatch(text):
            return datetime.strptime(text, "%Y%m%d").date()
    return None


async def _taken(
    folder: Path, day: date, transport: httpx2.AsyncBaseTransport | None
) -> list[dict[str, str | int]]:
    """Every part of the dump of ``day`` as an extract in ``folder``, as the list for ``--pins`` has them.
    Refused, with the part, at the first that cannot be had."""
    run = _RUN.format(day=f"{day:%Y%m%d}")
    files: list[dict[str, str | int]] = []
    articles = received = 0
    found: Counter[str] = Counter()
    async with client_of(transport) as client:
        await _refuse_unfinished(client, run)
        for number in itertools.count():
            name = f"wikipedia/{day:%Y%m%d}/part-{number:05}{ENDING}"
            try:
                held = _held(folder / name)
                if held is None:
                    address = f"{run}/dewiki_content-{day:%Y%m%d}-{number:05}.json.bz2"
                    size, counts = await _take(client, address, folder / name)
                    received += size
                    found += counts
                    log.info(
                        "part %05d: %s bytes read, %s in this call; %s", number, f"{size:,}",
                        f"{received:,}", _told(counts),
                    )  # fmt: skip
                    held = _held(folder / name)
                    if held is None:
                        raise Refused("its extract does not read back from the disk")
                articles += held
                files.append({"path": name, **_measured(folder / name)})
            except NotGiven as refused:
                if refused.status == 404 and number:  # the one behind the last
                    break
                raise Refused(f"part {number:05} was not taken: {refused}") from refused
            except (Refused, DumpUnreadable) as refused:
                raise Refused(f"part {number:05} was not taken: {refused}") from refused
            except Exception as error:  # the net down, the time over, the disk full
                raise Refused(f"part {number:05} was not taken: {type(error).__name__}") from error
        # a dump taken away meanwhile has no next part either
        await _refuse_unfinished(client, run)
    log.info("the extract has %d parts, %d articles", len(files), articles)
    log.info("read in this call: %s", _told(found))
    return files


async def _refuse_unfinished(client: httpx2.AsyncClient, run: str) -> None:
    """Refused where the dump has no sign of being whole, the last file written of it."""
    try:
        async with asyncio.timeout(fetch.READ_TIMEOUT_S), answer_of(client, f"{run}/_SUCCESS"):
            pass
    except NotGiven as refused:
        raise Refused(f"the dump of this day is unfinished or gone: {refused}") from refused
    except Refused:
        raise
    except Exception as error:
        raise Refused(f"whether the dump is finished cannot be read: {type(error).__name__}") from error


async def _take(client: httpx2.AsyncClient, address: str, target: Path) -> tuple[int, Counter[str]]:
    """The extract of the part at ``address`` written to ``target``, and nothing where the part is not whole
    or not of the shape known: its size in bytes, and what was found in it."""
    part = target.with_name(f"{target.name}.part")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        async with asyncio.timeout(fetch.TOTAL_TIMEOUT_S), answer_of(client, address) as response:
            size = _length(response)
            # no name, no time: the same dump makes the same bytes
            with part.open("wb") as opened, gzip.GzipFile("", "wb", 6, opened, mtime=0) as packed:
                counts = await _extract(address, _counted(response, size), packed)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return size, counts


def _length(response: httpx2.Response) -> int:
    told = response.headers.get("content-length", "")
    if not (told.isascii() and told.isdigit()):
        raise Refused("the answer tells no length, and nobody could say whether it came whole")
    return int(told)


async def _counted(response: httpx2.Response, size: int) -> AsyncIterator[bytes]:
    received = 0
    async for chunk in response.aiter_raw():
        received += len(chunk)
        yield chunk
    if received != size:
        raise Refused(f"{received} of {size} bytes came")


async def _extract(address: str, chunks: AsyncIterable[bytes], packed: gzip.GzipFile) -> Counter[str]:
    """The articles of a part written to ``packed``; DumpUnreadable where it has too many unreadable lines or
    is of another shape."""
    count = Count(address.rpartition("/")[2], "records")
    found: Counter[str] = Counter()
    number = 0
    async for line in unpacked_lines(chunks):
        number += 1
        try:
            kind, article = _article(line)
        except (ValueError, RecursionError):  # also no JSON, another encoding, one nested too deep
            kind, article = ("unreadable",), None
            count.miss(number)
        count.read += "header" not in kind
        found.update(kind)
        if article is not None:
            packed.write(json.dumps(article, ensure_ascii=False).encode() + b"\n")
    count.check()
    if found["taken"] * _FEWEST <= found["article"]:
        raise DumpUnreadable(f"{count.file} has another shape than the one known: {_told(found)}")
    return found


def _article(line: bytes | None) -> tuple[tuple[str, ...], dict[str, str] | None]:
    """What a line of the dump is, and what the extract keeps of it; ValueError where it cannot be read, or
    the load would refuse what is kept. A key without a value is absent."""
    if line is None:
        raise ValueError("a line past the limit")
    held: Any = json.loads(line.decode("utf-8"))
    if not isinstance(held, dict):
        raise ValueError("no object")
    if held.keys() == {"index"} and isinstance(held["index"], dict):  # before each record: where it is kept
        return ("header",), None
    if type(held.get("namespace")) is not int:
        raise ValueError("no namespace")
    if held["namespace"] != 0:
        return ("elsewhere",), None
    if "redirect_target" in held:
        return ("redirect",), None
    title, item, opening = held.get("title"), held.get("wikibase_item"), held.get("opening_text")
    if not isinstance(title, str) or cleaned(title) != title:
        raise ValueError("no title, or one with signs nobody sees")
    entry_label(title)
    if not isinstance(item, str | None) or (item is not None and QID.fullmatch(item) is None):
        raise ValueError("an item that is none")
    if not isinstance(opening, str | None):
        raise ValueError("an opening that is no text")
    text = cleaned(cleaned(opening or "")[:TEXT_SIGNS])
    if item is None or not text:
        lacking = [kind for kind, lacks in (("no item", item is None), ("no text", not text)) if lacks]
        return ("article", *lacking), None
    return ("article", "taken"), {"id": item, "title": title, "text": text}


def _told(found: Counter[str]) -> str:
    return (
        f"of {found['article']} articles {found['taken']} taken; {found['no item']} without an item, "
        f"{found['no text']} without an introduction; besides {found['redirect']} redirects, "
        f"{found['elsewhere']} of another namespace, {found['unreadable']} unreadable"
    )


def _held(path: Path) -> int | None:
    """How many articles the finished extract at ``path`` has; None where there is none, or one a crash left
    that does not read back."""
    if not path.exists():
        return None
    try:
        return sum(1 for _ in dump_lines.lines(path)) or None
    except DumpUnreadable:
        return None


def _measured(path: Path) -> dict[str, str | int]:
    with path.open("rb") as opened:
        return {"size": path.stat().st_size, "sha256": hashlib.file_digest(opened, "sha256").hexdigest()}


if __name__ == "__main__":
    configure_logging("INFO", "text", stream=sys.stderr)
    sys.exit(main())
