"""``--pins <file.json>`` of app/authority/fetch.py and load.py (plan M3c K1): the operator's own list of
files, for a source whose pinned edition is gone or older than what is wanted. A source it names takes the
place of the one of app/authority/files.py, whole; the others stay as they are.

    {"gnd": {"version": "...", "released_on": "2026-11-17", "files": [
        {"path": "gnd/...", "size": 1, "sha256": "...", "url": "https://..."}]}}

A file without ``url`` is copied by hand. The list says what the load trusts, so it lies where the fetch
cannot write, and it is read strictly: whatever is amiss refuses it whole, before anything is fetched or
loaded. A ``PinsRefused`` names the field and never says its value: an address may be a signed one.
"""

import json
import re
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path, PureWindowsPath
from typing import Any, Final, TypeGuard, get_args
from urllib.parse import urlsplit

from app.authority.files import Dump, DumpFile
from app.db.authority import Source
from app.domain.text import storable

VERSION_LIMIT: Final = 200  # signs, as the table has it (migration authority)
_SHA256 = re.compile(r"[0-9a-f]{64}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class PinsRefused(Exception):
    """A list that is not taken: the field and what it needs."""


def with_pins(dumps: Mapping[Source, Dump], path: Path, today: date) -> dict[Source, Dump]:
    """``dumps`` with the sources of the list at ``path`` in place of their own. ``today`` is UTC's."""
    try:
        listed = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_once)
    except OSError as error:
        raise PinsRefused(f"the file cannot be read: {type(error).__name__}") from error
    except (ValueError, RecursionError) as error:  # an encoding other than UTF-8 is one too
        raise PinsRefused("no JSON: the file is not one object in UTF-8") from error
    if not isinstance(listed, dict) or not listed:
        raise PinsRefused("the list: an object with a source or more is needed")
    pins: dict[Source, Dump] = {}
    for name, entry in listed.items():
        source = next((each for each in get_args(Source) if each == name), None)
        if source is None:
            raise PinsRefused(f"{name}: no source; there are {', '.join(get_args(Source))}")
        pins[source] = _dump(source, entry, today)
    merged = {**dumps, **pins}
    _refuse_shared_paths(merged, pins)
    return merged


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object's fields; of one named twice JSON would keep the last, unsaid."""
    fields: dict[str, Any] = {}
    for name, value in pairs:
        if name in fields:
            raise PinsRefused(f"{name}: named twice in one object")
        fields[name] = value
    return fields


def _dump(source: Source, entry: object, today: date) -> Dump:
    fields = _fields(source, entry, {"version", "released_on", "files"})
    version, day, files = fields.get("version"), fields.get("released_on"), fields.get("files")
    if not _text(version) or len(version) > VERSION_LIMIT:
        raise PinsRefused(f"{source}.version: a text of 1 to {VERSION_LIMIT} signs is needed")
    try:
        if not isinstance(day, str) or _DAY.fullmatch(day) is None:
            raise ValueError
        released_on = date.fromisoformat(day)
    except ValueError as error:
        raise PinsRefused(f"{source}.released_on: a day as 2026-01-31 is needed") from error
    # A mistyped later year would keep every newer release out (app/authority/load.py, ``kept``). East of UTC
    # it may be the next day already.
    if released_on > today + timedelta(days=1):
        raise PinsRefused(f"{source}.released_on: a day that has come is needed, not one in the future")
    if not isinstance(files, list) or not files:
        raise PinsRefused(f"{source}.files: a list of one file or more is needed")
    made = tuple(_file(f"{source}.files[{place}]", file) for place, file in enumerate(files))
    return Dump(source, version, released_on, made)


def _file(place: str, entry: object) -> DumpFile:
    fields = _fields(place, entry, {"path", "size", "sha256", "url"})
    path, size, sha256, url = (fields.get(name) for name in ("path", "size", "sha256", "url"))
    if type(size) is not int or size < 1:  # true is an int too
        raise PinsRefused(f"{place}.size: the file's size in bytes is needed, a whole number")
    if not isinstance(sha256, str) or _SHA256.fullmatch(sha256) is None:
        raise PinsRefused(f"{place}.sha256: 64 hexadecimal digits in small letters are needed")
    if url is not None and not _https(url):
        raise PinsRefused(f"{place}.url: an address that begins with https:// is needed, or none")
    try:
        if not _text(path):
            raise ValueError
        return DumpFile(path, size, sha256, url)
    except ValueError as error:
        raise PinsRefused(f"{place}.path: the path of a file inside the folder is needed") from error


def _fields(place: str, entry: object, known: set[str]) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise PinsRefused(f"{place}: an object is needed")
    if unknown := sorted(set(entry) - known):
        raise PinsRefused(f"{place}.{unknown[0]}: no such field; there are {', '.join(sorted(known))}")
    return entry


def _text(value: object) -> TypeGuard[str]:
    """Whether it is a text that says something, and that the store and the file system take."""
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        storable(value)
    except ValueError:
        return False
    return True


def _https(url: object) -> TypeGuard[str]:
    try:
        return isinstance(url, str) and url.startswith("https://") and bool(urlsplit(url).hostname)
    except ValueError:
        return False


def _refuse_shared_paths(merged: Mapping[Source, Dump], pins: Mapping[Source, Dump]) -> None:
    """One path for two files: the fetch would write the one over the other. As Windows reads them, where case
    says nothing."""
    taken = {_key(file) for source, dump in merged.items() if source not in pins for file in dump.files}
    for source, dump in pins.items():
        for place, file in enumerate(dump.files):
            if _key(file) in taken:
                raise PinsRefused(f"{source}.files[{place}].path: another file has the same path")
            taken.add(_key(file))


def _key(file: DumpFile) -> str:
    return PureWindowsPath(file.path).as_posix().casefold()
