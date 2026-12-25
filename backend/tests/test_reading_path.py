"""Whoever reads waits for nobody else (plan M3b J1): every GET route of the app answers with the net locked,
in the API's process and in the children it starts for the exports. The routes are the app's own list, so a
new one joins by itself; one with a parameter this file has no value for fails until it is given one."""

import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, get_args

import pytest
from psycopg.conninfo import conninfo_to_dict

from app.api.app import create_app
from app.api.internal import INTERNAL_PATHS
from app.core.storage import FileSystemStorage
from app.db.authority import Searched
from app.pipeline import occupation_said
from tests.api.test_documents import PUBLIC, an_account, url
from tests.reading_routes import DOCUMENT, INTERNAL, everything, reading_routes, until_ready
from tests.support import make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared with test_documents

# What the routes of the alignments and the occupations read of the authority data, and a word that
# is in no empty answer
ALIGNED = {
    "/api/v1/concepts/{concept_id}": "wikipedia.org/wiki/Strom_%28Physik%29",
    "/api/v1/alignments/run": '"kldb"',
    "/api/v1/alignments/counts": '"wikidata"',
    "/api/v1/alignments/review": "wikipedia.org/wiki/Strom_%28Technik%29",
    "/api/v1/concepts/{concept_id}/alignments": "Strom (Physik)",
    "/api/v1/authority/{system}": '"version"',
    f"{DOCUMENT}/occupations": "Stromfalter/in",
    f"{DOCUMENT}/occupations/open": "Stromknicker/in",
    "/api/v1/occupations": "Stromfalter/in",
    f"{DOCUMENT}/concepts.ttl": "kldbCode",
}
OUTSIDE = ("example.org", 443)
# Run by every Python started meanwhile, before its own code: where it asks for an address outside, that is
# written down and refused
_LOCK = """
import os, sys
def _barred(event, args, allowed={allowed!r}, noted={noted!r}):
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.connect", "socket.sendto"):
        address = args[0] if event.startswith("socket.get") else args[1]
        host = address[0] if isinstance(address, tuple) else address
        if host not in allowed:
            with open(noted, "a", encoding="utf-8") as notes:
                print(event, host, file=notes)
            raise OSError("no net in this test")
sys.addaudithook(_barred)
"""


class LockedNet:
    """What was asked of the net but this machine and the test database, by the process and its children."""

    def __init__(self, notes: Path) -> None:
        self.here: list[Any] = []
        self.notes = notes

    def asked(self) -> list[Any]:
        """What was asked since the last look."""
        found = [*self.here, *(self.notes.read_text("utf-8").splitlines() if self.notes.exists() else [])]
        self.here.clear()
        self.notes.unlink(missing_ok=True)
        return found


@pytest.fixture
def locked(url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LockedNet]:
    allowed = {"127.0.0.1", "::1", "localhost", str(conninfo_to_dict(url).get("host"))}
    net = LockedNet(tmp_path / "asked.txt")
    folder = tmp_path / "lock"
    folder.mkdir()
    (folder / "sitecustomize.py").write_text(
        _LOCK.format(allowed=allowed, noted=str(net.notes)), encoding="utf-8"
    )
    monkeypatch.setenv(
        "PYTHONPATH", os.pathsep.join(filter(None, [str(folder), os.environ.get("PYTHONPATH")]))
    )
    find, connect, connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex

    def outside(host: Any) -> None:
        if (host.decode() if isinstance(host, bytes) else host) not in allowed:
            net.here.append(host)
            raise OSError("no net in this test")

    def finding(host: Any, *args: Any, **named: Any) -> Any:
        outside(host)
        return find(host, *args, **named)

    def connecting(self: socket.socket, address: Any) -> None:
        outside(address[0])
        connect(self, address)

    def trying(self: socket.socket, address: Any) -> int:
        outside(address[0])
        return connect_ex(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", finding)
    monkeypatch.setattr(socket.socket, "connect", connecting)
    monkeypatch.setattr(socket.socket, "connect_ex", trying)
    yield net


def test_the_lock_holds_here_and_in_a_child(locked: LockedNet) -> None:
    # else the test below would pass whatever is asked
    with pytest.raises(OSError, match="no net in this test"):
        socket.create_connection(OUTSIDE)
    assert locked.asked() == [OUTSIDE[0]]

    asking = f"import socket; socket.create_connection({OUTSIDE!r})"
    child = subprocess.run([sys.executable, "-c", asking], capture_output=True, timeout=60, check=False)  # noqa: S603
    assert child.returncode == 1
    assert locked.asked() == [f"socket.getaddrinfo {OUTSIDE[0]}"]


def test_the_reading_path_asks_no_third_party(
    url: str, tmp_path: Path, locked: LockedNet, monkeypatch: pytest.MonkeyPatch
) -> None:
    # compared in a child, as with a whole directory
    monkeypatch.setattr(occupation_said, "FEW_NAMES", 0)
    store = tmp_path / "objects"
    app = create_app(make_settings(
        database_url=url, storage_dir=store, interpretation_enabled=True, embedding_models="moz",
    ))  # fmt: skip
    _, admin = an_account(url, "Leitung", ("admin",))
    values = everything(url, FileSystemStorage(store))
    refused = {}
    asked = {}
    empty = []
    told = dict.fromkeys(ALIGNED, "")
    with selector_client(app, base_url=PUBLIC) as client:
        until_ready(client)
        for path, query in reading_routes(app):
            base = INTERNAL if path in INTERNAL_PATHS else PUBLIC
            for system in get_args(Searched) if "{system}" in path else [""]:
                given = values | {"system": system}
                answer = client.get(
                    base + path.format_map(given), headers=admin, params={name: given[name] for name in query}
                )
                if answer.status_code != 200:  # refused, it shows nothing of what the route asks
                    refused[path, system] = (answer.status_code, answer.text)
                if path in ALIGNED and ALIGNED[path] not in answer.text:
                    empty.append((path, system, answer.text))
                if found := locked.asked():
                    asked[path, system] = found
                told.pop(path, None)

    assert refused == {}
    assert empty == []  # nor does one that has nothing to tell
    assert told == {}
    assert asked == {}
