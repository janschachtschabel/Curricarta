"""The introductions taken out of Wikipedia's search dump (plan M3d B2): python -m app.authority.intros. A
transport stands in for the net, and every record is invented."""

import asyncio
import bz2
import gzip
import json
import logging
import subprocess
import sys
import tracemalloc
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from app.authority import dump_lines, fetch, intros, load
from app.authority.pins import with_pins
from tests.support import environment_without_settings, kept_logging, without_settings_variables

DAY = "20261220"
HOST = "https://dumps.wikimedia.org"
FOLDER = f"/other/cirrus_search_index/{DAY}/index_name=dewiki_content"
DONE = f"{FOLDER}/_SUCCESS"


def address(number: int) -> str:
    return f"{FOLDER}/dewiki_content-{DAY}-{number:05}.json.bz2"


def header() -> bytes:
    return b'{"index": {"_type": "_doc", "_id": "1"}}\n'


def record(number: int, **changed: Any) -> bytes:
    """An article as it stands in the dump, behind its header line; a field that is None is absent."""
    fields = {
        "page_id": number, "title": f"Glimmerart {number}", "namespace": 0, "wiki": "dewiki",
        "opening_text": f"Glimmerart {number} ist eine erfundene Größe.", "redirect": [],
        "wikibase_item": f"Q{900000000 + number}", "text": "Der ganze Artikel.",
    } | changed  # fmt: skip
    held = {name: value for name, value in fields.items() if value is not None}
    return header() + json.dumps(held, ensure_ascii=False).encode() + b"\n"


def redirect(number: int) -> bytes:
    target = {"namespace": 0, "title": "Glimmerart 1"}
    return record(number, opening_text=None, wikibase_item=None, redirect_target=target)


def part(*records: bytes) -> bytes:
    return bz2.compress(b"".join(records))


async def pieces(content: bytes) -> AsyncIterator[bytes]:
    for at in range(0, len(content), 1000):
        yield content[at : at + 1000]


def sending(content: bytes, length: int | None = None) -> httpx2.Response:
    told = len(content) if length is None else length
    return httpx2.Response(200, headers={"content-length": str(told)}, content=pieces(content))


@dataclass
class Server:
    """What stands in for Wikimedia: a run's files by their address, and what it was asked for."""

    files: dict[str, bytes | Callable[[], httpx2.Response]]
    asked: list[httpx2.Request] = field(default_factory=list)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        assert request.url.host == "dumps.wikimedia.org" and request.url.scheme == "https"
        held = self.files.get(request.url.path)
        if held is None:
            return httpx2.Response(404)
        return held() if callable(held) else sending(held)

    @property
    def paths(self) -> list[str]:
        return [request.url.path for request in self.asked]


def a_run(*parts: bytes) -> Server:
    return Server({DONE: b"", **{address(number): content for number, content in enumerate(parts)}})


def take(folder: Path, server: Server, *arguments: str) -> int:
    return intros.main([str(folder), *(arguments or (DAY,))], transport=httpx2.MockTransport(server))


