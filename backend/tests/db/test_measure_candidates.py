"""The measure of the candidate search (app/db/measure_candidates.py; plan M3b I1): its invented words, what
it writes, and what it prints. That it leaves a database in use alone: test_measuring_commands.py of
tests/quality."""

import re
from collections.abc import Iterator
from typing import get_args

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from app.db import measure_index
from app.db.candidates import Variant, candidates_for
from app.db.measure_candidates import BATCH, main, percentile
from app.db.measure_data import Target, fill
from app.db.measure_index import nearest, offered_by
from app.db.measure_words import KINDS, invented
from app.domain.concepts import label_key
from app.embedding.base import EMBEDDERS
from tests.support import kept_logging, without_settings_variables

VERSIONS = {name: known.version for name, known in EMBEDDERS.items()}


def test_two_runs_of_a_seed_have_the_same_words() -> None:
    assert invented(400, 600, 20, 7) == invented(400, 600, 20, 7)
    assert invented(400, 600, 20, 7) != invented(400, 600, 20, 8)


def test_no_two_concepts_have_one_label() -> None:
    made = invented(3000, 1200, 1, 1)

    assert len({label_key(label.text) for label in made.concepts}) == len(made.others) == 3000
    # nor two proposals of one document, while several documents propose the same
    proposed = [[label_key(label.text) for label, _ in each] for each in made.proposals]
    assert [len(set(each)) for each in proposed] == [500, 500, 200]
    assert set(proposed[0]) & set(proposed[1])


def test_words_end_by_accident_as_others_read() -> None:
    words = [word.lower() for word in invented(50_000, 0, 1, 1).words]
    short = {word for word in words if len(word) >= 4}

    # none of them is a compound: these are the words the compounds are made of
    accidents = [word for word in words if any(word[start:] in short for start in range(1, len(word) - 3))]

    assert len(accidents) > len(words) / 10


def test_the_texts_are_as_long_as_objects_and_as_statements() -> None:
    made = invented(400, 0, 50, 1)

    lengths = {kind: [len(asked.text.text.split()) for asked in made.asked[kind]] for kind in KINDS}
    assert max(lengths["short"]) <= 9
    assert (min(lengths["30"]), min(lengths["100"])) >= (30, 100)
    assert max(lengths["30"]) < 40 and max(lengths["100"]) < 110


def test_a_text_says_its_concept_as_the_end_of_a_compound() -> None:
    made = invented(400, 0, 50, 1)

    for asked in [each for kind in KINDS for each in made.asked[kind]]:
        label = made.concepts[asked.concept]
        assert re.search(rf"\w{label.text.lower()}\b", asked.text.text)
        assert set(label.words) <= set(asked.text.words)


def test_a_percentile_is_one_of_the_times() -> None:
    times = [float(time) for time in range(20, 0, -1)]

    assert (percentile(times, 0.5), percentile(times, 0.95), percentile([3.0], 0.95)) == (10.0, 19.0, 3.0)


