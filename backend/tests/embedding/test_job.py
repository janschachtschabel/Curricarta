"""The job embed.run (app/embedding/job.py, plan M3b D1): what is due of a document and of the concepts gets
its vectors, a round at a time, each kept under the job's lease and none reckoned twice; the child process
goes with the job, and the chain's next step is made once the work is done."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Any, LiteralString, cast
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from app.core.settings import Settings
from app.core.storage_async import AsyncStorage
from app.db.nodes import write_subtree
from app.domain.wording import text_hash
from app.embedding import base
from app.embedding import job as embed_job
from app.embedding.child import EmbeddingFailed
from app.embedding.job import embed_document
from app.jobs.context import JobContext
from app.jobs.handlers import make_handlers
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, LeaseLost, claim, complete, enqueue, request_cancel
from app.jobs.worker import Worker
from app.pipeline.interpretation import EMBED_KIND, LINK_KIND, interpretation_key
from tests.db.concept_rows import add_concept
from tests.db.l1 import add_conversion, add_document
from tests.db.test_editing import document
from tests.db.test_nodes import CV, connection, node, statement, url
from tests.embedding import support
from tests.embedding.support import beats, standing_in
from tests.support import make_settings

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with tests.db

MODEL = standing_in()
Embed = Callable[..., Awaitable[list[list[float] | None]]]


@pytest.fixture
async def context(url: str) -> AsyncIterator[JobContext]:
    """One connection: a handler holding it over its child would let nothing else have it."""
    async with AsyncConnectionPool(url, min_size=1, max_size=1, open=False, timeout=10) as pool:
        yield a_context(pool)


def a_context(pool: AsyncConnectionPool, **settings: Any) -> JobContext:
    values: dict[str, Any] = {"interpretation_enabled": True, "embedding_models": "moz"} | settings
    return JobContext(pool=pool, storage=cast(AsyncStorage, None), settings=make_settings(**values))


async def a_job(db: psycopg.AsyncConnection, document_id: UUID, *, then_link: bool | None = True) -> Job:
    """The document's embed, running; None for a payload that does not say what follows."""
    payload = {"document_id": str(document_id)} | ({} if then_link is None else {"then_link": then_link})
    await enqueue(
        db, EMBED_KIND, "account-a", payload, unique_key=interpretation_key(document_id, EMBED_KIND)
    )
    job = await claim(db, "w1", (EMBED_KIND,), 60)
    assert job is not None
    return job


async def contents(db: psycopg.AsyncConnection, document_id: UUID, *verbatims: str) -> None:
    """The document holding these content statements and nothing else to embed."""
    await write_subtree(db, document_id, node(
        code="1", statements=tuple(statement(each, kind=CV + "kind_content") for each in verbatims)
    ))  # fmt: skip


async def rows(db: psycopg.AsyncConnection, query: str, *params: Any) -> list[tuple[Any, ...]]:
    return await (await db.execute(query, params)).fetchall()


async def kept(db: psycopg.AsyncConnection) -> int:
    return int((await rows(db, "SELECT count(*) FROM embedding"))[0][0])