def left_in(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


def name(number: int) -> str:
    return f"wikipedia/{DAY}/part-{number:05}.jsonl.gz"


def taken(*numbers: int) -> list[str]:
    """The files of these parts: each has what was found in it beside its extract."""
    return sorted(
        f"wikipedia/{DAY}/part-{each:05}{end}" for each in numbers for end in (".json", ".jsonl.gz")
    )


def extracted(folder: Path, number: int = 0) -> list[Any]:
    return [json.loads(line) for line in gzip.decompress((folder / name(number)).read_bytes()).splitlines()]


@pytest.fixture(autouse=True)
def told(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    with caplog.at_level(logging.INFO, "app.authority.intros"):
        yield


def test_the_extract_holds_the_item_the_title_and_the_introduction_alone(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = a_run(
        part(
            record(1),
            redirect(2),
            record(3, namespace=4),
            record(4, wikibase_item=None),
            record(5, opening_text=None),
            record(6, opening_text=" \n\u200e "),
            record(7, wikibase_item=None, opening_text=None),
            record(8, opening_text="Zwei\n\nZeilen\u200e,  eine\tGröße."),
        )
    )

    assert take(tmp_path, server) == 0

    assert extracted(tmp_path) == [
        {"id": "Q900000001", "title": "Glimmerart 1", "text": "Glimmerart 1 ist eine erfundene Größe."},
        {"id": "Q900000008", "title": "Glimmerart 8", "text": "Zwei Zeilen, eine Größe."},
    ]
    told = caplog.messages[-1]
    # a redirect is no article that lacks an introduction
    assert "of 6 articles 2 taken; 2 without an item, 3 without an introduction" in told
    assert "1 redirects, 1 of another namespace, 0 unreadable" in told
    assert "Glimmerart" not in caplog.text


def test_an_introduction_is_not_shortened_to_an_excerpt_but_has_an_end(tmp_path: Path) -> None:
    long = "Es glimmt sehr. " * 200
    server = a_run(part(record(1, opening_text=long), record(2, opening_text="a" * 4999 + " " + "b" * 90)))

    assert take(tmp_path, server) == 0

    # a better rule for the excerpt needs a new load, and no 12 GB again
    assert [each["text"] for each in extracted(tmp_path)] == [long.strip(), "a" * 4999]


@pytest.mark.parametrize(
    "changed",
    [
        {"namespace": None}, {"namespace": "0"}, {"title": None}, {"title": 7}, {"title": "Glimmer\u200eart"},
        {"title": "x" * 501}, {"title": " "}, {"title": "LONE"}, {"wikibase_item": "900000001"},
        {"wikibase_item": 9}, {"opening_text": ["Glimmer"]},
    ],
)  # fmt: skip
def test_a_record_the_load_would_not_take_is_counted_as_unreadable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, changed: dict[str, Any]
) -> None:
    lines = record(1) + record(2, **changed).replace(b"LONE", rb"\ud800")  # as JSON may write it
    none = [b"[" * 100_000, b"\xff", b"[]", b'{"index": 1}', b'{"index": {}, "create": {}}']
    server = a_run(part(lines, *(line + b"\n" for line in none)))

    assert take(tmp_path, server) == 0

    assert [each["id"] for each in extracted(tmp_path)] == ["Q900000001"]
    assert "6 unreadable" in caplog.messages[-1]


def test_a_part_with_too_many_unreadable_lines_is_not_kept(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # eleven bad ones are more than one in a thousand of the records; their headers are no records
    server = a_run(part(*(record(number) for number in range(1, 9000)), b"{\n" * 11))

    assert take(tmp_path, server) == 3

    assert left_in(tmp_path) == []
    assert "11 of 9010 records are unreadable" in caplog.text


def lacking(count: int) -> bytes:
    """A part of ``count`` articles, one in ten of them with an introduction: too few."""
    return part(*(record(n, opening_text="Es glimmt." if n % 10 == 0 else None) for n in range(1, count + 1)))


SMALL = {
    "empty": part(), "headers": part(*[header()] * 20), "redirects": part(*map(redirect, range(1, 6))),
    "without-an-opening": part(*(record(number, opening_text=None) for number in range(1, 4))),
    "below-the-bound": lacking(999),
}  # fmt: skip


@pytest.mark.parametrize("small", SMALL.values(), ids=SMALL)
def test_a_small_part_without_articles_is_finished_as_any_other(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], small: bytes
) -> None:
    whole = part(*(record(number) for number in range(1, 500)))
    server = a_run(whole, small, whole)

    assert take(tmp_path, server) == 0
    first = capsys.readouterr().out
    assert len(json.loads(first)["wikipedia"]["files"]) == 3

    server.asked.clear()
    assert take(tmp_path, server) == 0
    assert server.paths == [DONE, address(3), DONE]
    assert capsys.readouterr().out == first


@pytest.mark.parametrize("gone", ["opening_text", "wikibase_item"])
def test_a_part_of_another_shape_ends_the_run_at_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str], gone: str
) -> None:
    changed = part(*(record(number, **{gone: None}) for number in range(1, 1001)))
    server = a_run(part(record(1)), changed, part(record(2)))

    assert take(tmp_path, server) == 3

    assert server.paths[-1] == address(1)
    assert left_in(tmp_path) == taken(0)
    assert "part 00001" in caplog.messages[-1] and "shape" in caplog.messages[-1]
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "parts",
    [[part()], [part(redirect(1))], [lacking(500)] * 3, [part(record(1, namespace=1))] * 2],
    ids=["empty", "redirects", "hardly-an-opening", "another-namespace"],
)
def test_small_parts_of_another_shape_are_refused_together(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str], parts: list[bytes]
) -> None:
    server = a_run(*parts)

    # the second call finds the parts finished, and what was left out of them told beside them
    assert [take(tmp_path, server), take(tmp_path, server)] == [3, 3]

    assert "shape" in caplog.messages[-1]
    assert capsys.readouterr().out == ""


