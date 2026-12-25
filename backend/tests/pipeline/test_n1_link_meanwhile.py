"""interpret.link where the document or a concept changes while the model answers (plan M3b E5): nothing is
written to a text that changed, nor proposed for it, and what editors decided holds."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db.concepts import lock_concepts
from app.db.decompositions import NewDecomposition, replace_decompositions
from app.db.freezing import freeze
from app.db.interpretation_review import set_link
from app.db.nodes import lock_tree
from app.db.runs import RunStart, start_run
from app.pipeline import n1_link_batches
from tests.db.concept_rows import add_concept, merge
from tests.db.test_editing import extracted
from tests.db.test_freeze import BASE, ready
from tests.pipeline.n1_link_support import (
    MEASURE,
    Chooser,
    a_plan_of,
    asked_in,
    choice,
    concepts_of,
    first_candidate,
    holder_of,
    labels_linked,
    linked,
    links_of,
    meanwhile,
    new_label,
    sync,
)
from tests.pipeline.n1_support import n1_context, n1_runs, unformed
from tests.pipeline.test_run import CV, a_document, rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures


@pytest.mark.parametrize("what", ["title", "decomposition", "rejected"])
async def test_a_text_changed_while_the_model_answers_is_not_linked_and_nothing_proposed_for_it(
    setup: Any, tmp_path: Path, database_url: str, what: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, *([] if what == "title" else ["Strom"]), titles=["Licht", "Strom"])
    change = {
        "title": "UPDATE node SET original_title = 'Kraft' WHERE original_title = 'Strom'",
        "decomposition": "DELETE FROM decomposition",
        "rejected": "UPDATE node SET review_status_iri = %(rejected)s WHERE original_title = 'Strom'",
    }[what]
    answer = meanwhile(Chooser(), lambda: connection.execute(change, {"rejected": CV + "rev_rejected"}))

    assert await linked(connection, document, n1_context(pool, tmp_path, answer, database_url)) == "done"

    said = await links_of(connection, document)
    [(_, result)] = await n1_runs(connection, document)
    if what == "title":
        assert (len(said), result["reasons"]) == (1, {"changed": 1})
        assert await concepts_of(connection, document.id) == ["Licht"]
    else:  # the other that says the same is linked
        assert [link.holder.kind for link in said].count("node") == (2 if what == "decomposition" else 1)
        assert await concepts_of(connection, document.id) == ["Licht", "Strom"]


async def test_a_holder_linked_by_hand_while_the_model_answers_stays_as_it_was_decided(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom")
    holder, other = await holder_of(connection, document, "Strom"), add_concept(sync, None, "Kraft")
    answer = meanwhile(Chooser(), lambda: set_link(connection, document.id, holder, other, replaces=None))

    assert await linked(connection, document, n1_context(pool, tmp_path, answer, database_url)) == "done"

    [link] = await links_of(connection, document)
    assert (link.concept_id, link.origin) == (other, CV + "orig_human")
    assert await concepts_of(connection, document.id) == []


@pytest.mark.parametrize("what", ["merged", "rejected", "gone"])
async def test_a_candidate_decided_on_while_the_model_answers_leads_where_it_leads_by_then(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, what: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom im Netz")
    own, other = add_concept(sync, document.id, "Strom"), add_concept(sync, None, "Elektrizität")

    async def decide() -> None:
        if what == "merged":
            merge(sync, own, other, uuid4())
        elif what == "gone":
            sync.execute("DELETE FROM concept WHERE id = %s", (own,))
        else:
            sync.execute(
                "UPDATE concept SET review_status_iri = %s WHERE id = %s", (CV + "rev_rejected", own)
            )

    model = Chooser(first_candidate)
    answer = meanwhile(model, decide)
    assert await linked(connection, document, n1_context(pool, tmp_path, answer, database_url)) == "done"

    found = [link.concept_id for link in await links_of(connection, document)]
    assert found == ([other] if what == "merged" else [])
    [(_, result)] = await n1_runs(connection, document)
    # one gone was decided on by nobody: the text is asked again
    assert len(result["empty"]) == (1 if what == "rejected" else 0)
    assert result["reasons"] == ({"candidate_gone": 1} if what == "gone" else {})


async def test_a_label_known_by_now_is_not_proposed_again(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, "Strom")
    made: list[Any] = []

    async def confirmed() -> None:
        made.append(add_concept(sync, None, "Strom"))

    answer = meanwhile(Chooser(), confirmed)
    assert await linked(connection, document, n1_context(pool, tmp_path, answer, database_url)) == "done"

    assert [link.concept_id for link in await links_of(connection, document)] == made
    assert await concepts_of(connection, document.id) == []


@pytest.mark.parametrize("what", ["the tree", "the concepts"])
async def test_an_answer_waits_for_an_editor_at_work_and_sees_what_they_did(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, what: str
) -> None:
    pool, connection = setup
    document = await a_plan_of(connection, titles=["Strom im Netz"])
    own, asked = add_concept(sync, document.id, "Strom"), asyncio.Event()
    model = Chooser(new_label if what == "the tree" else first_candidate)

    async with await psycopg.AsyncConnection.connect(database_url) as editor:

        async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            if what == "the tree":
                await lock_tree(editor, document.id)
                await editor.execute(
                    "UPDATE node SET original_title = 'Kraft' WHERE original_title <> 'Elektrik'"
                )
            else:
                await lock_concepts(editor)
                await editor.execute(
                    "UPDATE concept SET review_status_iri = %s WHERE id = %s", (CV + "rev_rejected", own)
                )
            asked.set()
            return model(messages, info)

        context = n1_context(pool, tmp_path, answer, database_url)
        running = asyncio.create_task(linked(connection, document, context))
        await asyncio.wait_for(asked.wait(), 20)
        for _ in range(200):
            waiting = await rows(
                editor,
                "SELECT pid FROM pg_stat_activity"
                " WHERE datname = current_database() AND wait_event_type = 'Lock'",
            )
            if waiting or running.done():
                break
            await editor.execute("SELECT pg_stat_clear_snapshot()")
            await asyncio.sleep(0.05)
        assert waiting, "nothing waited for the editor"
        await editor.commit()

    assert await asyncio.wait_for(running, 20) == "done"
    assert await links_of(connection, document) == []
    assert await concepts_of(connection, document.id) == ["Strom"]  # none for a text that changed


async def test_a_text_an_earlier_batch_named_is_not_paid_for(
    setup: Any, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    monkeypatch.setattr(n1_link_batches, "ENTRIES_PER_REQUEST", 1)
    document = await a_plan_of(connection, "Strom im Netz", "Licht")
    model = Chooser(lambda entry: choice(entry, newLabel="Licht"))

    assert await linked(connection, document, n1_context(pool, tmp_path, model, database_url)) == "done"

    assert model.texts == [["Strom im Netz"]]
    assert await labels_linked(connection, document) == {"Strom im Netz": ["Licht"], "Licht": ["Licht"]}
    [(_, result)] = await n1_runs(connection, document)
    assert (result["asked"], result["counts"]["known"], result["counts"]["linked"]) == (1, 1, 1)


async def test_a_text_an_editor_settled_since_is_not_paid_for(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool, connection = setup
    monkeypatch.setattr(n1_link_batches, "ENTRIES_PER_REQUEST", 1)
    document = await a_plan_of(connection, "Strom", "Licht")
    holder, force = await holder_of(connection, document, "Licht"), add_concept(sync, None, "Kraft")
    model = Chooser()
    answer = meanwhile(model, lambda: set_link(connection, document.id, holder, force, replaces=None))

    assert await linked(connection, document, n1_context(pool, tmp_path, answer, database_url)) == "done"

    assert model.texts == [["Strom"]]
    [(_, result)] = await n1_runs(connection, document)
    assert (result["asked"], result["reasons"]) == (1, {"changed": 1})


async def halved(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, settled: dict[str, list[str]]
) -> tuple[list[list[str]], dict[str, Any]]:
    """The requests about four texts, each once, and the run's result: the model fails on a request about
    the first text of ``settled``, and an editor settles the texts named with it meanwhile."""
    pool, connection = setup
    document = await a_plan_of(connection, "Strom", "Licht", "Kraft", "Masse")
    other, requests, model = add_concept(sync, None, "Energie"), list[list[str]](), Chooser()

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        texts = [entry.text for entry in asked_in(messages)]
        again = texts in requests  # a request out of form is repeated by itself before it is halved
        if not again:
            requests.append(texts)
        if len(texts) == 1 or texts[0] not in settled:
            return model(messages, info)
        for text in [] if again else settled[texts[0]]:
            holder = await holder_of(connection, document, text)
            await set_link(connection, document.id, holder, other, replaces=None)
        return unformed(info)

    assert await linked(connection, document, n1_context(pool, tmp_path, answer, database_url)) == "done"
    [(_, result)] = await n1_runs(connection, document)
    return requests, result


async def test_a_half_settled_meanwhile_is_not_paid_for(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    requests, _ = await halved(setup, sync, tmp_path, database_url, {"Strom": ["Strom", "Licht"]})

    assert requests == [["Strom", "Licht", "Kraft", "Masse"], ["Kraft", "Masse"]]


async def test_with_both_halves_settled_meanwhile_nothing_more_is_asked(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    every = ["Strom", "Licht", "Kraft", "Masse"]
    requests, result = await halved(setup, sync, tmp_path, database_url, {"Strom": every})

    assert requests == [every]
    assert (result["asked"], result["made"], result["reasons"]) == (0, 0, {"changed": 4})


async def test_what_was_spared_in_a_half_is_counted_once(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    settled = {"Strom": ["Strom"], "Kraft": ["Kraft"]}  # one in a half, one in a half of the other
    requests, result = await halved(setup, sync, tmp_path, database_url, settled)

    assert requests == [["Strom", "Licht", "Kraft", "Masse"], ["Licht"], ["Kraft", "Masse"], ["Masse"]]
    assert (result["asked"], result["counts"]["linked"], result["reasons"]) == (2, 2, {"changed": 2})


@pytest.mark.parametrize("when", ["before", "while the model answers"])
async def test_a_document_frozen_is_linked_all_the_same(
    setup: Any, tmp_path: Path, database_url: str, when: str
) -> None:
    pool, connection = setup
    document = await a_document(connection)
    await ready(connection, document)
    await extracted(connection, document)
    await connection.execute("DELETE FROM extraction_run WHERE stage_iri = %s", (CV + "stage_N1",))
    [(target, hashed)] = await rows(
        connection, "SELECT id, text_hash FROM statement WHERE document_id = %s AND verbatim = %s",
        document.id, "Sie messen.",
    )  # fmt: skip
    run = await start_run(connection, RunStart(document.id, None, None, "N1", None, None, None, None))
    made = NewDecomposition("messen", "Strom", operator_iri=MEASURE)
    assert await replace_decompositions(connection, document.id, run, target, hashed, [made]) == 1

    async def frozen() -> None:
        await freeze(connection, document.id, BASE, accept_violations=False)

    model = Chooser()
    if when == "before":
        await frozen()
    answer = model if when == "before" else meanwhile(model, frozen)
    assert await linked(connection, document, n1_context(pool, tmp_path, answer, database_url)) == "done"

    assert (await labels_linked(connection, document))["Strom"] == ["Strom"]
    assert len(await links_of(connection, document, "expresses")) == 1
