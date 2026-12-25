"""align.choose beside the editors, whose decisions stand (app/db/alignment_review.py, alignment_cases.py;
plan M3c C4), and in a window too small for its questions. A model stands in (FunctionModel). Every entry is
invented."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

import psycopg
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.db.alignment_cases import close_case
from app.db.alignment_open import open_cases
from app.db.alignment_review import review_alignment
from app.db.concepts import lock_concepts
from app.db.decompose_notes import Asker
from app.jobs.context import JobContext
from app.llm.budget import RESERVE_TOKENS, count_tokens
from app.pipeline import n2_batches
from app.pipeline.n1_batches import room_beside
from app.pipeline.n2_batches import candidates_of
from app.pipeline.prompts import n2
from tests.db.alignment_rows import add_alignment
from tests.db.concept_rows import add_competency, add_concept
from tests.db.l1 import CV
from tests.db.test_authority_search import entry, load, skill
from tests.llm.test_client import llm_settings
from tests.pipeline.n1_link_support import sync
from tests.pipeline.n1_support import unformed
from tests.pipeline.n2_support import Chooser, asked_in, choice, chosen, counted, homonyms, noted, ruled
from tests.pipeline.test_n2_choose import FILM, ContextOf, context_of, db, of
from tests.pipeline.test_run import rows, setup

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["context_of", "db", "setup", "sync"]  # the fixtures

ROLE = "redaktion"
REJECTED = CV + "rev_rejected"


def close(sync: psycopg.Connection, label: str) -> None:
    sync.execute(
        "UPDATE alignment_lookup SET outcome = 'none'"
        " WHERE source_id = (SELECT id FROM concept WHERE pref_label = %s)",
        (label,),
    )


def narrow(context: JobContext, room: int) -> JobContext:
    """The context with a window that leaves about ``room`` tokens for a question."""
    assert context.llm is not None
    window = context.llm.llm_max_output_tokens + RESERVE_TOKENS + room * 11 // 10
    return replace(context, llm=llm_settings(llm_context_tokens=window))


@pytest.mark.parametrize("decision", ["closed", "rejected"])
async def test_what_an_editor_decides_while_the_model_answers_stands(
    db: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    context_of: ContextOf,
    database_url: str,
    decision: str,
) -> None:
    model = Chooser()
    [concept] = await homonyms(db, sync, context_of(model), "Folge")
    if decision == "rejected":
        proposal = add_alignment(sync, concept, target_iri=FILM)

    async def decide(person: psycopg.AsyncConnection) -> None:
        if decision == "closed":
            [(revision,)] = await rows(person, "SELECT revision FROM concept WHERE id = %s", concept)
            await close_case(person, concept, "wikidata", concept_revision=revision, role=ROLE)
        else:
            await review_alignment(
                person, proposal, "rejected", revision=1, concept=None, relation=None, role=ROLE
            )

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as person:
            await decide(person)
        return model(messages, info)

    ended, result = await chosen(db, context_of(answer))

    kind = "changed" if decision == "closed" else "candidate_gone"
    assert (ended, counted(result)) == ("done", {kind: 1})
    stands = [] if decision == "closed" else [(FILM, REJECTED)]
    assert [(row.target_iri, row.review_status) for row in await of(db, concept)] == stands
    assert await noted(db, concept) == ("none" if decision == "closed" else "open", None, None)


async def holding(
    url: str, work: Callable[[], Awaitable[Any]], decide: Callable[[psycopg.AsyncConnection], Awaitable[Any]]
) -> Any:
    """What ``work`` returns, where a person holds the concepts' lock as it comes to write, and lets go of it
    with their decision."""
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as person,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        waiting: asyncio.Future[Any] | None = None
        try:
            async with person.transaction():
                await lock_concepts(person)
                waiting = asyncio.ensure_future(work())
                for _ in range(200):
                    found = await rows(
                        watcher,
                        "SELECT pid FROM pg_stat_activity WHERE datname = current_database()"
                        " AND wait_event_type = 'Lock' AND wait_event = 'advisory'",
                    )
                    if found or waiting.done():
                        break
                    await asyncio.sleep(0.05)
                assert found and not waiting.done()
                await decide(person)
        finally:
            result = None if waiting is None else await waiting
    return result


async def test_the_writer_waits_for_a_person_and_keeps_what_they_decided(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf, database_url: str
) -> None:
    context = context_of(Chooser())
    [concept] = await homonyms(db, sync, context, "Folge")
    proposal = add_alignment(sync, concept, target_iri=FILM)

    _, result = await holding(
        database_url,
        lambda: chosen(db, context),
        lambda person: review_alignment(
            person, proposal, "rejected", revision=1, concept=None, relation=None, role=ROLE
        ),
    )

    assert counted(result) == {"candidate_gone": 1}
    assert [(row.id, row.review_status) for row in await of(db, concept)] == [(proposal, REJECTED)]


async def skilled(db: psycopg.AsyncConnection, sync: psycopg.Connection, context: JobContext) -> uuid.UUID:
    """A competency left open beside one skill alike."""
    content = add_concept(sync, None, "Reihe")
    concept = add_competency(sync, None, content, pref_label="Reihen erfinden", label_key="reihen erfinden")
    await load(db, "esco", skill(1, "erfundene Reihen ordnen"))
    await ruled(db, context)
    return concept


@pytest.mark.parametrize("judged", [None, "taken back", "confirmed", "rule"])
async def test_the_same_entry_in_another_relation_takes_the_place_of_the_model_s_own_unseen_word(
    db: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    context_of: ContextOf,
    monkeypatch: pytest.MonkeyPatch,
    judged: str | None,
) -> None:
    context = context_of(Chooser())
    concept = await skilled(db, sync, context)
    await chosen(db, context)
    [before] = await of(db, concept)
    assert before.relation == CV + "rel_closeMatch"
    if judged == "taken back":  # proposed again, but a person has seen it
        sync.execute("UPDATE alignment SET revision = 3")
    elif judged == "rule":
        sync.execute("UPDATE alignment SET origin_iri = %s, rule_id = 'n2.skill'", (CV + "orig_rule",))
    monkeypatch.setattr(n2, "PROMPT_VERSION", "n2/another")
    model = Chooser(lambda asked: choice(asked, 1, "broadMatch"))

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if judged == "confirmed":
            sync.execute(
                "UPDATE alignment SET revision = 2, reviewed_by_role = %s, review_status_iri = %s",
                (ROLE, CV + "rev_confirmed"),
            )
        return model(messages, info)

    await chosen(db, context_of(answer))

    [after] = await of(db, concept)
    assert len(model.asked) == 1
    if judged is None:
        assert (after.target_iri, after.relation) == (before.target_iri, CV + "rel_broadMatch")
        assert after.id != before.id
    else:
        assert (after.id, after.relation) == (before.id, before.relation)


async def test_a_window_too_small_for_any_case_fails_the_run_until_the_model_has_answered(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    long, _ = await homonyms(db, sync, context, "Folge", "Reihe")

    assert (await chosen(db, narrow(context, 0)))[0] == "prefix_too_long"
    assert (model.asked, await noted(db, long)) == ([], ("open", None, None))
    ended = await rows(db, "SELECT outcome, result->>'failure' FROM alignment_run WHERE model IS NOT NULL")
    assert ended == [("failed", "prefix_too_long")]

    # one alone too long for a window that holds the other
    sync.execute("UPDATE concept SET definition = %s WHERE id = %s", ("lang " * 800, long))
    small = narrow(context, 700)
    assert counted((await chosen(db, small))[1]) == {"chosen": 1, "too_long": 1}
    ended_, result = await chosen(db, small)
    assert (ended_, counted(result)) == ("done", {"too_long": 1})
    assert (model.labels, await noted(db, long)) == ([["Reihe"]], ("open", None, None))

    assert counted((await chosen(db, context))[1]) == {"chosen": 1}


async def test_a_question_too_long_has_fewer_candidates(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    model = Chooser()
    context = context_of(model)
    add_concept(sync, None, "Folge")
    await load(db, "wikidata", *(entry(f"Q9{n:08}", f"Folge (Titel {n:02})") for n in range(50)))
    await ruled(db, context)
    small = narrow(context, 400)

    assert counted((await chosen(db, small))[1]) == {"chosen": 1}

    [[asked]] = model.asked
    assert asked.candidates == tuple(f"Folge (Titel {n:02})" for n in range(20))
    assert small.llm is not None
    assert count_tokens(model.prompts[0]) <= room_beside("", small.llm)


async def test_a_question_too_long_offers_fewer_candidates(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    # forty introductions a case are what makes it long: without them the window held them all
    model = Chooser()
    context = context_of(model)
    labels = ("Folge", "Reihe")
    items = {f"Q9{n:08}": f"{labels[n // 40]} (Titel {n % 40:02})" for n in range(80)}
    for label in labels:
        add_concept(sync, None, label)
    await load(db, "wikidata", *(entry(item, title) for item, title in items.items()))
    await ruled(db, context)
    small = narrow(context, 4000)
    assert counted((await chosen(db, small))[1]) == {"chosen": 2}
    assert [len(each.candidates) for [each, _] in model.asked] == [40]
    sync.execute("DELETE FROM alignment")
    sync.execute("UPDATE alignment_lookup SET asked_model = NULL, asked_prompt = NULL")
    said = "Eine erfundene Reihung, die nacheinander glimmt. " * 9
    await load(
        db, "wikipedia",
        *(entry(item, title, kind="article", description=said) for item, title in items.items()),
    )  # fmt: skip

    assert counted((await chosen(db, small))[1]) == {"chosen": 2}

    assert [len(each.candidates) for each in model.asked[-1]] == [20, 20]
    assert all(" — Eine erfundene" in shown for each in model.asked[-1] for shown in each.candidates)
    assert small.llm is not None
    assert count_tokens(model.prompts[-1]) <= room_beside("", small.llm)


async def test_a_half_is_not_asked_about_a_case_settled_meanwhile(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    requests: list[list[str]] = []
    model = Chooser()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        requests.append([each.label for each in asked_in(messages)])
        if len(requests[0]) == len(requests[-1]):
            close(sync, requests[0][0])
            close(sync, requests[0][3])
            return unformed(info)
        return model(messages, info)

    context = context_of(answer)
    await homonyms(db, sync, context, "Folge", "Reihe", "Kette", "Liste")

    ended, result = await chosen(db, context)

    whole = requests[0]
    # a request out of form is repeated by itself before it is halved
    assert [each for each in requests if each != whole] == [[whole[1]], [whole[2]]]
    assert (ended, counted(result)) == ("done", {"chosen": 2, "changed": 2})


async def test_a_model_whose_answers_came_too_late_answers_all_the_same(
    db: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    context_of: ContextOf,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(n2_batches, "CASES_PER_REQUEST", 1)
    model = Chooser()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if model.asked:
            return unformed(info)
        close(sync, asked_in(messages)[0].label)
        return model(messages, info)

    context = context_of(answer)
    await homonyms(db, sync, context, "Folge", "Reihe")

    ended, result = await chosen(db, context)

    assert (ended, counted(result)) == ("done", {"changed": 1, "unformed": 1})
    assert (await chosen(db, context))[1]["cases"] == 0


async def test_the_candidates_are_told_with_the_rejected_ones_too(
    db: psycopg.AsyncConnection, sync: psycopg.Connection, context_of: ContextOf
) -> None:
    [concept] = await homonyms(db, sync, context_of(None), "Folge")
    add_alignment(
        sync, concept, target_iri=FILM, review_status_iri=REJECTED, reviewed_by_role=ROLE, revision=2
    )
    [case] = await open_cases(db, "wikidata", Asker("modell", "n2/1", 1000))

    [every] = await candidates_of(db, "wikidata", [case.source])
    [offered] = await candidates_of(db, "wikidata", [case.source], refused={concept: case.refused})

    assert [each.label for each in every] == ["Folge (Film)", "Folge (Kunst)"]
    assert [each.label for each in offered] == ["Folge (Kunst)"]
