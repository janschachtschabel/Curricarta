"""``python -m app.authority.intros <folder> <YYYYMMDD>``: the introductions of the German Wikipedia's
articles, taken out of the search dump of that day into ``<folder>/wikipedia/<YYYYMMDD>/``. Run by the
operator, with the net and without the database or any setting, for a newer day than the one pinned in
app/authority/files.py, whose extract app.authority.fetch has ready made.

The dump has some 20 parts of 600 MB, asked for one after the other. Each is unpacked as it comes and never
lies on the disk; what stays of it is a packed file of the lines app/authority/wikipedia.py reads. It is
written to ``<name>.part`` and takes its name once the part has come whole and is of the shape known. So a
break in the net costs the part under way: the command ends there, and run again it goes on behind the parts
that are finished. Beside each extract lies what was found in its part (``part-NNNNN.json``), which that call
reads; without it the part is taken again. The dump is there for some four weeks.

At the end stdout has the list for ``--pins`` (app/authority/pins.py) of all parts. Each part's end and what
was left out is told on stderr, by numbers alone. Exit codes, stdout being empty with all but the first:
0  every part is there
1  the net, the server or a part that came damaged: the same call again may help, after a pause
2  a call amiss
3  the same call again is of no use: the dump is unfinished or gone, has another shape or too many unreadable
   lines, or the disk is full or refuses the file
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
from app.authority.dump_stream import NotWhole, unpacked_lines
from app.authority.fetch import NotGiven, Refused, answer_of, cause_of, client_of, renamed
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
# A part is judged by itself from so many articles on: a small one may honestly have none
_JUDGED: Final = 1000


_AGAIN: Final = 1
_NO_USE: Final = 3


class _Ended(Exception):
    """The command ends without a list: why, and with which exit code."""

    def __init__(self, said: str, code: int) -> None:
        super().__init__(said)
        self.code = code


def main(argv: Sequence[str] | None = None, *, transport: httpx2.AsyncBaseTransport | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    day = _day(args[1]) if len(args) == 2 else None
    if day is None:
        log.error("usage: python -m app.authority.intros <folder> <YYYYMMDD>")
        return 2
    try:
        files = asyncio.run(_taken(Path(args[0]), day, transport))
    except _Ended as ended:
        log.error("%s", ended)
        return ended.code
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
    _Ended at the first that cannot be had, or where the parts together are of another shape."""
    run = _RUN.format(day=f"{day:%Y%m%d}")
    files: list[dict[str, str | int]] = []
    received = 0
    found: Counter[str] = Counter()
    async with client_of(transport) as client:
        await _refuse_unfinished(client, run)
        for number in itertools.count():
            name = f"wikipedia/{day:%Y%m%d}/part-{number:05}{ENDING}"
            try:
                held = _held(folder / name)
                if held is None:
                    address = f"{run}/dewiki_content-{day:%Y%m%d}-{number:05}.json.bz2"
                    size = await _take(client, address, folder / name)
                    received += size
                    held = _held(folder / name)
                    if held is None:
                        raise Refused("its extract does not read back from the disk")
                    log.info(
                        "part %05d: %s bytes read, %s in this call; %s", number, f"{size:,}",
                        f"{received:,}", _told(held),
                    )  # fmt: skip
                found += held
                files.append({"path": name, **_measured(folder / name)})
            except Exception as error:  # also the net down, the time over, the disk full
                if isinstance(error, NotGiven) and error.status == 404 and number:  # the one behind the last
                    break
                raise _ended(f"part {number:05} was not taken", error) from error
        # a dump taken away meanwhile has no next part either
        await _refuse_unfinished(client, run)
    if _of_another_shape(found):  # small parts are not judged one by one
        raise _Ended(f"the dump has another shape than the one known: {_told(found)}", _NO_USE)
    log.info("the extract has %d parts, %d articles", len(files), found["taken"])
    log.info("the whole dump: %s", _told(found))
    return files


async def _refuse_unfinished(client: httpx2.AsyncClient, run: str) -> None:
    """_Ended where the dump has no sign of being whole, the last file written of it."""
    try:
        async with asyncio.timeout(fetch.READ_TIMEOUT_S), answer_of(client, f"{run}/_SUCCESS"):
            pass
    except Exception as error:
        gone = isinstance(error, NotGiven) and error.status in (404, 410)
        said = (
            "the dump of this day is unfinished or gone" if gone else "whether the dump is whole is not known"
        )
        raise _ended(said, error) from error


def _ended(said: str, error: Exception) -> _Ended:
    """The end of the command for ``error``, with the exit code that says whether another call may help."""
    if isinstance(error, NotGiven):
        again = error.status in (408, 425, 429) or error.status >= 500
    else:
        again = isinstance(error, NotWhole | httpx2.HTTPError | TimeoutError | ConnectionError)
    why = str(error) if isinstance(error, Refused | DumpUnreadable) else cause_of(error)
    return _Ended(f"{said}: {why}", _AGAIN if again else _NO_USE)


async def _take(client: httpx2.AsyncClient, address: str, target: Path) -> int:
    """The extract of the part at ``address`` written to ``target``, what was found in it beside that, and
    nothing where the part is not whole or not of the shape known. The part's size in bytes."""
    part = target.with_name(f"{target.name}.part")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        async with asyncio.timeout(fetch.TOTAL_TIMEOUT_S), answer_of(client, address) as response:
            size = _length(response)
            # no name, no time: the same dump makes the same bytes
            with part.open("wb") as opened, gzip.GzipFile("", "wb", 6, opened, mtime=0) as packed:
                counts = await _extract(address, _counted(response, size), packed)
        _beside(target).write_text(json.dumps(counts), encoding="utf-8")  # first: the extract is the sign
        await renamed(part, target)
    finally:
        with contextlib.suppress(OSError):  # held by another program: the next call writes over it
            part.unlink(missing_ok=True)
    return size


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
        raise NotWhole(f"{received} of {size} bytes came")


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
    if found["article"] >= _JUDGED and _of_another_shape(found):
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


def _of_another_shape(found: Counter[str]) -> bool:
    return found["taken"] * _FEWEST <= found["article"]


def _told(found: Counter[str]) -> str:
    return (
        f"of {found['article']} articles {found['taken']} taken; {found['no item']} without an item, "
        f"{found['no text']} without an introduction; besides {found['redirect']} redirects, "
        f"{found['elsewhere']} of another namespace, {found['unreadable']} unreadable"
    )


def _beside(extract: Path) -> Path:
    """Where what was found in a part is kept, for the calls after the one that took it."""
    return extract.with_name(extract.name.removesuffix(ENDING) + ".json")


def _held(path: Path) -> Counter[str] | None:
    """What was found in the part whose finished extract is at ``path``; None where there is none, or where a
    crash left one that does not read back or does not fit to that. One without articles has its packing's
    head and end: a file of no bytes is none."""
    if not path.exists() or not path.stat().st_size:
        return None
    try:
        found: Counter[str] = Counter(json.loads(_beside(path).read_text(encoding="utf-8")))
        return found if found["taken"] == sum(1 for _ in dump_lines.lines(path)) else None
    except (FileNotFoundError, ValueError, TypeError, DumpUnreadable):
        return None


def _measured(path: Path) -> dict[str, str | int]:
    with path.open("rb") as opened:
        return {"size": path.stat().st_size, "sha256": hashlib.file_digest(opened, "sha256").hexdigest()}


if __name__ == "__main__":
    configure_logging("INFO", "text", stream=sys.stderr)
    sys.exit(main())
