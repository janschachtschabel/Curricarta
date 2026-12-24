"""The measure of the candidate search (app/db/measure_candidates.py; plan M3b I1): its invented words, what
it writes, and what it prints. That it leaves a database in use alone: test_measuring_commands.py of
tests/quality."""

import re
from typing import get_args

import psycopg
import pytest

from app.db.candidates import Variant, candidates_for
from app.db.measure_candidates import BATCH, main, percentile
from app.db.measure_data import fill
from app.db.measure_words import invented
from app.domain.concepts import label_key
from app.embedding.base import EMBEDDERS
from tests.support import kept_logging, without_settings_variables

VERSIONS = {name: known.version for name, known in EMBEDDERS.items()}


def test_two_runs_of_a_seed_have_the_same_words() -> None:
    assert invented(400, 20, 7) == invented(400, 20, 7)
    assert invented(400, 20, 7) != invented(400, 20, 8)


def test_no_two_concepts_have_one_label() -> None:
    made = invented(3000, 1, 1)

    assert len({label_key(label.text) for label in made.concepts}) == 3000
    assert len(made.others) == 3000


def test_words_end_by_accident_as_others_read() -> None:
    words = [word.lower() for word in invented(50_000, 1, 1).words]
    short = {word for word in words if len(word) >= 4}

    # none of them is a compound: these are the words the compounds are made of
    accidents = [word for word in words if any(word[start:] in short for start in range(1, len(word) - 3))]

    assert len(accidents) > len(words) / 10


def test_a_text_says_its_concept_as_the_end_of_a_compound() -> None:
    made = invented(400, 50, 1)

    for asked in made.asked:
        label = made.concepts[asked.concept]
        assert re.search(rf"\w{label.text.lower()}\b", asked.text.text)
        assert set(label.words) <= set(asked.text.words)


def test_a_percentile_is_one_of_the_times() -> None:
    times = [float(time) for time in range(20, 0, -1)]

    assert (percentile(times, 0.5), percentile(times, 0.95), percentile([3.0], 0.95)) == (10.0, 19.0, 3.0)


@pytest.mark.pg
@pytest.mark.anyio
@pytest.mark.usefixtures("preloaded_vocabulary")
async def test_what_is_written_is_searched_by_words_and_by_both_models(database_url: str) -> None:
    words = invented(300, 4, 1)
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as connection:
        filled = await fill(connection, words, 1500, 1)
        cursor = await connection.execute(
            "SELECT model, count(*) FILTER (WHERE document_id IS NULL),"
            " count(*) FILTER (WHERE document_id = %s), count(DISTINCT document_id)"
            " FROM embedding GROUP BY model ORDER BY model", (filled.document_id,),
        )  # fmt: skip
        kept = await cursor.fetchall()
        found = await candidates_for(
            connection, filled.sought, document_id=filled.document_id, versions=VERSIONS,
            variant="text_m2v_moz",
        )  # fmt: skip

    # 1,500 vectors of others are of two documents
    assert kept == [("m2v", 300, 4, 3), ("moz", 300, 4, 3)]
    for asked, candidates in zip(words.asked, found, strict=True):
        ranks = {each.concept_id: each.ranks for each in candidates}
        assert set(ranks[filled.concepts[asked.concept]]) == {"text", "m2v", "moz"}


@pytest.mark.pg
@pytest.mark.usefixtures("preloaded_vocabulary")
def test_the_measure_prints_its_times_with_the_number_of_searches(
    database_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with without_settings_variables(), kept_logging():
        monkeypatch.setenv("DATABASE_URL", database_url)
        done = main(["--concepts", "300", "--others", "100", "--searches", "10", "--hnsw"])

    printed = capsys.readouterr()
    assert done == 0, printed.err
    rows = [line.split() for line in printed.out.splitlines()]
    timed = {(row[0], row[1]): row[2:] for row in rows if row and row[0] in get_args(Variant)}
    assert set(timed) == {(name, texts) for name in get_args(Variant) for texts in ("1", str(BATCH))}
    for (_, texts), (searches, p50, p95, *rest) in timed.items():
        assert searches == ("10" if texts == "1" else "2")
        assert 0 < float(p50) <= float(p95)
        assert re.fullmatch(r"\d+/10", rest[0]) if texts == "1" else not rest
    # so few concepts that the walk through the index misses none
    assert re.search(r"recall at 40: 1\.000 \(10 searches\)", printed.out)
    assert "drop this database" in printed.err
