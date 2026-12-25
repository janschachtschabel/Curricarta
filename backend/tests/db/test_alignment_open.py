"""The cases left open for the model (app/db/alignment_open.py; plan M3c C4). Every entry is invented."""

import psycopg
import pytest

from app.db.alignment_open import note_asked, open_cases, was_answered
from app.db.decompose_notes import Asker
from app.domain.alignment import source_hash
from tests.db.concept_rows import add_concept
from tests.pipeline.n1_link_support import sync
from tests.pipeline.test_run import setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures

ASKER = Asker("modell", "n2/1", 1000)


async def test_what_was_asked_under_another_label_is_not_noted(
    setup: tuple[object, psycopg.AsyncConnection], sync: psycopg.Connection
) -> None:
    db = setup[1]
    concept = add_concept(sync, None, "Folge")
    sync.execute(
        "INSERT INTO alignment_lookup (source_id, system, source_hash, release_id, outcome)"
        " VALUES (%s, 'wikidata', %s, gen_random_uuid(), 'open')",
        (concept, source_hash("Folge", "")),
    )
    [case] = await open_cases(db, "wikidata", ASKER)
    renamed = source_hash("Reihe", "")
    sync.execute("UPDATE concept SET pref_label = 'Reihe', label_key = 'reihe' WHERE id = %s", (concept,))
    sync.execute("UPDATE alignment_lookup SET source_hash = %s", (renamed,))

    await note_asked(db, "wikidata", ASKER, [case.source])
    assert not await was_answered(db, ASKER)

    [now] = await open_cases(db, "wikidata", ASKER)
    await note_asked(db, "wikidata", ASKER, [now.source])
    assert await was_answered(db, ASKER)
    assert await open_cases(db, "wikidata", ASKER) == []
