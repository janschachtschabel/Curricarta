"""The migration to one embedding model (0047; plan M3c H1) over a database with the vectors of both: what it
takes, what it leaves, and that the image before it writes on beside it."""

import shutil
import uuid
from pathlib import Path

import psycopg
import pytest

from app.db.migrate import MIGRATIONS, migrate
from tests.db.concept_rows import add_concept, confirm, seed_concept_vocabulary
from tests.db.l1 import add_conversion, add_document
from tests.db.test_candidates import embed

pytestmark = pytest.mark.pg


def test_the_vectors_of_m2v_go_those_of_moz_stay_and_the_older_image_writes_on(
    empty_database_url: str, tmp_path: Path
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.iterdir():
        if migration.name.endswith(".sql") and migration.name < "0047":
            shutil.copyfile(str(migration), before / migration.name)
    migrate(empty_database_url, before)
    with psycopg.connect(empty_database_url, autocommit=True) as connection:
        seed_concept_vocabulary(connection)
        document = add_document(connection, add_conversion(connection))
        general, proposed = add_concept(connection, None, "Strom"), add_concept(connection, document, "Feld")
        for concept, home, label in ((general, None, "Strom"), (proposed, document, "Feld")):
            for model in ("m2v", "moz"):
                embed(connection, concept, home, label, (0.6, 0.8), model=model)

        assert migrate(empty_database_url)[0] == 47  # those after it come along

        assert kept(connection) == {(general, "moz"), (proposed, "moz")}
        # an embedder of the image before still runs: its vectors are taken, of any length
        embed(connection, general, None, "Strom", (0.6, 0.8), model="m2v")
        embed(connection, proposed, document, "Feld", (0.1,) * 1001, model="m2v")
        confirm(connection, proposed)
        assert len(kept(connection)) == 4


def kept(connection: psycopg.Connection) -> set[tuple[uuid.UUID, str]]:
    return set(connection.execute("SELECT subject_id, model FROM embedding").fetchall())
