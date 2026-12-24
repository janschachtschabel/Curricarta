"""align.choose where the model, the account or the job fails it (plan M3c C4): what is written stays, and
nothing is paid for twice needlessly. A model stands in (FunctionModel). Every entry is invented."""

import asyncio
from pathlib import Path
from typing import Any

import psycopg
import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo

from app.jobs.queue import LeaseLost, account_lane, complete, enqueue
from app.pipeline import n2_batches
from app.pipeline.alignment import ALIGNMENT_KEY, CHOOSE_KIND
from app.pipeline.n2_choose import choose_entries
from app.usage.ledger import usage_of
from tests.pipeline.n1_link_support import sync
from tests.pipeline.n1_support import claimed, cut, n1_context, unformed
from tests.pipeline.n2_support import Chooser, asked_in, choice, chosen, counted, first, homonyms, noted
from tests.pipeline.provider_support import refusal, waited
from tests.pipeline.test_run import rows, setup
from tests.usage.test_admission import an_account

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync", "waited"]  # the fixtures


@pytest.fixture
def one_by_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(n2_batches, "CASES_PER_REQUEST", 1)


async def linked(db: psycopg.AsyncConnection) -> list[str]:
    """The labels of the concepts that have a proposal."""
    found = await rows(
        db, "SELECT c.pref_label FROM alignment a JOIN concept c ON c.id = a.source_id ORDER BY 1"
    )
    return [label for (label,) in found]


async def runs(db: psycopg.AsyncConnection) -> list[tuple[Any, ...]]:
    return await rows(
        db, "SELECT outcome, result FROM alignment_run WHERE model IS NOT NULL ORDER BY started_at, id"
    )


async def test_a_run_broken_off_goes_on_with_what_is_open(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, one_by_one: None
) -> None:
    pool, db = setup
    model, asking = Chooser(), asyncio.Event()

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if model.asked and not asking.is_set():
            asking.set()
            await asyncio.sleep(3600)
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    await homonyms(db, sync, context, "Folge", "Reihe", "Kette")
    await enqueue(db, CHOOSE_KIND, account_lane(await an_account(db)), unique_key=ALIGNMENT_KEY)
    job = await claimed(db, CHOOSE_KIND)
    running = asyncio.create_task(choose_entries(context, job))
    await asyncio.wait_for(asking.wait(), 10)
    # nothing is held while the model is asked: neither a transaction nor a lock
    assert await rows(
        db,
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
        " AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%%'",
    ) == [(0,)]
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert len(await linked(db)) == 1
    await complete(db, job, None)

    assert counted((await chosen(db, context))[1]) == {"chosen": 2}

    assert (await linked(db), len(model.asked)) == (["Folge", "Kette", "Reihe"], 3)