def breaking() -> httpx2.Response:
    content = part(record(1))

    async def broken() -> AsyncIterator[bytes]:
        yield content[:50]
        raise httpx2.ReadError("the net is down")

    return httpx2.Response(200, headers={"content-length": str(len(content))}, content=broken())


WHOLE = part(record(1)) + part(record(2))


@pytest.mark.parametrize(
    ("answer", "why", "code"),
    [
        # cut between two streams, which are whole each: the length alone tells it
        (lambda: sending(part(record(1)), len(WHOLE)), "bytes", 1),
        (lambda: sending(WHOLE[:-5]), "cut short", 1),
        (lambda: sending(WHOLE[: len(part(record(1))) + 2]), "cut short", 1),
        (lambda: sending(b""), "cut short", 1),
        (lambda: sending(part(record(1)) + b"no stream"), "bz2", 1),
        (lambda: sending(b"<html>busy</html>"), "bz2", 1),
        (lambda: httpx2.Response(200, content=pieces(WHOLE)), "length", 3),
        (breaking, "ReadError", 1),
        (lambda: httpx2.Response(503), "503", 1),
        (lambda: httpx2.Response(302, headers={"location": "https://e.example.org/"}), "another host", 3),
        (lambda: httpx2.Response(429), "429", 1),
        (lambda: httpx2.Response(403), "403", 3),
        (lambda: httpx2.Response(410), "410", 3),
    ],
    ids=["short", "within-a-stream", "within-the-next", "nothing", "rest", "page", "no-length", "net", "503",
         "elsewhere", "429", "403", "410"],
)  # fmt: skip
def test_a_part_cut_short_is_not_kept(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    answer: Callable[[], httpx2.Response],
    why: str,
    code: int,
) -> None:
    server = a_run(part(record(3)), b"", part(record(4)))
    server.files[address(1)] = answer

    assert take(tmp_path, server) == code  # 1 where calling again may help, for a loop to go by

    assert left_in(tmp_path) == taken(0)  # those before stay; the net is not asked on
    assert server.paths == [DONE, address(0), address(1)]
    assert "part 00001" in caplog.messages[-1] and why in caplog.messages[-1]
    assert capsys.readouterr().out == ""


def test_a_second_call_asks_only_for_what_is_missing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    server = a_run(part(record(1)), b"", part(record(3)))
    server.files[address(1)] = breaking
    assert take(tmp_path, server) == 1
    first = (tmp_path / name(0)).stat().st_mtime_ns
    server.files[address(1)] = part(record(2))
    server.asked.clear()

    assert take(tmp_path, server) == 0

    assert server.paths == [DONE, address(1), address(2), address(3), DONE]
    assert (tmp_path / name(0)).stat().st_mtime_ns == first
    assert [file["path"] for file in json.loads(capsys.readouterr().out)["wikipedia"]["files"]] == [
        name(0), name(1), name(2),
    ]  # fmt: skip
    assert "3 parts, 3 articles" in caplog.text


