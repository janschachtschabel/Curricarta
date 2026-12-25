"""What the tests of the batches' routes share: the API over a database with an editor's batches, and the
beat, which a worker runs, run by hand."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from app.api.app import create_app
from app.batches.beat import beat
from app.db.migrate import migrate
from app.llm.client import price_of
from tests.batches.made import LLM, World, seed_names
from tests.db.l1 import CV
from tests.support import make_settings, seed_account, selector_client

PUBLIC = "http://testserver:8000"
BATCHES = "/api/v1/batches"
Headers = dict[str, str]
Editor = tuple[World, Headers]
PRICE = price_of(LLM)
SCHOOL: dict[str, Any] = {"sector_scheme": CV + "EducationSectors", "sector_iri": CV + "sec_school"}


def an_editor(url: str) -> Editor:
    migrate(url)
    seed_names(url)
    account, headers = seed_account(url, "Redaktion", ["redaktion"])
    world = World(url, account)
    world.quota(None)
    return world, headers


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
    shown = detail(client, batch, who)["proposal"] or {"tokens": 1, "rest_tokens": 1, "price": "none"}
    body = {"cap_tokens": cap or shown["tokens"], "shown_rest_tokens": shown["rest_tokens"]}
    body |= {"price": shown["price"]}
    return client.post(f"{BATCHES}/{batch}/release", headers=who, json=body | changed)


def act(client: TestClient, batch: UUID | str, what: str, who: Headers) -> Any:
    return client.post(f"{BATCHES}/{batch}/{what}", headers=who)


def refused(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["code"]


def make(client: TestClient, who: Headers, *sources: UUID, **more: Any) -> Any:
    """Under a key of its own, where ``more`` names none."""
    body = {"title": "Physik NRW", "source_ids": [str(source) for source in sources], **more}
    body.setdefault("request_key", str(uuid4()))
    return client.post(BATCHES, headers=who, json=body)


def released(world: World, batch: UUID) -> dict[str, Any]:
    [row] = world.rows(
        "SELECT state, held_code, cap_tokens, released_for, released_by FROM batch WHERE id = %s", batch
    )
    return row


def a_job_over(world: World, batch: UUID) -> UUID:
    """An extraction of the batch's first source that failed."""
    world.rows("INSERT INTO job_lane (lane) VALUES (%s) ON CONFLICT DO NOTHING", str(world.who))
    [job] = world.rows(
        "INSERT INTO job (id, kind, lane, payload) VALUES (gen_random_uuid(), 'batch.extract', %s, '{}')"
        " RETURNING id",
        str(world.who),
    )
    world.rows("INSERT INTO batch_job (job_id, batch_id, position) VALUES (%s, %s, 1)", job["id"], batch)
    world.end(job["id"], "failed", code="batch_cap")
    return UUID(str(job["id"]))


def extractions(world: World) -> int:
    return len(world.rows("SELECT id FROM job WHERE kind = 'batch.extract'"))
