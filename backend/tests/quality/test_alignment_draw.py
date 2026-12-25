"""The sample of competencies the search in ESCO left open or found nothing for, as the report on the
alignments draws it (app/quality/alignment_draw.py; plan M3c G2). Every entry is invented."""

import json
import uuid
from collections.abc import Sequence

import psycopg
import pytest

from app.db.alignment_lookup import SOURCE_HASH
from app.db.alignment_source import SOURCES
from app.quality.alignment_draw import Draw, draw
from app.quality.alignment_report import main
from tests.db.alignment_rows import add_alignment
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.l1 import CV
from tests.db.occupation_rows import an_occupation
from tests.db.test_authority_search import iri
from tests.quality.test_alignment_report import connection, sync
from tests.quality.test_retrieval_report import written
from tests.support import kept_logging, without_settings_variables

pytestmark = pytest.mark.pg
__all__ = ["connection", "sync"]  # the fixtures, shared


def looked_up(sync: psycopg.Connection, source: uuid.UUID, outcome: str, system: str = "esco") -> None:
    sync.execute(
        "INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"  # noqa: S608
        f" SELECT c.id, %s, {SOURCE_HASH}, %s, %s FROM {SOURCES} c WHERE c.id = %s",
        (system, uuid.uuid4(), outcome, source),
    )


def competencies(sync: psycopg.Connection, outcomes: Sequence[str]) -> list[uuid.UUID]:
    """One for each outcome of its look-up in ESCO."""
    made = [
        add_competency(sync, None, add_concept(sync, None, f"Geheimbegriff {n}"), pref_label=f"Geheimes {n}")
        for n, _ in enumerate(outcomes)
    ]
    for source, outcome in zip(made, outcomes, strict=True):
        looked_up(sync, source, outcome)
    return made


@pytest.mark.anyio
async def test_it_is_drawn_from_the_open_and_those_without_alone(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    outcomes = ["open", "linked", "none", "open", "none"]
    left_open, waiting, without, linked, merged = competencies(sync, outcomes)
    add_alignment(sync, waiting, system="esco", target_iri=iri(1))
    add_alignment(sync, linked, system="esco", target_iri=iri(2), review_status_iri=CV + "rev_confirmed")
    merge(sync, merged, linked)
    content = add_concept(sync, None, "Inhalt")
    looked_up(sync, content, "none", "wikidata")  # another system's
    add_competency(sync, None, content, pref_label="Nie nachgeschlagen")
    looked_up(sync, await an_occupation(connection), "none")  # the search is for skills

    made = await draw(connection, 2000, "a-seed")

    assert (made.seed, made.open, made.without) == ("a-seed", 2, 1)
    assert set(made.concepts) == {left_open, waiting, without} and len(made.concepts) == 3


@pytest.mark.anyio
async def test_the_seed_alone_says_which(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    competencies(sync, ["open", "none"] * 10)

    first = await draw(connection, 5, "a-seed")

    assert first == await draw(connection, 5, "a-seed")
    assert first.concepts != (await draw(connection, 5, "another")).concepts
    # more are the same and others: a sample too small is enlarged, not replaced
    assert (await draw(connection, 8, "a-seed")).concepts[:5] == first.concepts
    assert list(first.concepts) != sorted(first.concepts)


@pytest.mark.anyio
async def test_nothing_to_draw_from_is_an_empty_sample(connection: psycopg.AsyncConnection) -> None:
    assert await draw(connection, 5, "a-seed") == Draw("a-seed", open=0, without=0, concepts=())


def test_the_command_prints_ids_and_no_wording(
    sync: psycopg.Connection, database_url: str, monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:  # fmt: skip
    made = {str(each) for each in competencies(sync, ["open", "none", "none"])}
    before = written(sync)
    told = []
    with without_settings_variables(), kept_logging():
        monkeypatch.setenv("DATABASE_URL", database_url)
        for asked in (["--seed", "a-seed"], [], []):
            assert main(["--sample", "2", *asked]) == 0
            told.append(capsysbinary.readouterr())

    given, chance, again = (json.loads(each.out) for each in told)
    assert set(given) == {"seed", "frame", "concepts"}
    assert (given["seed"], given["frame"]) == ("a-seed", {"open": 1, "without": 2})
    assert len(set(given["concepts"])) == 2 and set(given["concepts"]) <= made
    # no seed given: one by chance, told, so that the same can be drawn again
    assert chance["seed"] != again["seed"]
    assert written(sync) == before
    assert not any(b"Geheim" in stream for each in told for stream in (each.out, each.err))


@pytest.mark.parametrize(
    "amiss",
    [["--sample", "0"], ["--sample", "2001"], ["--sample", "x"], ["--seed", "a-seed"],
     ["--sample", "2", "--seed", "mit Wort"], ["--sample", "2", "--seed", "x" * 61]],
    ids=lambda amiss: "_".join(amiss),
)  # fmt: skip
def test_a_call_amiss_is_refused(amiss: list[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        main(amiss)

    assert refused.value.code == 2
