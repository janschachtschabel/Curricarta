"""The world of a beat: a migrated database with an editor, and the settings of a worker."""

from collections.abc import AsyncIterator

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.core.settings import Settings
from app.db.accounts import create_account
from app.db.migrate import migrate
from app.vocab.lookup import REGIONS
from tests.batches.made import World
from tests.db.l1 import CV, seed_vocabulary
from tests.support import make_settings

DE_NW = "https://w3id.org/wlo/curriculum/region/DE-NW"


@pytest.fixture
async def pool(database_url: str) -> AsyncIterator[AsyncConnectionPool]:
    migrate(database_url)
    async with AsyncConnectionPool(database_url, min_size=1, max_size=6, open=False) as opened:
        yield opened


@pytest.fixture
async def world(pool: AsyncConnectionPool, database_url: str) -> World:
    with psycopg.connect(database_url) as connection:
        seed_vocabulary(connection)
        seed_vocabulary(connection, {REGIONS: [(DE_NW, [], [])]})
        # as a source of a batch names them
        for iri, notation in ((CV + "sec_school", "school"), (DE_NW, "DE-NW")):
            connection.execute("UPDATE vocab_concept SET notation = %s WHERE iri = %s", (notation, iri))
    async with pool.connection() as connection:
        return World(database_url, await create_account(connection, "Redaktion", ["redaktion"]))


@pytest.fixture
def settings(database_url: str) -> Settings:
    """Room for many jobs at once, but for the tests of the room itself."""
    return make_settings(database_url=database_url, batch_jobs_at_once=50)
