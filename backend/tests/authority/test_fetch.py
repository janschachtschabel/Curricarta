"""The dumps of authority data (plan M3c B1): pinned by size and SHA-256, fetched or copied by the operator
into one folder (python -m app.authority.fetch). A transport stands in for the net here."""

import asyncio
import hashlib
import logging
import runpy
import subprocess
import sys
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest

from app.authority import fetch, files
from app.authority.files import Dump, DumpFile
from app.db.authority import Source
from tests.support import environment_without_settings, kept_logging

CONTENT = b"invented entries"
HOST = "https://dumps.example.org"
Answer = Callable[[httpx2.Request], httpx2.Response]


def dump(source: Source, *paths: str, url: str | None = HOST) -> Dump:
    sha256 = hashlib.sha256(CONTENT).hexdigest()
    listed = tuple(
        DumpFile(path, len(CONTENT), sha256, None if url is None else f"{url}/{path}") for path in paths
    )
    return Dump(source, "1", date(2026, 1, 2), listed)


PINNED: dict[Source, Dump] = {
    "wikidata": dump("wikidata", "wikidata/page.bin", "wikidata/props.bin"),
    "gnd": dump("gnd", "gnd/subjects.bin"),
    "esco": dump("esco", "esco/skills.csv", url=None),
}


