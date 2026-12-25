"""The tables of authority data (migration authority; plan M3c A1): what a release, an entry, its labels and
its relations must have, and which labels are looked up by their words."""

import uuid
from collections.abc import Iterator
from itertools import chain
from typing import Any, get_args

import psycopg
import pytest
from psycopg import errors, sql

from app.db.authority import KINDS, Kind, Source
from app.db.migrate import migrate
from app.domain.alignment import System
from tests.db.l1 import listed_values

pytestmark = pytest.mark.pg

TABLES = ("authority_release", "authority_source", "authority_entry", "authority_label", "authority_relation")


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        yield opened


def add(connection: psycopg.Connection, table: str, **values: Any) -> None:
    connection.execute(
        sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier(table),
            sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join(map(sql.Placeholder, values)),
        ),
        values,
    )


def add_release(connection: psycopg.Connection, source: str = "wikidata", **changes: Any) -> uuid.UUID:
    release = uuid.uuid4()
    values = {"version": "1", "released_on": "2026-12-01", "files_hash": "0" * 64, "entries": 1} | changes
    add(connection, "authority_release", id=release, source=source, **values)
    return release


ENTRY: dict[str, Any] = {"id": "Q900000001", "kind": "item", "label": "Erfundene Folge"}
LABEL: dict[str, Any] = {
    "entry_id": "Q900000001", "source": "wikidata", "label": "Erfundene Folge",
    "label_key": "erfundene folge", "base_key": "erfundene folge", "role": "pref",
}  # fmt: skip
RELATION: dict[str, Any] = {"from_id": "99999", "to_id": "9999", "rank": 1}


def test_the_lists_are_those_of_the_code(connection: psycopg.Connection) -> None:
    for table in ("authority_release", "authority_source"):
        assert listed_values(connection, table, "source") == set(get_args(Source))
    assert listed_values(connection, "authority_source", "last_outcome") == {"loaded", "unchanged", "failed"}
    assert listed_values(connection, "authority_entry", "kind") == set(get_args(Kind))
    assert {source for source, kinds in KINDS.items() if "article" in kinds} == {"wikipedia"}
    assert set(chain(*KINDS.values())) == set(get_args(Kind))
    assert listed_values(connection, "authority_label", "role") == {"pref", "alt"}


@pytest.mark.parametrize(
    ("table", "row", "wrong", "constraint"),
    [
        ("authority_entry", ENTRY, {"label": "a" * 501}, "authority_entry_label_check"),
        ("authority_entry", ENTRY, {"label": " "}, "authority_entry_label_check"),
        ("authority_entry", ENTRY, {"same_as": "118540238"}, "authority_entry_same_as_check"),
        ("authority_label", LABEL, {"label_key": "ä" * 1001}, "authority_label_label_key_check"),
        ("authority_label", LABEL, {"base_key": "ä" * 1001}, "authority_label_base_key_check"),
        ("authority_relation", RELATION, {"rank": 0}, "authority_relation_rank_check"),
    ],
    ids=["label-long", "label-blank", "same-as-no-item", "key-long", "base-long", "rank"],
)
def test_a_row_past_its_limits_is_refused(
    connection: psycopg.Connection, table: str, row: dict[str, Any], wrong: dict[str, Any], constraint: str
) -> None:
    release = add_release(connection)
    add(connection, table, release_id=release, **row)

    with pytest.raises(errors.CheckViolation) as refused:
        add(connection, table, release_id=release, **(row | {next(iter(row)): "other"} | wrong))

    assert refused.value.diag.constraint_name == constraint


def test_the_limits_themselves_are_kept(connection: psycopg.Connection) -> None:
    # the longest key and base an index takes beside the release's id
    release = add_release(connection)
    longest = {"label": "a" * 500, "label_key": "ä" * 1000, "base_key": "ö" * 1000}

    add(connection, "authority_entry", release_id=release, **(ENTRY | {"label": "a" * 500}))
    add(connection, "authority_label", release_id=release, **(LABEL | longest))


def test_nothing_is_aligned_to_wikipedia(connection: psycopg.Connection) -> None:
    # its entries are introductions, shown beside a link to the item they are of
    for table in ("alignment", "alignment_lookup"):
        assert listed_values(connection, table, "system") == set(get_args(System))
    assert set(get_args(Source)) - set(get_args(System)) == {"kldb", "wikipedia"}


def test_a_source_points_at_a_release_of_its_own(connection: psycopg.Connection) -> None:
    release = add_release(connection, "gnd")
    add(connection, "authority_source", source="esco", last_outcome="failed")  # tried, never loaded

    with pytest.raises(errors.ForeignKeyViolation):
        add(connection, "authority_source", source="wikidata", active_release_id=release)
    add(connection, "authority_source", source="gnd", active_release_id=release)
    with pytest.raises(errors.ForeignKeyViolation):
        connection.execute("DELETE FROM authority_release WHERE id = %s", (release,))


def test_a_label_says_the_source_of_its_release(connection: psycopg.Connection) -> None:
    # the indexes of words go by it
    release = add_release(connection)

    with pytest.raises(errors.ForeignKeyViolation):
        add(connection, "authority_label", release_id=release, **(LABEL | {"source": "esco"}))


def test_the_word_indexes_leave_out_wikidata_and_gnd(connection: psycopg.Connection) -> None:
    found = connection.execute(
        "SELECT c.relname, pg_get_expr(i.indpred, i.indrelid), 'fastupdate=off' = ANY(c.reloptions)"
        " FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_am m ON m.oid = c.relam"
        " WHERE m.amname = 'gin' AND i.indrelid::regclass::text LIKE 'authority%'"
        " ORDER BY c.relname"
    ).fetchall()

    predicate = "(source = ANY (ARRAY['esco'::text, 'kldb'::text]))"
    assert found == [
        ("authority_label_trigrams", predicate, True), ("authority_label_words", predicate, True)
    ]  # fmt: skip


def test_the_lookups_have_their_indexes(connection: psycopg.Connection) -> None:
    rows = connection.execute(
        "SELECT pg_get_indexdef(indexrelid) FROM pg_index WHERE indrelid::regclass::text LIKE 'authority%'"
    ).fetchall()
    indexed = {definition.split(" ON public.")[1] for (definition,) in rows}

    assert {
        "authority_label USING btree (release_id, label_key)",
        "authority_label USING btree (release_id, base_key)",
        "authority_entry USING btree (release_id, same_as)",
        "authority_entry USING btree (release_id, kind, code)",
    } <= indexed


def test_authority_data_names_no_table_but_its_own(connection: psycopg.Connection) -> None:
    named = connection.execute(
        "SELECT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint"
        " WHERE contype = 'f' AND (conrelid::regclass::text LIKE 'authority%'"
        " OR confrelid::regclass::text LIKE 'authority%')"
    ).fetchall()

    assert named and {name for pair in named for name in pair} <= set(TABLES)