async def test_an_empty_budget_ends_before_the_first_request(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, db = setup
    model = Chooser()
    context = n1_context(pool, tmp_path, model, database_url)
    [concept] = await homonyms(db, sync, context, "Folge")

    assert await chosen(db, context, await an_account(db, 100)) == ("run_over_budget", {})

    assert (model.asked, await runs(db)) == ([], [])
    assert await rows(db, "SELECT count(*) FROM llm_usage") == [(0,)]
    assert await noted(db, concept) == ("open", None, None)


async def test_the_budget_ends_the_run_and_keeps_what_is_written(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, one_by_one: None
) -> None:
    pool, db = setup
    model, account = Chooser(), await an_account(db)

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if len(model.asked) == 1:  # the budget holds this request; answered, it leaves too little
            usage = await usage_of(db, account)
            await db.execute("UPDATE quota SET token_limit = %s", (usage.tokens_spent + usage.tokens_held,))
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    await homonyms(db, sync, context, "Folge", "Reihe", "Kette")

    assert (await chosen(db, context, account))[0] == "budget_exhausted"

    assert (len(model.asked), len(await linked(db))) == (2, 2)
    assert [outcome for outcome, _ in await runs(db)] == ["budget_exhausted"]
    await db.execute("UPDATE quota SET token_limit = NULL")
    assert counted((await chosen(db, context, account))[1]) == {"chosen": 1}


@pytest.mark.parametrize("status", [401, 503])
async def test_a_provider_s_error_ends_the_run_and_blames_no_case(
    setup: Any,
    sync: psycopg.Connection,
    tmp_path: Path,
    database_url: str,
    waited: list[float],
    one_by_one: None,
    status: int,
) -> None:
    pool, db = setup
    model, seen = Chooser(), []

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        [asked] = asked_in(messages)
        if asked.label not in seen:
            seen.append(asked.label)
        if len(seen) == 2:
            return unformed(info)
        if len(seen) == 3:
            raise refusal(status)
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    await homonyms(db, sync, context, "Folge", "Reihe", "Kette", "Liste")
    if status == 401:
        assert (await chosen(db, context))[0] == "model_refused"
    else:
        with pytest.raises(ModelHTTPError):  # for the job's next attempt
            await chosen(db, context)

    assert (await linked(db), len(seen)) == (seen[:1], 3)  # nothing is asked after it
    assert [outcome for outcome, _ in await runs(db)] == ["failed"]
    asked = await rows(db, "SELECT count(*) FROM alignment_lookup WHERE asked_model IS NOT NULL")
    assert asked == [(1,)]


@pytest.mark.parametrize("kind", ["cut", "unformed"])
async def test_a_case_the_model_fails_on_alone_is_not_paid_for_again(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, kind: str
) -> None:
    pool, db = setup
    model, fails = Chooser(), cut if kind == "cut" else unformed

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if "Reihe" in [each.label for each in asked_in(messages)]:
            return fails(info)
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    _, failing, _, _ = await homonyms(db, sync, context, "Folge", "Reihe", "Kette", "Liste")

    ended, result = await chosen(db, context)

    assert (ended, counted(result)) == ("done", {"chosen": 3, kind: 1})
    assert await linked(db) == ["Folge", "Kette", "Liste"]
    assert await noted(db, failing) == ("open", "gpt-6-luna", "n2/1")
    assert (await chosen(db, context))[1]["cases"] == 0


@pytest.mark.parametrize(("fails", "code"), [(cut, "answer_cut"), (unformed, "model_unanswered")])
async def test_a_model_that_answers_nothing_ends_the_run_and_holds_nothing_back(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, fails: Any, code: str
) -> None:
    pool, db = setup
    context = n1_context(pool, tmp_path, lambda messages, info: fails(info), database_url)
    [concept] = await homonyms(db, sync, context, "Folge")

    assert (await chosen(db, context))[0] == code

    assert [outcome for outcome, _ in await runs(db)] == ["failed"]
    assert await noted(db, concept) == ("open", None, None)


async def test_a_lone_case_is_held_back_where_the_model_answered_a_run_before(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    # else the last case left, one the model cannot answer, failed every start and were paid for each time
    pool, db = setup
    context = n1_context(pool, tmp_path, Chooser(), database_url)
    [_, failing] = await homonyms(db, sync, context, "Folge", "Reihe")
    await chosen(db, context)
    sync.execute("UPDATE alignment_lookup SET asked_model = NULL, asked_prompt = NULL WHERE source_id = %s",
                 (failing,))  # fmt: skip
    failed = n1_context(pool, tmp_path, lambda messages, info: unformed(info), database_url)

    ended, result = await chosen(db, failed)

    assert (ended, counted(result)) == ("done", {"unformed": 1})
    assert (await chosen(db, failed))[1]["cases"] == 0


@pytest.mark.parametrize("always", [False, True])
async def test_a_case_left_out_is_asked_once_more_and_then_held_back(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str, always: bool
) -> None:
    pool, db = setup
    wrong = Chooser(
        lambda asked: (
            choice(asked, 99)
            if asked.label == "Reihe" and (always or len(wrong.asked) == 1)
            else first(asked)
        )
    )
    context = n1_context(pool, tmp_path, wrong, database_url)
    _, left_out = await homonyms(db, sync, context, "Folge", "Reihe")

    ended, result = await chosen(db, context)

    assert (ended, [len(request) for request in wrong.asked], wrong.labels[1]) == ("done", [2, 1], ["Reihe"])
    assert counted(result) == ({"chosen": 1, "unanswered": 1} if always else {"chosen": 2})
    assert (result["dropped"], result["reasons"]) == (1 + always, {"unknown_candidate": 1 + always})
    assert await noted(db, left_out) == ("open", "gpt-6-luna", "n2/1")
    assert (await chosen(db, context))[1]["cases"] == 0


async def test_a_lease_lost_while_the_model_answers_writes_none_of_it(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, db = setup
    model = Chooser()

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        sync.execute("UPDATE job SET lease_token = gen_random_uuid() WHERE status = 'running'")
        return model(messages, info)

    context = n1_context(pool, tmp_path, answer, database_url)
    [concept] = await homonyms(db, sync, context, "Folge")
    await enqueue(db, CHOOSE_KIND, account_lane(await an_account(db)), unique_key=ALIGNMENT_KEY)

    with pytest.raises(LeaseLost):
        await choose_entries(context, await claimed(db, CHOOSE_KIND))

    assert (await linked(db), await noted(db, concept)) == ([], ("open", None, None))


async def test_a_lease_lost_before_the_run_starts_none(
    setup: Any, sync: psycopg.Connection, tmp_path: Path, database_url: str
) -> None:
    pool, db = setup
    model = Chooser()
    context = n1_context(pool, tmp_path, model, database_url)
    await homonyms(db, sync, context, "Folge")
    # without a limit nothing is reckoned, and the lease first held for the run
    await enqueue(db, CHOOSE_KIND, account_lane(await an_account(db, None)), unique_key=ALIGNMENT_KEY)
    job = await claimed(db, CHOOSE_KIND)
    sync.execute("UPDATE job SET lease_token = gen_random_uuid() WHERE status = 'running'")

    with pytest.raises(LeaseLost):
        await choose_entries(context, job)

    assert (await runs(db), model.asked) == ([], [])