async def following(db: psycopg.AsyncConnection) -> list[str]:
    """The kinds of the jobs made beside the embeds."""
    return [kind for (kind,) in await rows(db, "SELECT kind FROM job WHERE kind <> %s", EMBED_KIND)]


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The texts of the rounds the job has reckoned, the real child behind each."""
    done: list[list[str]] = []
    beside(monkeypatch, lambda texts: note(done, texts))
    return done


async def note(done: list[list[str]], texts: Sequence[str]) -> None:
    done.append(list(texts))


def beside(monkeypatch: pytest.MonkeyPatch, meanwhile: Callable[[Sequence[str]], Awaitable[None]]) -> None:
    """``meanwhile`` done in each round once its child has answered, before the job goes on."""
    original: Embed = embed_job.embed_in_child

    async def embed(settings: Settings, texts: Sequence[str], **more: Any) -> Any:
        made = await original(settings, texts, **more)
        await meanwhile(texts)
        return made

    monkeypatch.setattr(embed_job, "embed_in_child", embed)


async def test_the_document_s_texts_and_the_concepts_get_their_vectors(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any, url: str
) -> None:
    await write_subtree(connection, document.id, node("fn_unit", original_title="Elektrik", statements=(
        statement("Reihenschaltung", kind=CV + "kind_content"),
    )))  # fmt: skip
    with psycopg.connect(url, autocommit=True) as sync:
        general = add_concept(sync, None, "Widerstand")
    job = await a_job(connection, document.id)

    await embed_document(context, job, model=MODEL)

    assert (
        await rows(
            connection,
            "SELECT document_id, model, model_version, dimensions, vector_dims(vector) FROM embedding"
            " ORDER BY document_id NULLS FIRST",
        )
        == [(None, "moz", MODEL.version, 64, 64)] + [(document.id, "moz", MODEL.version, 64, 64)] * 2
    )
    assert await rows(connection, "SELECT subject_id FROM embedding WHERE document_id IS NULL") == [
        (general,)
    ]
    # each its own text's: the same reckoned here
    (near,) = await rows(
        connection,
        "SELECT vector <=> %s::halfvec FROM embedding JOIN statement ON id = subject_id",
        str(support.Trigrams(Path()).embed(["Reihenschaltung"])[0]),
    )
    assert near[0] == pytest.approx(0, abs=1e-3)
    assert await rows(connection, "SELECT progress FROM job WHERE id = %s", job.id) == [
        ({"code": "interpret_embed", "params": {"done": 3, "total": 3}},)
    ]
    assert await following(connection) == [LINK_KIND]


async def test_a_job_left_from_before_the_model_was_taken_out_embeds_nothing_and_goes_on(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any, asked: list[Any]
) -> None:
    await contents(connection, document.id, "Strom")
    without = a_context(context.pool, embedding_models="")

    await embed_document(without, await a_job(connection, document.id), model=MODEL)

    assert asked == [] and await following(connection) == [LINK_KIND]


async def test_a_text_without_a_known_token_is_kept_without_a_vector(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any, asked: list[Any]
) -> None:
    await contents(connection, document.id, "1 - 2")
    job = await a_job(connection, document.id, then_link=False)

    await embed_document(context, job, model=MODEL)
    await embed_document(context, job, model=MODEL)

    assert await rows(connection, "SELECT dimensions, vector FROM embedding") == [(64, None)]
    assert asked == [["1 - 2"]]  # done for this version: not due the second time


async def test_a_job_resumed_goes_on_behind_what_it_stored(
    context: JobContext,
    connection: psycopg.AsyncConnection,
    document: Any,
    asked: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(embed_job, "ROUND", 2)
    monkeypatch.setattr(embed_job, "KEPT_AT_ONCE", 1)
    texts = [f"Inhalt {letter}" for letter in "abcde"]
    await contents(connection, document.id, *texts)
    job = await a_job(connection, document.id)
    whole = embed_job.embed_in_child

    async def broken(*args: Any, **more: Any) -> Any:
        if asked:
            raise EmbeddingFailed("the second round")
        return await whole(*args, **more)

    monkeypatch.setattr(embed_job, "embed_in_child", broken)
    with pytest.raises(EmbeddingFailed):
        await embed_document(context, job, model=MODEL)
    assert await kept(connection) == 2 and await following(connection) == []

    monkeypatch.setattr(embed_job, "embed_in_child", whole)
    await embed_document(context, job, model=MODEL)

    assert [len(round_) for round_ in asked] == [2, 2, 1]
    assert sorted(text for round_ in asked for text in round_) == texts
    assert await kept(connection) == 5 and await following(connection) == [LINK_KIND]


@pytest.mark.parametrize(
    "lost",
    [
        "UPDATE job SET lease_token = gen_random_uuid() WHERE id = %s",
        "UPDATE job SET lease_expires_at = now() WHERE id = %s",
    ],
    ids=["taken over", "run out"],
)
async def test_a_lost_lease_stores_nothing(
    context: JobContext,
    connection: psycopg.AsyncConnection,
    document: Any,
    monkeypatch: pytest.MonkeyPatch,
    lost: LiteralString,
) -> None:
    await contents(connection, document.id, "Strom")
    job = await a_job(connection, document.id)

    async def loses(texts: Sequence[str]) -> None:
        # by the job's own pool of one: the handler holds no connection over its child
        async with context.pool.connection() as other:
            await other.execute(lost, (job.id,))

    beside(monkeypatch, loses)
    with pytest.raises(LeaseLost):
        await embed_document(context, job, model=MODEL)

    assert await kept(connection) == 0 and await following(connection) == []


async def test_what_changes_or_goes_while_it_is_embedded_does_not_keep_the_job_going(
    context: JobContext,
    connection: psycopg.AsyncConnection,
    document: Any,
    asked: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await contents(connection, document.id, "Strom", "Spannung", "Leistung")

    async def edited(texts: Sequence[str]) -> None:
        if len(asked) == 1:
            await connection.execute(
                "UPDATE statement SET verbatim = 'Ladung', text_hash = %s WHERE verbatim = 'Strom'",
                (text_hash("Ladung"),),
            )
            await connection.execute("DELETE FROM statement WHERE verbatim = 'Spannung'")

    beside(monkeypatch, edited)
    job = await a_job(connection, document.id)
    async with asyncio.timeout(60):
        await embed_document(context, job, model=MODEL)

    assert [set(texts) for texts in asked] == [{"Strom", "Spannung", "Leistung"}, {"Ladung"}]
    assert await rows(
        connection,
        "SELECT s.verbatim FROM embedding e LEFT JOIN statement s ON s.id = e.subject_id ORDER BY 1",
    ) == [("Ladung",), ("Leistung",)]
    assert await following(connection) == [LINK_KIND]


async def test_two_jobs_at_once_keep_each_shared_concept_once(
    connection: psycopg.AsyncConnection, document: Any, url: str
) -> None:
    with psycopg.connect(url, autocommit=True) as sync:
        add_concept(sync, None, "Widerstand")
        add_concept(sync, None, "Spannung")
        other = add_document(sync, add_conversion(sync, b"\x05" * 32))
    jobs = [await a_job(connection, each) for each in (document.id, other)]

    async with AsyncConnectionPool(url, min_size=1, max_size=4, open=False) as pool:
        both = a_context(pool)
        await asyncio.gather(*(embed_document(both, job, model=MODEL) for job in jobs))

    assert await kept(connection) == 2 and await following(connection) == [LINK_KIND] * 2


async def test_the_interpretation_switched_off_embeds_nothing(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any, asked: list[Any]
) -> None:
    await contents(connection, document.id, "Strom")
    off = a_context(context.pool, interpretation_enabled=False)

    with pytest.raises(PermanentError) as refused:
        await embed_document(off, await a_job(connection, document.id), model=MODEL)

    assert refused.value.code == "interpretation_locked"
    assert asked == [] and await following(connection) == []


async def test_an_attempt_after_one_that_made_the_link_embeds_nothing_more(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any, asked: list[Any]
) -> None:
    job = await a_job(connection, document.id)
    await embed_document(context, job, model=MODEL)
    link = await claim(connection, "w1", (LINK_KIND,), 60)
    assert link is not None
    await complete(connection, link, None)
    await contents(connection, document.id, "Strom")

    await embed_document(context, job, model=MODEL)

    assert asked == [] and await following(connection) == [LINK_KIND]


@pytest.mark.parametrize("then_link", [False, None])
async def test_the_last_embed_ends_the_chain(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any, then_link: bool | None
) -> None:
    await contents(connection, document.id, "Strom")

    await embed_document(context, await a_job(connection, document.id, then_link=then_link), model=MODEL)

    assert await kept(connection) == 1 and await following(connection) == []


async def test_a_job_whose_document_is_gone_fails_for_good(
    context: JobContext, connection: psycopg.AsyncConnection
) -> None:
    with pytest.raises(PermanentError) as refused:
        await embed_document(context, await a_job(connection, uuid4()), model=MODEL)

    assert refused.value.code == "document_gone"


@pytest.mark.parametrize("embedder", [support.OneShort, support.Spoiling])
async def test_a_round_with_a_vector_missing_or_spoilt_keeps_none_of_it(
    context: JobContext,
    connection: psycopg.AsyncConnection,
    document: Any,
    monkeypatch: pytest.MonkeyPatch,
    embedder: type[support.Trigrams],
) -> None:
    monkeypatch.setattr(embed_job, "KEPT_AT_ONCE", 1)
    await contents(connection, document.id, "Strom", "Spannung", "zero")
    job = await a_job(connection, document.id)

    with pytest.raises(EmbeddingFailed):
        await embed_document(context, job, model=standing_in(embedder))

    assert await kept(connection) == 0 and await following(connection) == []


async def test_the_progress_counts_the_texts_from_the_start_and_grows_with_them(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(embed_job, "ROUND", 2)
    await contents(connection, document.id, "Strom", "Spannung", "Leistung")
    job = await a_job(connection, document.id)
    said: list[tuple[int, int]] = []

    async def look(texts: Sequence[str]) -> None:
        ((progress,),) = await rows(connection, "SELECT progress->'params' FROM job WHERE id = %s", job.id)
        said.append((progress["done"], progress["total"]))
        if len(said) == 2:  # one more, past the count: the total grows rather than fall behind
            await contents(connection, document.id, "Ladung")

    beside(monkeypatch, look)
    await embed_document(context, job, model=MODEL)

    assert said == [(0, 3), (2, 3), (3, 4)]
    assert await rows(connection, "SELECT progress->'params' FROM job WHERE id = %s", job.id) == [
        ({"done": 4, "total": 4},)
    ]


async def test_a_child_that_dies_fails_the_attempt_not_the_worker(
    context: JobContext, connection: psycopg.AsyncConnection, document: Any
) -> None:
    await contents(connection, document.id, "Strom")
    handler = partial(embed_document, context, model=standing_in(support.Vanishing))
    worker = Worker(context.pool, {EMBED_KIND: handler}, owner="w1")
    await enqueue(connection, EMBED_KIND, "account-a", {"document_id": str(document.id)})

    assert await worker.run_once() is True

    assert await rows(connection, "SELECT status, attempts, error FROM job") == [
        ("queued", 1, {"code": "handler_error", "message": "EmbeddingFailed"})
    ]
    assert await kept(connection) == 0
    assert await worker.run_once() is False  # the worker goes on; the job waits for its next attempt


@pytest.mark.parametrize("ending", ["cancelled", "lost", "shutdown"])
async def test_the_child_goes_with_its_job(
    connection: psycopg.AsyncConnection,
    document: Any,
    url: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    ending: str,
) -> None:
    beat = tmp_path / "beat"
    monkeypatch.setenv(support.BEAT, str(beat))
    await contents(connection, document.id, "Strom")
    stop = asyncio.Event()
    async with AsyncConnectionPool(url, min_size=1, max_size=4, open=False) as pool:
        handler = partial(embed_document, a_context(pool), model=standing_in(support.Working))
        worker = Worker(pool, {EMBED_KIND: handler}, owner="w1", lease_s=3, poll_s=0.05, grace_s=0.3)
        job_id = await enqueue(connection, EMBED_KIND, "account-a", {"document_id": str(document.id)})
        running = asyncio.create_task(worker.run(stop))
        async with asyncio.timeout(60):
            while not beats(beat):
                await asyncio.sleep(0.05)
            if ending == "cancelled":
                await request_cancel(connection, job_id, "account-a")
            elif ending == "lost":
                await connection.execute(
                    # for an hour: no sweep of this worker hands it back meanwhile
                    "UPDATE job SET lease_owner = 'w2', lease_token = gen_random_uuid(),"
                    " lease_expires_at = now() + interval '1 hour' WHERE id = %s",
                    (job_id,),
                )
            else:
                stop.set()
            count = -1
            while beats(beat) != count:  # still for half a second: the child has gone
                count = beats(beat)
                await asyncio.sleep(0.5)
            stop.set()
            await running

    expected = {"cancelled": "cancelled", "lost": "running", "shutdown": "queued"}[ending]
    assert await rows(connection, "SELECT status FROM job") == [(expected,)]
    assert await kept(connection) == 0


def test_an_image_without_the_libraries_offers_no_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    # the API's image: its workers never claim the kind, and the job waits for an embedder
    nothing = cast(JobContext, object())  # the handlers are bound to it, not run
    monkeypatch.setattr(base, "installed", lambda: False)
    assert EMBED_KIND not in make_handlers(nothing)

    monkeypatch.setattr(base, "installed", lambda: True)
    handler = make_handlers(nothing)[EMBED_KIND]

    # bound to the context alone: no setting puts another embedder in the pinned one's place
    assert isinstance(handler, partial) and handler.func is embed_document
    assert handler.args == (nothing,) and not handler.keywords
