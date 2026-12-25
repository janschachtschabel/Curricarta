"""``--pins <file.json>`` of both commands (plan M3c K1): the operator's own list of files, which replaces
single sources of the built-in one. What it says is invented."""

import json
import re
from copy import deepcopy
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest

from app.authority import fetch, load
from app.authority.pins import PinsRefused, with_pins
from tests.authority.test_fetch import CONTENT, HOST, PINNED, Net, left_in, sending

SHA256 = PINNED["gnd"].files[0].sha256
FILE = {"path": "gnd-2/new.bin", "size": len(CONTENT), "sha256": SHA256, "url": f"{HOST}/new.bin"}
GND = {"version": "2", "released_on": "2026-02-03", "files": [FILE]}


def written(folder: Path, pins: Any) -> str:
    """The list at a place of its own, beside the folder of the dumps."""
    path = folder / "pins.json"
    path.write_text(pins if isinstance(pins, str) else json.dumps(pins), encoding="utf-8")
    return str(path)


def run(tmp_path: Path, pins: Any, *names: str, net: Net) -> int:
    arguments = [str(tmp_path / "dumps"), *names, "--pins", written(tmp_path, pins)]
    return fetch.main(arguments, dumps=PINNED, transport=httpx2.MockTransport(net))


def test_a_source_of_the_list_takes_the_place_of_the_built_in_one_alone(tmp_path: Path) -> None:
    net = Net()

    assert run(tmp_path, {"gnd": GND}, "wikidata", "gnd", net=net) == 0

    assert net.addresses == [f"{HOST}/wikidata/page.bin", f"{HOST}/wikidata/props.bin", f"{HOST}/new.bin"]
    assert left_in(tmp_path / "dumps") == ["gnd-2/new.bin", "wikidata/page.bin", "wikidata/props.bin"]


def test_an_optional_source_the_list_names_is_wanted_without_its_name(tmp_path: Path) -> None:
    # who wrote it into a list asked for it; the pinned one stays out of a call without names
    net = Net()
    dumps = PINNED | {"gnd": replace(PINNED["gnd"], optional=True)}
    del dumps["esco"]
    folder = str(tmp_path / "dumps")

    def fetched(*arguments: str) -> int:
        return fetch.main([folder, *arguments], dumps=dumps, transport=httpx2.MockTransport(net))

    assert fetched() == 0
    assert left_in(tmp_path / "dumps") == ["wikidata/page.bin", "wikidata/props.bin"]
    assert fetched("--pins", written(tmp_path, {"gnd": GND})) == 0
    assert net.addresses[2:] == [f"{HOST}/new.bin"]


def test_a_file_of_the_list_is_held_to_its_size_and_checksum(tmp_path: Path) -> None:
    assert run(tmp_path, {"gnd": GND}, "gnd", net=Net(sending(CONTENT[::-1]))) == 1
    assert run(tmp_path, {"gnd": GND}, "gnd", net=Net(sending(CONTENT, b"more"))) == 1
    assert left_in(tmp_path / "dumps") == []