@pytest.mark.parametrize("held", [b"", gzip.compress(b"{}\n" * 99)[:-9], b"no gzip"])
def test_a_part_that_does_not_read_back_is_taken_again(tmp_path: Path, held: bytes) -> None:
    server = a_run(part(record(1)))
    assert take(tmp_path, server) == 0
    (tmp_path / name(0)).write_bytes(held)

    assert take(tmp_path, server) == 0

    assert [each["id"] for each in extracted(tmp_path)] == ["Q900000001"]


def test_an_empty_part_a_crash_left_without_bytes_is_taken_again(tmp_path: Path) -> None:
    server = a_run(part(record(1)), part())
    assert take(tmp_path, server) == 0
    whole = (tmp_path / name(1)).read_bytes()
    (tmp_path / name(1)).write_bytes(b"")

    assert take(tmp_path, server) == 0
    assert (tmp_path / name(1)).read_bytes() == whole != b""


@pytest.mark.parametrize("counts", [None, b"", b"\x00" * 9, b"7", b'{"article": 2, "taken": 2}'])
def test_a_part_whose_counts_are_lost_is_taken_again(tmp_path: Path, counts: bytes | None) -> None:
    server = a_run(part(record(1)))
    assert take(tmp_path, server) == 0
    beside = tmp_path / taken(0)[0]
    was = beside.read_bytes()
    beside.unlink() if counts is None else beside.write_bytes(counts)
    server.asked.clear()

    assert take(tmp_path, server) == 0
    assert address(0) in server.paths and beside.read_bytes() == was