async def pieces(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


def sending(*parts: bytes, status: int = 200, headers: dict[str, str] | None = None) -> Answer:
    """The parts as they come over the net, not as one body read already."""
    return lambda _: httpx2.Response(status, headers=headers, content=pieces(*parts))


class Net:
    """What stands in for the sources: it answers by ``answer``, and knows what it was asked."""

    def __init__(self, answer: Answer | None = None) -> None:
        self.answer = answer or sending(CONTENT[:5], CONTENT[5:])
        self.asked: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        return self.answer(request)

    @property
    def addresses(self) -> list[str]:
        return [str(request.url) for request in self.asked]


def run(folder: Path, *names: str, net: Net, dumps: dict[Source, Dump] = PINNED) -> int:
    return fetch.main([str(folder), *names], dumps=dumps, transport=httpx2.MockTransport(net))


def left_in(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


@pytest.mark.parametrize(
    "path", ["", ".", "..", "../gnd.ttl.gz", "gnd/../../x", "/etc/x", "C:/x", "C:x", "gnd\\..\\x"]
)
def test_a_path_that_leads_out_of_the_folder_is_no_dump_file(path: str) -> None:
    with pytest.raises(ValueError, match="inside the folder"):
        DumpFile(path, 1, "0" * 64, None)


def test_a_path_of_folders_is_kept_as_it_is_written() -> None:
    assert DumpFile("esco/de/skills.csv", 1, "0" * 64, None).path == "esco/de/skills.csv"


def test_what_is_as_pinned_is_not_fetched_again(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    net = Net()
    (tmp_path / "wikidata").mkdir()
    (tmp_path / "wikidata" / "page.bin").write_bytes(CONTENT)  # by hand

    with caplog.at_level(logging.INFO, logger="app.authority.fetch"):
        assert [run(tmp_path, "wikidata", net=net), run(tmp_path, "wikidata", net=net)] == [0, 0]

    assert net.addresses == [f"{HOST}/wikidata/props.bin"]
    assert left_in(tmp_path) == ["wikidata/page.bin", "wikidata/props.bin"]
    assert (tmp_path / "wikidata" / "props.bin").read_bytes() == CONTENT
    assert "wikidata: 2 files" in caplog.text


def test_a_source_is_told_nothing_but_the_product_s_name(tmp_path: Path) -> None:
    net = Net()

    assert run(tmp_path, "gnd", net=net) == 0

    (request,) = net.asked
    assert request.headers["user-agent"] == "Curricarta"
    # the bytes pinned are the file's: packed for the way, they would be others
    assert request.headers["accept-encoding"] == "identity"


def test_a_source_is_asked_past_the_environment_and_not_waited_for_without_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[httpx2.AsyncClient] = []

    class Watched(httpx2.AsyncClient):
        def __init__(self, **options: Any) -> None:
            super().__init__(**options)
            made.append(self)

    monkeypatch.setattr(httpx2, "AsyncClient", Watched)
    net = Net()

    assert run(tmp_path, "gnd", net=net) == 0

    assert [client.trust_env for client in made] == [False]  # no proxy, no password of a .netrc
    (request,) = net.asked
    waits = request.extensions["timeout"]
    assert set(waits) == {"connect", "read", "write", "pool"}
    assert set(waits.values()) == {fetch.READ_TIMEOUT_S}


def test_a_packed_file_is_kept_packed_whatever_the_server_calls_it(tmp_path: Path) -> None:
    # a server may tell a .gz file's own packing as that of the answer
    net = Net(sending(CONTENT, headers={"content-encoding": "gzip"}))

    assert run(tmp_path, "gnd", net=net) == 0
    assert (tmp_path / "gnd" / "subjects.bin").read_bytes() == CONTENT


def test_a_longer_answer_is_cut_off_and_leaves_no_file(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    sent: list[int] = []

    async def endless() -> AsyncIterator[bytes]:
        for number in range(1000):
            sent.append(number)
            yield CONTENT

    assert run(tmp_path, "gnd", net=Net(lambda _: httpx2.Response(200, content=endless()))) == 1

    assert len(sent) == 2  # the first is as long as the file
    assert left_in(tmp_path) == []
    assert "gnd/subjects.bin" in caplog.text and "longer" in caplog.text


@pytest.mark.parametrize("content", [b"1nvented entries", CONTENT[:-1]], ids=["other-bytes", "shorter"])
def test_a_file_of_another_hash_is_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, content: bytes
) -> None:
    assert run(tmp_path, "gnd", net=Net(sending(content))) == 1

    assert left_in(tmp_path) == []
    assert "gnd/subjects.bin" in caplog.text and "pinned" in caplog.text


def test_a_file_without_an_address_is_asked_for_by_name(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    net = Net()

    assert run(tmp_path, "esco", net=net) == 1
    assert str(tmp_path / "esco" / "skills.csv") in caplog.text and "copy it there" in caplog.text

    (tmp_path / "esco").mkdir()
    (tmp_path / "esco" / "skills.csv").write_bytes(CONTENT)
    assert run(tmp_path, "esco", net=net) == 0
    assert net.asked == []


def test_a_file_of_other_bytes_is_replaced_by_the_pinned_one_alone(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "gnd").mkdir()
    held = tmp_path / "gnd" / "subjects.bin"
    held.write_bytes(b"a version before")

    assert run(tmp_path, "gnd", net=Net(sending(b"", status=503))) == 1
    assert "the server answered 503" in caplog.text
    assert held.read_bytes() == b"a version before"  # not the command's to delete

    assert run(tmp_path, "gnd", net=Net()) == 0
    assert held.read_bytes() == CONTENT


ELSEWHERE = "https://cdn.example.net/x/1?Signature=abc"


def sent_on(content: bytes) -> Net:
    """A source that keeps its files on another host, at a signed address."""

    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "cdn.example.net":
            return sending(content)(request)
        return sending(status=302, headers={"location": ELSEWHERE})(request)

    return Net(answer)


def test_a_redirect_to_another_host_is_followed(tmp_path: Path) -> None:
    net = sent_on(CONTENT)

    assert run(tmp_path, "gnd", net=net) == 0

    assert net.addresses == [f"{HOST}/gnd/subjects.bin", ELSEWHERE]
    assert (tmp_path / "gnd" / "subjects.bin").read_bytes() == CONTENT
    assert not [request for request in net.asked if "authorization" in request.headers]


@pytest.mark.parametrize("content", [CONTENT[::-1], CONTENT[:-1], CONTENT + b"more"])
def test_what_another_host_gives_is_held_to_the_size_and_the_sum(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, content: bytes
) -> None:
    assert run(tmp_path, "gnd", net=sent_on(content)) == 1

    assert left_in(tmp_path) == []
    assert "pinned" in caplog.text
    assert "Signature" not in caplog.text and "cdn.example.net" not in caplog.text


@pytest.mark.parametrize("host", ["dumps.example.org", "cdn.example.net"])
def test_a_redirect_away_from_https_is_refused(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, host: str
) -> None:
    net = Net(sending(CONTENT, status=302, headers={"location": f"http://{host}/gnd/subjects.bin"}))

    assert run(tmp_path, "gnd", net=net) == 1

    assert net.addresses == [f"{HOST}/gnd/subjects.bin"]
    assert left_in(tmp_path) == []
    assert "away from https" in caplog.text


def test_an_optional_source_is_fetched_only_where_it_is_named(tmp_path: Path) -> None:
    optional = replace(dump("wikipedia", "wikipedia/part.jsonl.gz"), optional=True)
    dumps: dict[Source, Dump] = {"gnd": PINNED["gnd"], "wikipedia": optional}

    assert run(tmp_path, net=Net(), dumps=dumps) == 0
    assert left_in(tmp_path) == ["gnd/subjects.bin"]

    assert run(tmp_path, "wikipedia", net=Net(), dumps=dumps) == 0
    assert left_in(tmp_path) == ["gnd/subjects.bin", "wikipedia/part.jsonl.gz"]


def test_a_redirect_on_the_same_host_is_followed(tmp_path: Path) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        moved = request.url.path != "/moved"
        return sending(CONTENT, status=302 if moved else 200, headers={"location": "/moved"})(request)

    net = Net(answer)

    assert run(tmp_path, "gnd", net=net) == 0
    assert net.addresses == [f"{HOST}/gnd/subjects.bin", f"{HOST}/moved"]


def test_redirects_without_end_are_not_followed_without_end(tmp_path: Path) -> None:
    net = Net(sending(status=302, headers={"location": "/on"}))

    assert run(tmp_path, "gnd", net=net) == 1
    assert len(net.asked) == fetch.MAX_REDIRECTS + 1


def test_an_address_without_https_is_not_asked(tmp_path: Path) -> None:
    net = Net()

    assert (
        run(tmp_path, net=net, dumps={"gnd": dump("gnd", "subjects.bin", url="http://dumps.example.org")})
        == 1
    )
    assert net.asked == []


def test_a_fetch_past_its_time_is_broken_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def dripping() -> AsyncIterator[bytes]:  # each piece well within the time of one read
        for sign in CONTENT:
            yield bytes([sign])
            await asyncio.sleep(0.05)

    monkeypatch.setattr(fetch, "TOTAL_TIMEOUT_S", 0.2)

    assert run(tmp_path, "gnd", net=Net(lambda _: httpx2.Response(200, content=dripping()))) == 1
    assert left_in(tmp_path) == []
    assert "TimeoutError" in caplog.text


def test_a_fetch_that_fails_is_told_and_the_next_file_fetched_all_the_same(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken() -> AsyncIterator[bytes]:
        yield CONTENT[:5]
        raise httpx2.ReadError("the net is down")

    def answer(request: httpx2.Request) -> httpx2.Response:
        content = broken() if "page" in request.url.path else pieces(CONTENT)
        return httpx2.Response(200, content=content)

    assert run(tmp_path, net=Net(answer)) == 1  # no name: every source of the list

    assert left_in(tmp_path) == ["gnd/subjects.bin", "wikidata/props.bin"]
    assert "wikidata/page.bin" in caplog.text and "ReadError" in caplog.text
    assert "skills.csv" in caplog.text
    assert "wikidata/props.bin" not in caplog.text and "gnd" not in caplog.text


def test_what_a_killed_run_left_is_written_over(tmp_path: Path) -> None:
    (tmp_path / "gnd").mkdir()
    (tmp_path / "gnd" / "subjects.bin.part").write_bytes(CONTENT * 9)

    assert run(tmp_path, "gnd", net=Net()) == 0
    assert left_in(tmp_path) == ["gnd/subjects.bin"]
    assert (tmp_path / "gnd" / "subjects.bin").read_bytes() == CONTENT


def test_what_a_killed_run_left_goes_beside_a_file_copied_by_hand(tmp_path: Path) -> None:
    (tmp_path / "gnd").mkdir()
    (tmp_path / "gnd" / "subjects.bin").write_bytes(CONTENT)
    (tmp_path / "gnd" / "subjects.bin.part").write_bytes(CONTENT[:5])
    net = Net()

    assert run(tmp_path, "gnd", net=net) == 0
    assert net.asked == []
    assert left_in(tmp_path) == ["gnd/subjects.bin"]


def test_a_file_that_cannot_be_read_is_told_and_the_next_source_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for name in ("page.bin", "props.bin"):
        (tmp_path / "wikidata").mkdir(exist_ok=True)
        (tmp_path / "wikidata" / name).write_bytes(CONTENT)
    opened = Path.open

    def refusing(path: Path, *args: Any, **options: Any) -> Any:  # as for a file another account copied
        if path.name == "page.bin":
            raise PermissionError(13, "denied", str(path))
        return opened(path, *args, **options)

    monkeypatch.setattr(Path, "open", refusing)
    net = Net()

    assert run(tmp_path, "wikidata", "gnd", net=net) == 1

    assert net.addresses == [f"{HOST}/gnd/subjects.bin"]  # the file is there: not the command's to replace
    assert (tmp_path / "gnd" / "subjects.bin").read_bytes() == CONTENT
    assert str(tmp_path / "wikidata" / "page.bin") in caplog.text and "PermissionError" in caplog.text


def test_a_file_another_program_holds_is_named_a_moment_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    replace, tried = Path.replace, []

    def held(path: Path, target: Path) -> Path:  # as a virus scanner does on Windows
        tried.append(path)
        if len(tried) != 3:
            raise PermissionError(13, "Permission denied", str(path))
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", held)
    monkeypatch.setattr(fetch, "REPLACE_PAUSE_S", 0.001)

    assert run(tmp_path, "gnd", net=Net()) == 0
    (tmp_path / "gnd" / "subjects.bin").unlink()
    assert run(tmp_path, "gnd", net=Net()) == 1
    assert "gnd/subjects.bin was not fetched: PermissionError (Permission denied)" in caplog.text
    assert str(tmp_path) not in caplog.text


@pytest.mark.parametrize("arguments", [[], ["folder", "lexicon"], ["wikidata"], ["gnd", "wikidata"]])
def test_a_call_amiss_fetches_nothing_and_says_how(
    arguments: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.chdir(tmp_path)  # where a folder taken from the call would be made
    net = Net()

    assert fetch.main(arguments, dumps=PINNED, transport=httpx2.MockTransport(net)) == 2
    assert net.asked == []
    assert (
        "usage: python -m app.authority.fetch <folder> [wikidata] [gnd] [esco] [kldb] [wikipedia]"
        in caplog.text
    )


@pytest.mark.parametrize("status", [404, 410])
def test_an_address_that_is_gone_leads_to_the_next_step(
    status: int, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR):
        assert run(tmp_path, "gnd", net=Net(sending(status=status))) == 1

    (line,) = caplog.messages
    assert f"the server answered {status}: the source no longer has this edition" in line
    assert "copy the pinned file there if you kept it" in line
    assert "--pins" in line and "README" in line
    assert HOST not in line


@pytest.mark.parametrize("answer", [CONTENT[::-1], CONTENT[:-1], CONTENT + b"more"])
def test_another_file_at_the_address_leads_to_the_next_step(
    answer: bytes, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # an address without an edition's name has the new file one day, and no 404
    assert run(tmp_path, "gnd", net=Net(sending(answer))) == 1

    (line,) = [record.getMessage() for record in caplog.records if record.levelno == logging.ERROR]
    assert "the source may have a newer edition there" in line
    assert "copy the pinned file there if you kept it" in line
    assert "--pins" in line and "README" in line
    assert HOST not in line


def test_a_source_without_a_pinned_dump_is_not_told_as_done(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert run(tmp_path, "kldb", net=Net()) == 1
    assert "kldb: no dump is pinned" in caplog.text

    caplog.clear()
    assert run(tmp_path, net=Net(), dumps={}) == 1
    assert "no dump is pinned" in caplog.text


def test_the_command_logs_no_address_it_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    net = Net(sending(status=302, headers={"location": "/gnd/subjects.bin?Signature=abc"}))

    async def ask(_: httpx2.AsyncHTTPTransport, request: httpx2.Request) -> httpx2.Response:
        return net(request)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", ask)
    monkeypatch.setattr(files, "DUMPS", {"gnd": PINNED["gnd"]})
    monkeypatch.setattr(sys, "argv", ["fetch", str(tmp_path)])
    monkeypatch.delitem(sys.modules, "app.authority.fetch")  # else runpy warns of the module it finds

    with kept_logging(), pytest.raises(SystemExit) as ended:
        logging.getLogger("httpx2").setLevel(logging.NOTSET)
        logging.getLogger().handlers.clear()  # as a process of its own begins: pytest has its own there
        runpy.run_module("app.authority.fetch", run_name="__main__")

    said = capsys.readouterr().err
    assert ended.value.code == 1
    assert any("Signature" in address for address in net.addresses)
    assert "gnd/subjects.bin" in said
    assert "Signature" not in said and HOST not in said


def test_the_command_needs_no_setting(tmp_path: Path) -> None:
    # the process that has the net holds no secret: Settings would not be made without its variables
    ended = subprocess.run(  # noqa: S603 - this interpreter, a module of ours; a call amiss: no net
        [sys.executable, "-m", "app.authority.fetch", str(tmp_path), "lexicon"],
        cwd=Path(__file__).parents[2],
        env=environment_without_settings(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert ended.returncode == 2
    assert "usage: python -m app.authority.fetch" in ended.stderr
