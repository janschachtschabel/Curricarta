"""What the tests of the editors' list share (plan M4 A2): a pile of drafts as a run over many leaves them,
the list read, a worker's work, and the first pass of the page."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from app.api.app import create_app
from app.core.storage import open_storage
from app.core.storage_async import AsyncStorage
from app.jobs.context import JobContext
from app.jobs.handlers import make_handlers
from app.jobs.worker import Worker
from tests.api.interpreted import BASE
from tests.api.test_document_units import a_run
from tests.api.test_documents import PUBLIC, a_conversion, an_account
from tests.db.l1 import SCHOOL, add_document, add_specification
from tests.support import make_settings, selector_client

type Header = dict[str, str]
type Row = dict[str, Any]
LIST = "/api/v1/documents/settling"


@pytest.fixture
def client(url: str, tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(database_url=url, storage_dir=tmp_path, iri_base=BASE)
    with selector_client(create_app(settings), base_url=PUBLIC) as opened:
        yield opened


class Pile:
    """Drafts of entries of no account, each checked once, as a run over many leaves them."""

    def __init__(
        self, url: str, name: str = "Masse", *, shared: bool = True, owner: UUID | None = None
    ) -> None:
        self.url, self.shared = url, shared
        self.header: Header = {}
        if owner is None:
            owner, self.header = an_account(url, name)
        self.owner = owner
        self.made = self.entry(owner.bytes[-1:])

    def entry(self, digest: bytes) -> dict[str, UUID]:
        made = a_conversion(self.url, self.owner, (digest * 32)[:32])
        if self.shared:
            with psycopg.connect(self.url, autocommit=True) as connection:
                connection.execute(
                    "UPDATE source SET owner_id = NULL, rights_status = 'amtlich',"
                    " rights_evidence = 'Impressum' WHERE id = %s",
                    (made["source"],),
                )
        return made

    def add(
        self, title: str | None = "Kernlehrplan Physik", *, checked: bool = True,
        of: dict[str, UUID] | None = None, frozen: bool = False, named: str = "Physik Gymnasium Klassen 5-10",
        **columns: Any,
    ) -> str:  # fmt: skip
        """A draft with one curriculum, read whole and checked, of the country and year given or of these."""
        columns = {
            "regions": ["DE-NW"], "issued": "2019", "title": title,
            "document_type_iri": SCHOOL + "dt-Lehrplan",
        } | columns  # fmt: skip
        with psycopg.connect(self.url, autocommit=True) as connection:
            document = add_document(connection, of or self.made, **columns)
            add_specification(connection, document, title=named)
            if frozen:
                connection.execute(
                    "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s",
                    (f"https://example.org/doc/{document.hex}", document),
                )
        if not frozen:
            a_run(self.url, str(document), "X4")
        if checked and not frozen:
            a_run(self.url, str(document), "X5")
        return str(document)


@pytest.fixture
def pile(url: str) -> Pile:
    return Pile(url)


def listed(client: TestClient, header: Header, **params: Any) -> dict[str, Any]:
    answer = client.get(LIST, headers=header, params=params)
    assert answer.status_code == 200, answer.text
    return dict(answer.json())


def ids(told: dict[str, Any]) -> tuple[list[str], int]:
    return [row["id"] for row in told["entries"]], told["total"]


def row_of(client: TestClient, header: Header, document: str) -> Row:
    return dict(next(row for row in listed(client, header)["entries"] if row["id"] == document))


def work_off(url: str, store: Path) -> None:
    """What a worker does with every job that waits, by the handlers it starts with."""
    settings = make_settings(database_url=url, storage_dir=store, iri_base=BASE)

    async def work() -> None:
        async with AsyncConnectionPool(url, min_size=1, max_size=4, open=False) as pool:
            context = JobContext(pool, AsyncStorage(open_storage(settings)), settings)
            worker = Worker(pool, make_handlers(context), owner="settling-worker")
            while await worker.run_once():
                pass

    asyncio.run(work(), loop_factory=asyncio.SelectorEventLoop)


def settle(client: TestClient, header: Header, row: Row, issuer: str = "Ministerium") -> None:
    """The first pass of the page for the row: what is proposed set by the routes there are."""
    at = f"/api/v1/documents/{row['id']}"
    work, edition = row["proposal"]["work"], row["proposal"]["edition"]
    body = (
        {"work_id": work["id"]}
        if work["id"]
        else {name: work[name] for name in ("title", "region", "short_title")}
    )
    for path, sent in ((f"{at}/work", body), (at, {"issuer": issuer, "edition": edition})):
        answer = client.patch(path, headers=header, json=sent)
        assert answer.status_code == 200, answer.text
    assert client.post(f"{at}/check", headers=header).status_code == 202
