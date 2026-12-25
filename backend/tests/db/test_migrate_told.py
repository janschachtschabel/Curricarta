"""What a failed migration says: the database's sentence and the file's line where the sentence tells of the
file alone, and never a value of a row the migration met."""

from pathlib import Path

import pytest

from app.db.migrate import MigrationError, migrate

pytestmark = pytest.mark.pg

MARKER = "Geheimwort"
FILLED = f"CREATE TABLE plan (title text);\nINSERT INTO plan VALUES ('Ä {MARKER}');\n"
REFUSES = (
    "CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN"
    " RAISE EXCEPTION 'no title %', OLD.title USING ERRCODE = '{state}'; END $$;\n"
    "CREATE TRIGGER refuses BEFORE UPDATE ON plan FOR EACH ROW EXECUTE FUNCTION refuse();\n"
    "UPDATE plan SET title = 'x';"
)


def told(url: str, directory: Path, broken: str) -> str:
    """What the runner says of ``broken``, applied over a table that holds the marker."""
    for name, content in {"0001_filled.sql": FILLED, "0002_broken.sql": broken}.items():
        (directory / name).write_text(content, encoding="utf-8", newline="\n")
    with pytest.raises(MigrationError) as failed:
        migrate(url, directory)
    return str(failed.value)


@pytest.mark.parametrize(
    ("broken", "said"),
    [
        (
            "-- Übersicht, zwei Wörter\nCREATE TABLE a (n int);\n  ALTER TABLE nowhere ADD n int, ADD m int;",
            'UndefinedTable: 42P01: relation "nowhere" does not exist',
        ),
        (
            "-- Übersicht\n\nCREATE TABLE a (b nosuchtype);",
            'UndefinedObject: 42704, line 3: type "nosuchtype" does not exist',
        ),
        (
            "SELECT 1;\nSELECT title FROM nowhere;",
            'UndefinedTable: 42P01, line 2: relation "nowhere" does not exist',
        ),
        (
            "ALTER TABLE plan ADD CONSTRAINT short CHECK (length(title) < 3);",
            "CheckViolation: 23514, constraint short, table plan:"
            ' check constraint "short" of relation "plan" is violated by some row',
        ),
    ],
)
def test_a_migration_that_breaks_names_the_fault_and_its_line(
    empty_database_url: str, tmp_path: Path, broken: str, said: str
) -> None:
    assert told(empty_database_url, tmp_path, broken) == f"0002_broken.sql failed: {said}"


@pytest.mark.parametrize(
    ("broken", "said"),
    [
        ("SELECT title::uuid FROM plan;", "InvalidTextRepresentation: 22P02"),
        (REFUSES.format(state="check_violation"), "CheckViolation: 23514, function refuse"),
        (REFUSES.format(state="undefined_table"), "UndefinedTable: 42P01, function refuse"),
        (REFUSES.format(state="P0001"), "RaiseException: P0001, function refuse"),
    ],
)
def test_a_value_the_migration_met_is_not_told(
    empty_database_url: str, tmp_path: Path, broken: str, said: str
) -> None:
    assert told(empty_database_url, tmp_path, broken) == f"0002_broken.sql failed: {said}"