def test_a_file_without_an_address_is_copied_by_hand(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    net = Net()
    file = {name: value for name, value in FILE.items() if name != "url"}

    assert run(tmp_path, {"gnd": GND | {"files": [file]}}, "gnd", net=net) == 1

    assert net.asked == []
    assert "copy it there" in caplog.text


def changed(**fields: Any) -> dict[str, Any]:
    return {"gnd": GND | fields}


def file_with(**fields: Any) -> dict[str, Any]:
    return changed(files=[FILE | fields])


def without(name: str, *, of_file: bool = False) -> dict[str, Any]:
    pins: dict[str, Any] = {"gnd": deepcopy(GND)}
    del (pins["gnd"]["files"][0] if of_file else pins["gnd"])[name]
    return pins


REFUSED: dict[str, tuple[Any, str]] = {
    "no json": ("{", "no JSON"),
    "no object": ([], "the list"),
    "empty": ({}, "the list"),
    "unknown source": ({"lexicon": GND}, "lexicon"),
    "source no object": ({"gnd": []}, "gnd"),
    "twice": (f'{{"gnd": {json.dumps(GND)}, "gnd": {json.dumps(GND)}}}', "gnd"),
    "unknown field": (changed(sizes=1), "gnd.sizes"),
    "no version": (without("version"), "gnd.version"),
    "blank version": (changed(version=" "), "gnd.version"),
    "long version": (changed(version="1" * 201), "gnd.version"),
    "no day": (without("released_on"), "gnd.released_on"),
    "day amiss": (changed(released_on="3.2.2026"), "gnd.released_on"),
    "day to come": (changed(released_on="9999-12-31"), "gnd.released_on"),  # whatever the clock says
    "no files": (changed(files=[]), "gnd.files"),
    "file no object": (changed(files=["x"]), "gnd.files[0]"),
    "unknown field of a file": (file_with(md5="x"), "gnd.files[0].md5"),
    "no path": (without("path", of_file=True), "gnd.files[0].path"),
    "path out": (file_with(path="../x"), "gnd.files[0].path"),
    "path with nul": (file_with(path="a\0b"), "gnd.files[0].path"),
    "no size": (without("size", of_file=True), "gnd.files[0].size"),
    "size a text": (file_with(size="16"), "gnd.files[0].size"),
    "size true": (file_with(size=True), "gnd.files[0].size"),
    "size zero": (file_with(size=0), "gnd.files[0].size"),
    "no sha256": (without("sha256", of_file=True), "gnd.files[0].sha256"),
    "sha256 short": (file_with(sha256="0" * 63), "gnd.files[0].sha256"),
    "http": (file_with(url="http://dumps.example.org/x"), "gnd.files[0].url"),
    "no host": (file_with(url="https:///x"), "gnd.files[0].url"),
    "url a number": (file_with(url=1), "gnd.files[0].url"),
    "path twice": (changed(files=[FILE, FILE | {"path": "GND-2/new.bin"}]), "gnd.files[1].path"),
    "path of another source": (file_with(path="wikidata/page.bin"), "gnd.files[0].path"),
}


@pytest.mark.parametrize(("pins", "named"), REFUSED.values(), ids=REFUSED.keys())
def test_a_list_amiss_is_refused_before_anything_is_done(
    pins: Any,
    named: str,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    net = Net()

    assert run(tmp_path, pins, net=net) == 2
    assert net.asked == []
    assert left_in(tmp_path) == ["pins.json"]
    assert f"--pins: {named}: " in caplog.text

    # the load asks for no setting before: here it would find no database
    with pytest.raises(SystemExit) as ended:
        load.main([str(tmp_path), "--pins", str(tmp_path / "pins.json")], dumps=PINNED)
    assert ended.value.code == 2
    assert f"--pins: {named}: " in capsys.readouterr().err


def test_a_day_to_come_is_refused_but_for_the_next_one(tmp_path: Path) -> None:
    path = Path(written(tmp_path, {"gnd": GND}))

    # the clock is UTC's: elsewhere it may be the day after already
    assert with_pins(PINNED, path, date(2026, 2, 2))["gnd"].released_on == date(2026, 2, 3)
    with pytest.raises(PinsRefused, match=r"^gnd\.released_on: "):
        with_pins(PINNED, path, date(2026, 2, 1))


def test_a_list_that_is_not_there_is_said(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    for arguments in (["--pins", str(tmp_path / "none.json")], ["--pins"]):
        assert fetch.main([str(tmp_path), *arguments], dumps=PINNED) == 2

    assert "--pins: the file cannot be read: FileNotFoundError" in caplog.text
    assert "usage: python -m app.authority.fetch" in caplog.text


def test_the_example_of_the_readme_is_a_list(tmp_path: Path) -> None:
    readme = (Path(__file__).parents[3] / "README.md").read_text(encoding="utf-8")
    (example,) = re.findall(r"```json\n(\{\n  \"gnd\".*?)```", readme, re.S)
    net = Net(sending(status=404))

    assert run(tmp_path, example, "gnd", net=net) == 1
    assert len(net.asked) == 2
