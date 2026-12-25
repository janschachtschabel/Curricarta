"""What the tests of the batches' routes share: the API over a database with an editor's batches, and the
beat, which a worker runs, run by hand."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from app.api.app import create_app
from app.batches.beat import beat
from tests.batches.made import LLM, World
from tests.support import make_settings, selector_client

PUBLIC = "http://testserver:8000"
BATCHES = "/api/v1/batches"
Headers = dict[str, str]


def client_for(url: str, store: Path) -> TestClient:
    return selector_client(create_app(make_settings(database_url=url, storage_dir=store)), base_url=PUBLIC)


def run_beat(world: World) -> None:
    async def once() -> None:
        settings = make_settings(database_url=world.url, batch_jobs_at_once=50)
        async with AsyncConnectionPool(world.url, min_size=1, max_size=2, open=False) as pool:
            await beat(pool, settings, LLM)

    asyncio.run(once(), loop_factory=asyncio.SelectorEventLoop)


def detail(client: TestClient, batch: UUID | str, who: Headers, **query: Any) -> Any:
    answer = client.get(f"{BATCHES}/{batch}", headers=who, params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def release(
    client: TestClient, batch: UUID | str, who: Headers, cap: int | None = None, **changed: Any
) -> Any:
    """A release of what the page shows, at the cap it proposes where ``cap`` names none."""
    shown = detail(client, batch, who)["proposal"] or {"tokens": 1, "price": "none"}
    body = {"cap_tokens": cap or shown["tokens"], "shown_tokens": shown["tokens"], "price": shown["price"]}
    return client.post(f"{BATCHES}/{batch}/release", headers=who, json=body | changed)


def act(client: TestClient, batch: UUID | str, what: str, who: Headers) -> Any:
    return client.post(f"{BATCHES}/{batch}/{what}", headers=who)


def refused(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["code"]
