"""The candidates interpret.link offers the model (plan M3b E5): by the words alone without embeddings, and
nothing of another document."""

from pathlib import Path
from typing import Any

import psycopg
import pytest

from app.db.candidates import Candidate
from app.domain.interpretation import link_confidence
from app.embedding.base import MOZ
from tests.db.concept_rows import add_concept
from tests.db.l1 import add_conversion, add_document
from tests.db.test_candidates import embed
from tests.pipeline.n1_link_support import (
    Chooser,
    a_plan_of,
    choice,
    first_candidate,
    holder_of,
    linked,
    links_of,
    sync,
)
from tests.pipeline.n1_support import n1_context
from tests.pipeline.test_run import setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures


@pytest.mark.parametrize("models", ["", "moz"])
async def test_the_words_give_the_candidates_and_with_the_model_its_vectors_too(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, models: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "die Stromstärke im Haushalt")
    by_words, by_vector = add_concept(sync, None, "Stromstärke"), add_concept(sync, None, "Ampere")
    subject = (await holder_of(connection, document, "die Stromstärke im Haushalt")).id
    version = MOZ.version
    embed(sync, subject, document.id, "die Stromstärke im Haushalt", (1.0, 0.0), version=version)
    embed(sync, by_vector, None, "Ampere", (1.0, 0.0), version=version)
    embed(sync, by_words, None, "Stromstärke", (0.9, 0.1), version=version)
    model = Chooser(lambda entry: choice(entry, candidate=entry.candidates.index("Stromstärke") + 1))

    context = n1_context(pool, tmp_path, model, database_url, embedding_models=models)
    assert await linked(connection, document, context) == "done"

    assert set(model.asked[0][0].candidates) == ({"Stromstärke", "Ampere"} if models else {"Stromstärke"})


@pytest.mark.parametrize(
    ("ranks", "sure"),
    [
        ({"text": 1, "moz": 1}, (1, 2)), ({"text": 1, "moz": 2}, (1, 1)), ({"text": 4, "moz": 1}, (1, 1)),
        ({"moz": 5}, (5, 1)),
    ],
)  # fmt: skip
async def test_a_link_is_as_sure_as_the_words_and_the_vectors_agree(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch,
    ranks: dict[str, int], sure: tuple[int, int],
) -> None:  # fmt: skip
    pool, connection = setup
    document = await a_plan_of(connection, "Strom im Netz")
    concept = add_concept(sync, None, "Strom")

    async def found(*_: Any, **__: Any) -> list[list[Candidate]]:
        return [[Candidate(concept, "Strom", None, ranks, 0.1)]]

    monkeypatch.setattr("app.pipeline.n1_link_batches.candidates_for", found)
    context = n1_context(pool, tmp_path, Chooser(first_candidate), database_url)
    assert await linked(connection, document, context) == "done"

    [link] = await links_of(connection, document)
    assert link.confidence == link_confidence(*sure)


async def test_nothing_of_another_document_reaches_the_question(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "die Stromstärke im Haushalt")
    stranger = add_document(sync, add_conversion(sync, b"\x05" * 32))
    add_concept(sync, stranger, "Stromstärke im Haushalt eines Fremden")
    general, foreign = add_concept(sync, None, "Haushalt"), add_concept(sync, stranger, "Fremdes Thema")
    sync.execute("INSERT INTO concept_broader (concept_id, broader_id) VALUES (%s, %s)", (general, foreign))
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert model.asked[0][0].candidates == ("Haushalt",)
    assert "Fremd" not in model.prompts[0] and str(general) not in model.prompts[0]


async def test_an_entry_is_offered_forty_candidates(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom im Netz")
    for number in range(42):
        add_concept(sync, None, f"Strom {number}")
    model = Chooser()

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert len(model.asked[0][0].candidates) == 40