@pytest.mark.pg
@pytest.mark.anyio
@pytest.mark.usefixtures("preloaded_vocabulary")
class TestFilled:
    async def test_what_is_written_is_searched_by_words_and_by_both_models(self, database_url: str) -> None:
        async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as connection:
            filled = await fill(connection, invented(300, 700, 4, 1), 1500, 1)
            asked = [text for kind in KINDS for text in filled.asked[kind]]
            cursor = await connection.execute(
                "SELECT model, count(*) FILTER (WHERE document_id IS NULL),"
                " count(*) FILTER (WHERE document_id = %s), count(*) FROM embedding GROUP BY model"
                " ORDER BY model", (filled.document_id,),
            )  # fmt: skip
            kept = await cursor.fetchall()
            found = await candidates_for(
                connection, [text.sought for text in asked], document_id=filled.document_id,
                versions=VERSIONS, variant="text_m2v_moz",
            )  # fmt: skip

        assert kept == [(model, 300, 12, 300 + 12 + 700 + 1500) for model in ("m2v", "moz")]
        for text, candidates in zip(asked, found, strict=True):
            ranks = {each.concept_id: each.ranks for each in candidates}
            if len(text.sought.text.split()) < 30:  # a long text speaks of many
                assert set(ranks[text.concept_id]) == {"text", "m2v", "moz"}

    async def test_other_documents_propose_concepts_the_word_indexes_hold(self, database_url: str) -> None:
        async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as connection:
            filled = await fill(connection, invented(300, 700, 1, 1), 0, 1)
            cursor = await connection.execute(
                "SELECT count(*), count(DISTINCT home_document_id), count(*) FILTER (WHERE EXISTS ("
                "SELECT FROM concept_label WHERE concept_id = c.id)), bool_or(home_document_id = %s)"
                " FROM concept c WHERE home_document_id IS NOT NULL", (filled.document_id,),
            )  # fmt: skip
            assert await cursor.fetchall() == [(700, 2, 350, False)]

    async def test_the_channels_put_together_offer_what_the_search_does(self, database_url: str) -> None:
        async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as connection:
            filled = await fill(connection, invented(600, 300, 5, 1), 100, 1)
            texts: list[Target] = [text for kind in KINDS for text in filled.asked[kind]]
            sought = [text.sought for text in texts]
            found = await candidates_for(
                connection, sought, document_id=filled.document_id, versions=VERSIONS, variant="text_m2v_moz"
            )
            for each, candidates in zip(sought, found, strict=True):
                cursor = await connection.execute(
                    "SELECT vector::text FROM embedding WHERE subject_id = %s AND model = 'm2v'",
                    (each.subject_id,),
                )
                ((vector,),) = await cursor.fetchall()
                by_vector = await nearest(connection, vector)

                together = await offered_by(connection, filled.document_id, each, by_vector)
                without = await offered_by(connection, filled.document_id, each, [])

                assert together == [candidate.concept_id for candidate in candidates]
                assert without != together


SMALL = ["--concepts", "300", "--others", "100", "--searches", "10", "--hnsw"]


@pytest.fixture
def named(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The name of the database DATABASE_URL leads to."""
    with without_settings_variables(), kept_logging():
        monkeypatch.setenv("DATABASE_URL", database_url)
        yield str(conninfo_to_dict(database_url)["dbname"])


@pytest.mark.pg
@pytest.mark.usefixtures("preloaded_vocabulary")
def test_the_measure_prints_its_times_with_the_number_of_searches(
    named: str, capsys: pytest.CaptureFixture[str]
) -> None:
    done = main([named, *SMALL])

    printed = capsys.readouterr()
    assert done == 0, printed.err
    rows = [line.split() for line in printed.out.splitlines()]
    timed = {tuple(row[:3]): row[3:] for row in rows if row and row[0] in get_args(Variant)}
    sizes = {("1", "short"), ("1", "30"), ("1", "100"), (str(BATCH), "short"), (str(BATCH), "mixed")}
    assert set(timed) == {(name, *size) for name in get_args(Variant) for size in sizes}
    for (_, texts, _), (searches, p50, p95, found) in timed.items():
        assert searches == ("10" if texts == "1" else "2")
        assert 0 < float(p50) <= float(p95)
        assert re.fullmatch(r"\d+/(10|20)", found)
    assert "other documents' proposals: 600, vectors of their texts a model: 100" in printed.out
    # so few concepts that the walk through the index misses hardly any
    kept = re.search(
        r"first 40: ([\d.]+), of the 200 .*: ([\d.]+), of the 40 .*: ([\d.]+) \(10 s", printed.out
    )
    assert kept is not None
    assert all(0.9 <= float(share) <= 1 for share in kept.groups())
    assert "drop this database" in printed.err


@pytest.mark.pg
@pytest.mark.usefixtures("preloaded_vocabulary")
def test_an_index_that_fails_loses_no_times(
    named: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        measure_index, "_INDEX", "CREATE INDEX measure_hnsw ON embedding USING hnsw (nothing)"
    )

    done = main([named, *SMALL])

    printed = capsys.readouterr()
    assert done == 1
    assert printed.out.count("text_m2v_moz ") == 5
    assert "the index was not built: UndefinedColumn" in printed.err
