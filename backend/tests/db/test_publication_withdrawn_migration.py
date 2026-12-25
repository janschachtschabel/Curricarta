"""The migration that notes when a publication was taken back (0054; plan M4 A2) takes over what the audit log
still holds: the last time, of the documents there are."""

import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from app.db.migrate import MIGRATIONS, migrate
from tests.db.l1 import add_conversion, add_document, seed_vocabulary

pytestmark = pytest.mark.pg


def test_what_the_audit_log_holds_of_withdrawals_is_taken_over(
    empty_database_url: str, tmp_path: Path
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.iterdir():
        if migration.name.endswith(".sql") and migration.name < "0054":
            shutil.copyfile(str(migration), before / migration.name)
    migrate(empty_database_url, before)
    first, last = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 3, 1, tzinfo=UTC)
    with psycopg.connect(empty_database_url, autocommit=True) as connection:
        seed_vocabulary(connection)
        made = add_conversion(connection)
        document, published = add_document(connection, made), add_document(connection, made)
        for at, action, subject in (
            (last, "document.withdraw", document),
            (first, "document.withdraw", document),
            (last, "document.publish", published),
            (last, "document.withdraw", uuid.uuid4()),  # deleted since
        ):
            connection.execute(
                "INSERT INTO audit_log (at, action, subject) VALUES (%s, %s, %s)",
                (at, action, f"document:{subject}"),
            )

        migrate(empty_database_url)

        found = connection.execute("SELECT document_id, withdrawn_at FROM publication_withdrawn").fetchall()
        assert found == [(document, last)]