def test_what_was_left_out_is_told_for_the_whole_dump(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = a_run(part(record(1), redirect(2), record(3, opening_text=None)), b"")
    server.files[address(1)] = breaking
    assert take(tmp_path, server) == 1
    server.files[address(1)] = part(record(4), redirect(5))

    assert take(tmp_path, server) == 0
    assert (
        "of 3 articles 2 taken; 0 without an item, 1 without an introduction; besides 2 redirects"
        in (caplog.messages[-1])
    )


@pytest.mark.parametrize(("failures", "code"), [(2, 0), (99, 3)])
def test_a_file_another_program_holds_is_named_a_moment_later(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failures: int,
    code: int,
) -> None:
    replace, tried = Path.replace, []

    def held(path: Path, target: Path) -> Path:  # as a virus scanner does on Windows
        tried.append(path)
        if len(tried) <= failures:
            raise PermissionError(13, "Permission denied", str(path))
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", held)
    monkeypatch.setattr(fetch, "REPLACE_PAUSE_S", 0.001)
    server = a_run(part(record(1)))

    assert take(tmp_path, server) == code
    assert server.paths.count(address(0)) == 1
    assert len(tried) == min(failures + 1, fetch.REPLACE_TRIES)
    assert ("PermissionError (Permission denied)" in caplog.text) == (code == 3)
    assert str(tmp_path) not in caplog.text and "part-" not in caplog.text


def test_a_full_disk_is_told_as_one_and_no_loop_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def full(*_: object) -> int:
        raise OSError(28, "No space left on device", str(tmp_path))

    monkeypatch.setattr(gzip.GzipFile, "write", full)

    assert take(tmp_path, a_run(part(record(1)))) == 3
    assert "OSError (No space left on device)" in caplog.messages[-1]
    assert str(tmp_path) not in caplog.text


@pytest.mark.parametrize(("status", "code"), [(503, 1), (404, 3)])
def test_the_sign_of_a_whole_dump_may_be_asked_for_again(tmp_path: Path, status: int, code: int) -> None:
    server = a_run(part(record(1)))
    server.files[DONE] = lambda: httpx2.Response(status)

    assert take(tmp_path, server) == code


def test_an_unfinished_dump_is_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    server = a_run(part(record(1)))
    del server.files[DONE]

    assert take(tmp_path, server) == 3

    assert server.paths == [DONE]
    assert left_in(tmp_path) == []
    assert "unfinished" in caplog.text
    assert capsys.readouterr().out == ""


def test_a_run_taken_away_meanwhile_does_not_look_finished(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    server = a_run(part(record(1)), part(record(2)))

    def last() -> httpx2.Response:
        server.files.clear()
        return sending(part(record(1)))

    server.files[address(0)] = last  # behind it 404 for the next part, as at the run's end

    assert take(tmp_path, server) == 3
    assert "unfinished" in caplog.messages[-1]
    assert capsys.readouterr().out == ""


def test_a_run_without_its_first_part_is_refused(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert take(tmp_path, a_run()) == 3
    assert "part 00000" in caplog.text


def test_a_file_of_several_streams_is_read_whole(tmp_path: Path) -> None:
    whole = b"".join(record(number) for number in range(1, 40))
    # cut anywhere, within a line too, as a packer of several threads does; the last line has no end
    streams = [whole[at : at + 777] for at in range(0, len(whole), 777)]
    streams[-1] = streams[-1].rstrip(b"\n")

    assert take(tmp_path, a_run(b"".join(bz2.compress(each) for each in streams))) == 0

    assert [each["id"] for each in extracted(tmp_path)] == [f"Q{900000000 + each}" for each in range(1, 40)]


def test_a_stream_may_end_with_a_piece_of_the_answer(tmp_path: Path) -> None:
    streams = part(record(1)), part(record(2))

    async def content() -> AsyncIterator[bytes]:
        for stream in streams:
            yield stream
            yield b""

    server = a_run(b"")
    length = {"content-length": str(sum(map(len, streams)))}
    server.files[address(0)] = lambda: httpx2.Response(200, headers=length, content=content())

    assert take(tmp_path, server) == 0
    assert len(extracted(tmp_path)) == 2


def test_a_line_past_the_limit_is_counted_and_the_memory_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(dump_lines, "LINE_LIMIT", 1 << 20)
    long = b" " * (128 << 20) + b"\n"
    server = a_run(part(record(1), long, record(2)))  # some 100 bytes packed
    del long

    tracemalloc.start()
    try:
        assert take(tmp_path, server) == 0
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert most < 24 << 20
    assert [each["id"] for each in extracted(tmp_path)] == ["Q900000001", "Q900000002"]
    assert "1 unreadable" in caplog.messages[-1]


def test_a_line_within_the_limit_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    line = record(1).removeprefix(header())
    monkeypatch.setattr(dump_lines, "LINE_LIMIT", len(line))
    assert take(tmp_path, a_run(part(record(2), line))) == 0
    assert len(extracted(tmp_path)) == 2

    monkeypatch.setattr(dump_lines, "LINE_LIMIT", len(line) - 1)
    assert take(tmp_path / "again", a_run(part(line, record(2, title="G")))) == 0
    assert [each["title"] for each in extracted(tmp_path / "again")] == ["G"]


def test_the_list_printed_is_one_the_load_takes(
    tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert take(tmp_path, a_run(part(record(1), record(2)), part(record(3)))) == 0
    printed = capsys.readouterr().out
    assert "url" not in printed
    pins = tmp_path / "list.json"
    pins.write_text(printed, encoding="utf-8")

    dump = with_pins({}, pins, datetime.now(UTC).date())["wikipedia"]
    assert (dump.version, dump.released_on) == (f"dewiki_content-{DAY}", date(2026, 12, 20))
    assert [file.path for file in dump.files] == [name(0), name(1)]

    with without_settings_variables(), kept_logging():
        monkeypatch.setenv("DATABASE_URL", database_url)
        assert load.main([str(tmp_path), "wikipedia", "--pins", str(pins)], dumps={}) == 0
    (line,) = capsys.readouterr().out.splitlines()
    assert json.loads(line)["wikipedia"]["entries"] == 3


def test_two_runs_write_the_same_bytes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    server = a_run(part(record(1), record(2)))

    assert [take(tmp_path / "one", server), take(tmp_path / "two", server)] == [0, 0]

    one, two = ((tmp_path / each / name(0)).read_bytes() for each in ("one", "two"))
    assert one == two
    assert one[3:8] == bytes(5)  # neither a name nor a time in its head
    half = len(printed := capsys.readouterr().out) // 2
    assert printed[:half] == printed[half:]


def test_each_part_s_end_is_told(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    contents = [part(record(1)), part(record(2))]

    assert take(tmp_path, a_run(*contents)) == 0

    ends = [message for message in caplog.messages if message.startswith("part ")]
    assert [message[:10] for message in ends] == ["part 00000", "part 00001"]
    assert f"{len(contents[1]):,} bytes" in ends[1]


def test_the_server_is_told_nothing_but_the_product_s_name_and_asked_one_by_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[dict[str, Any]] = []

    class Watched(httpx2.AsyncClient):
        def __init__(self, **options: Any) -> None:
            super().__init__(**options)
            made.append(options)

    monkeypatch.setattr(httpx2, "AsyncClient", Watched)
    server = a_run(part(record(1)), part(record(2)))
    under_way: list[str] = []

    def answering(path: str) -> Callable[[], httpx2.Response]:
        async def content() -> AsyncIterator[bytes]:
            assert under_way == []
            under_way.append(path)
            async for piece in pieces(held):
                yield piece
            under_way.remove(path)

        held = part(record(1))
        return lambda: httpx2.Response(200, headers={"content-length": str(len(held))}, content=content())

    server.files |= {address(number): answering(address(number)) for number in range(2)}

    assert take(tmp_path, server) == 0

    assert {request.headers["user-agent"] for request in server.asked} == {"Curricarta"}
    assert {request.headers["accept-encoding"] for request in server.asked} == {"identity"}
    assert {(each["trust_env"], each["timeout"]) for each in made} == {(False, fetch.READ_TIMEOUT_S)}


def test_a_part_past_its_time_is_broken_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(fetch, "TOTAL_TIMEOUT_S", 0.2)
    held = part(record(1))

    async def dripping() -> AsyncIterator[bytes]:
        for sign in held:
            yield bytes([sign])
            await asyncio.sleep(0.05)

    server = a_run(b"")
    server.files[address(0)] = lambda: httpx2.Response(
        200, headers={"content-length": str(len(held))}, content=dripping()
    )

    assert take(tmp_path, server) == 1
    assert "TimeoutError" in caplog.text
    assert left_in(tmp_path) == []


@pytest.mark.parametrize(
    "arguments",
    [[], ["x"], [DAY], [DAY, "x"], ["x", "2026-12-20"], ["x", "20261332"], ["x", DAY.replace("2", "\u0662")],
     ["x", DAY, "y"], ["x", DAY, "--pins"]],
)  # fmt: skip
def test_a_call_amiss_asks_nothing_and_says_how(
    arguments: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.chdir(tmp_path)
    server = a_run(part(record(1)))

    assert intros.main(arguments, transport=httpx2.MockTransport(server)) == 2

    assert server.asked == [] and left_in(tmp_path) == []
    assert "usage: python -m app.authority.intros <folder> <YYYYMMDD>" in caplog.text


def test_the_command_needs_no_setting(tmp_path: Path) -> None:
    ended = subprocess.run(  # noqa: S603 - this interpreter, a module of ours; a call amiss: no net
        [sys.executable, "-m", "app.authority.intros", str(tmp_path)],
        cwd=Path(__file__).parents[2],
        env=environment_without_settings(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert (ended.returncode, ended.stdout) == (2, "")
    assert "usage: python -m app.authority.intros" in ended.stderr
