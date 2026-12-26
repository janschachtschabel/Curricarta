"""The measure of the map's queries (app/db/measure_map.py; plan M4 A6): what it writes, what it prints, that
it takes no database but its own, and that it fails where a search tells by what it reads whether a word is
there."""

import re
from collections.abc import Iterator
from typing import Any, LiteralString

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from app.db import measure_map, wording_search
from app.db.map_rules import not_counted
from app.db.measure_map import QUERIES, main
from app.db.measure_map_data import NODES, STATEMENTS, Filled, fill
from app.db.section_words import no_words
from tests.support import kept_logging, without_settings_variables

pytestmark = [pytest.mark.pg, pytest.mark.usefixtures("preloaded_vocabulary")]
DOCUMENTS = 40


async def filled(url: str, seed: int = 1) -> Filled:
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
        return await fill(connection, DOCUMENTS * STATEMENTS, seed)


def one(connection: psycopg.Connection, query: str, *binds: object) -> tuple[Any, ...]:
    row = connection.execute(query, binds or None).fetchone()
    assert row is not None
    return tuple(row)


@pytest.mark.anyio
async def test_what_is_written_is_a_stock_of_curricula(database_url: str) -> None:
    made = await filled(database_url)

    with psycopg.connect(database_url, autocommit=True) as connection:
        assert one(connection, "SELECT count(*) FROM document") == (DOCUMENTS,)
        each = "SELECT min(n), max(n) FROM (SELECT count(*) AS n FROM {} GROUP BY document_id) held"
        assert one(connection, each.format("statement")) == (STATEMENTS, STATEMENTS)
        assert one(connection, each.format("node")) == (NODES, NODES)
        # one of fifty with a rejected node, a fifth not published - half of these drafts -, half locked
        rejected = "SELECT count(DISTINCT document_id) FROM node WHERE review_status_iri LIKE '%rev_rejected'"
        assert one(connection, rejected) == (1,)
        assert one(connection, "SELECT count(*) FROM publication") == (DOCUMENTS * 4 // 5,)
        assert one(connection, "SELECT count(*) FROM document WHERE frozen_at IS NULL") == (DOCUMENTS // 10,)
        locked = "SELECT count(*) FROM source WHERE rights_status = 'geschuetzt'"
        assert one(connection, locked) == (DOCUMENTS // 2,)
        # on the map as a freeze leaves them: counted, searchable, most of them with a subject
        on_the_map, uncounted, wordless = one(
            connection,
            f"SELECT count(*), count(*) FILTER (WHERE {not_counted('m')}),"  # noqa: S608 - fixed parts
            f" count(*) FILTER (WHERE {no_words('m')}) FROM mapped_document m",
        )
        assert (on_the_map, uncounted, wordless) == (DOCUMENTS * 4 // 5, 0, 0)
        subjects = "SELECT count(*), count(subject_key), count(DISTINCT subject_key) FROM specification_facet"
        told, known, different = one(connection, subjects)
        assert told > known > told / 2 and different > 4
        largest, of_all = one(
            connection,
            "SELECT max(n), sum(n) FROM (SELECT count(*) AS n FROM document GROUP BY regions) held",
        )
        assert largest > 2 * of_all / 16, "some countries have far more than others"
        # the words asked for are there, or not
        often, never = (
            one(connection, "SELECT count(*) FROM statement WHERE strpos(verbatim, %s) > 0", word)[0]
            for word in (made.frequent, made.unknown)
        )
        assert often > DOCUMENTS * STATEMENTS / 20
        assert never == 0


@pytest.mark.anyio
async def test_two_runs_of_a_seed_write_the_same(database_url: str) -> None:
    said = "SELECT md5(string_agg(verbatim, '' ORDER BY id)) FROM statement"
    seen = []
    for seed in (7, 7, 8):
        async with (
            await psycopg.AsyncConnection.connect(database_url) as connection,
            connection.transaction(force_rollback=True),
        ):
            await fill(connection, 2 * STATEMENTS, seed)
            seen.append(await (await connection.execute(said)).fetchone())

    assert seen[0] == seen[1] != seen[2]


SMALL = ["--statements", str(DOCUMENTS * STATEMENTS), "--searches", "8"]


@pytest.fixture
def named(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The name of the database DATABASE_URL leads to."""
    with without_settings_variables(), kept_logging():
        monkeypatch.setenv("DATABASE_URL", database_url)
        yield str(conninfo_to_dict(database_url)["dbname"])


def test_the_measure_prints_each_query_with_one_and_eight_connections(
    named: str, capsys: pytest.CaptureFixture[str]
) -> None:
    done = main([named, *SMALL])

    printed = capsys.readouterr()
    assert done == 0, printed.err
    rows = re.findall(r"^(.+?) {2,}(\d+) +(\d+) +([\d.]+) +([\d.]+)$", printed.out, re.MULTILINE)
    assert [(name, connections) for name, connections, *_ in rows] == [
        (query.name, connections) for query in QUERIES for connections in ("1", "8")
    ]
    for name, _, times, p50, p95 in rows:
        assert times == "8" and 0 < float(p50) <= float(p95), name
    assert re.search(r"section_words: [\d,]+ rows, \d+ MB", printed.out)
    # of 32 documents on the map 60 sections, but for those under the rejected node, whatever the word
    assert "a search reads 1910 sections, whatever the word" in printed.out
    assert "drop this database" in printed.err


def test_a_search_that_reads_by_the_word_ends_the_measure(
    named: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A query that looks only into documents known to hold the word answers the same, and tells by its
    time."""
    by_the_word = wording_search._FOUND.replace(
        "WHERE s.document_id = p.id OFFSET 0",
        "WHERE s.document_id = p.id AND (SELECT count(*) FROM section_words h"
        " WHERE h.document_id = p.id AND h.words @@ %(query)s::tsquery) > 0 OFFSET 0",
    )
    assert by_the_word != wording_search._FOUND
    monkeypatch.setattr(wording_search, "_FOUND", by_the_word)

    done = main([named, *SMALL])

    printed = capsys.readouterr()
    assert done == 1
    assert "the search reads more or fewer sections by the word" in printed.err


FILLED = {
    "an account": "INSERT INTO account (id, name) VALUES (gen_random_uuid(), 'konto')",
    "a register alone": """WITH made AS (INSERT INTO entity (id, kind) VALUES (gen_random_uuid(), 'source')
        RETURNING id)
        INSERT INTO source (id, title, provenance) SELECT id, 'Eintrag', 'redaktion' FROM made""",
}


@pytest.mark.parametrize("filled", FILLED.values(), ids=FILLED)
def test_a_database_that_holds_something_is_refused(
    named: str, database_url: str, filled: LiteralString
) -> None:
    counted = "SELECT count(*) FROM entity"
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(filled)
        before = one(connection, counted)

        assert main([named, *SMALL]) == 1
        assert main(["another", *SMALL]) == 1

        assert one(connection, counted) == before


@pytest.mark.parametrize("amiss", [["--statements", "10"], ["--statements", "612", "--searches", "0"]])
def test_a_call_amiss_ends_with_two(amiss: list[str]) -> None:
    with pytest.raises(SystemExit) as ended:
        measure_map.main(["measure", *amiss])

    assert ended.value.code == 2
