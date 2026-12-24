"""Whoever reads waits for nobody else (plan M3b J1): every GET route of the app answers with the net locked,
in the API's process and in the children it starts for the exports. The routes are the app's own list, so a
new one joins by itself; one with a parameter this file has no value for fails until it is given one."""

import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from psycopg.conninfo import conninfo_to_dict

from app.api.app import create_app
from app.api.internal import INTERNAL_PATHS
from app.core.storage import FileSystemStorage
from tests.api.test_alignments import load
from tests.api.test_concepts_export import interpreted
from tests.api.test_documents import PUBLIC, an_account, url
from tests.db.authority_rows import entry
from tests.db.test_authority_search import iri
from tests.support import make_settings, selector_client

pytestmark = pytest.mark.pg
__all__ = ["url"]  # the fixture, shared with test_documents

INTERNAL = "http://testserver:9000"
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


def test_the_reading_path_asks_no_third_party(url: str, tmp_path: Path, locked: LockedNet) -> None:
    store = tmp_path / "objects"
    app = create_app(make_settings(
        database_url=url, storage_dir=store, interpretation_enabled=True, embedding_models="m2v,moz",
    ))  # fmt: skip
    _, admin = an_account(url, "Leitung", ("admin",))
    values = everything(url, FileSystemStorage(store))
    refused = {}
    asked = {}
    with selector_client(app, base_url=PUBLIC) as client:
        for path, query in reading_routes(app):
            base = INTERNAL if path in INTERNAL_PATHS else PUBLIC
            answer = client.get(
                base + path.format_map(values), headers=admin, params={name: values[name] for name in query}
            )
            if answer.status_code != 200:  # refused, it shows nothing of what the route asks
                refused[path] = (answer.status_code, answer.text)
            if found := locked.asked():
                asked[path] = found

    assert refused == {}
    assert asked == {}


def reading_routes(app: Any) -> list[tuple[str, list[str]]]:
    """Each route the app answers a GET on, with the query parameters it requires."""
    routes = []
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        if "GET" in (getattr(route, "methods", None) or ()):
            asked = route.dependant.query_params if isinstance(route, APIRoute) else []
            routes.append(
                (str(context.path), [each.alias for each in asked if each.field_info.is_required()])
            )
    assert "/api/v1/documents/{document_id}/concepts.ttl" in dict(routes)
    return routes


def everything(url: str, files: FileSystemStorage) -> dict[str, str]:
    """A value of every parameter a GET route takes: a frozen import, which every export takes, interpreted,
    its entry's file in the store, a job, and authority data with an entry for the words asked."""
    owner, _ = an_account(url)
    document, link = interpreted(url, owner)
    load(url, "esco", entry(iri(1), "Strom messen", kind="skill"))
    with psycopg.connect(url, autocommit=True) as connection:

        def one(query: str, value: object = document) -> str:
            row = connection.execute(query, (value,)).fetchone()
            assert row is not None
            return str(row[0])

        source = one("SELECT source_id FROM document WHERE id = %s")
        key = one("SELECT f.storage_key FROM source s JOIN source_file f ON f.id = s.file_id WHERE s.id = %s",
                  UUID(source))  # fmt: skip
        files.put(key, b"%PDF-1.7 (invented)")
        connection.execute("INSERT INTO job_lane (lane) VALUES (%s)", (str(owner),))
        job = one("INSERT INTO job (id, kind, lane, payload) VALUES (gen_random_uuid(), 'source.fetch', %s,"
                  " '{}') RETURNING id", str(owner))  # fmt: skip
        return {
            "account_id": str(owner), "job_id": job, "source_id": source, "document_id": document,
            "node_id": one("SELECT id FROM node WHERE document_id = %s"),
            "statement_id": one("SELECT id FROM statement WHERE document_id = %s"),
            "concept_id": one("SELECT concept_id FROM concept_link WHERE id = %s", link),
            "sector": "school", "system": "esco", "page": "1", "q": "Strom", "kind": "unreviewed",
        }  # fmt: skip
