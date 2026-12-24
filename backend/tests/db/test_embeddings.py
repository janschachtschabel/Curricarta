"""The vectors of what the concepts are searched with and for (app/db/embeddings.py, migration embedding; plan
M3b B3): which texts are due for a model's version, that a vector is of the text its subject has, that it goes
with the document that is read there alone, and what the sweep takes."""

import asyncio
import hashlib
import uuid
from collections.abc import Awaitable, Callable, Iterator
from functools import partial
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.deleting import drop_document
from app.db.embeddings import (
    IDLE_DAYS,
    DueText,
    due_count,
    due_texts,
    halfvec_literal,
    store_vectors,
    sweep_vectors,
)
from app.db.nodes import lock_tree, write_subtree
from app.domain.wording import text_hash
from tests.db.concept_rows import add_competency, add_concept, confirm, merge
from tests.db.interpretation_rows import add_decomposition
from tests.db.l1 import add_conversion, add_document
from tests.db.test_editing import document, one
from tests.db.test_nodes import CV, connection, node, statement, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

REJECTED = CV + "rev_rejected"
MOZ, VERSION = "moz", "0123456789ab/1"
WORDING = "Sie messen Stromstärken."


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


async def due(
    connection: psycopg.AsyncConnection,
    document_id: uuid.UUID | None,
    version: str = VERSION,
    limit: int = 99,
) -> list[DueText]:
    return await due_texts(connection, MOZ, version, document_id=document_id, limit=limit)


async def texts(connection: psycopg.AsyncConnection, document_id: uuid.UUID | None) -> set[str]:
    return {found.text for found in await due(connection, document_id)}


async def embed(connection: psycopg.AsyncConnection, *found: DueText, version: str = VERSION) -> int:
    return await store_vectors(connection, MOZ, version, 2, [(each, (0.6, 0.8)) for each in found])


async def kept(connection: psycopg.AsyncConnection) -> list[tuple[Any, ...]]:
    cursor = await connection.execute(
        "SELECT subject_id, document_id, model_version FROM embedding ORDER BY subject_id, model_version"
    )
    return await cursor.fetchall()


async def content_of(connection: psycopg.AsyncConnection, document: Any, *verbatims: str) -> list[DueText]:
    """The document with these content statements and nothing else to embed; what is due of it."""
    await write_subtree(connection, document.id, node(
        code="1", statements=tuple(statement(each, kind=CV + "kind_content") for each in verbatims)
    ))  # fmt: skip
    return await due(connection, document.id)


async def reworded(connection: psycopg.AsyncConnection, subject: uuid.UUID, to: str) -> None:
    await connection.execute(
        "UPDATE statement SET verbatim = %s, text_hash = %s WHERE id = %s", (to, text_hash(to), subject)
    )


async def test_what_is_linked_and_what_is_offered_is_due(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await write_subtree(connection, document.id, node(
        original_title="Physik",
        children=(
            node("fn_unit", original_title="Elektrik", children=(
                node("fn_subunit", original_title="Stromkreis"), node("fn_subunit", code="2"),
                # rejected, a node stays in the curriculum
                node("fn_subunit", original_title="Magnetismus", review_status=REJECTED),
            )),
            node(statements=(
                statement(WORDING), statement("Reihenschaltung", kind=CV + "kind_content"),
                statement("Verworfen", kind=CV + "kind_content", review_status=REJECTED),
                statement("Sie verwerfen.", review_status=REJECTED),
                statement("Hinweis für Lehrkräfte", kind=CV + "kind_guidance"),
            )),
        ),
    ))  # fmt: skip
    assert top
    ids = {}
    for verbatim in (WORDING, "Sie verwerfen.", "Hinweis für Lehrkräfte"):
        (ids[verbatim],) = await one(connection, "SELECT id FROM statement WHERE verbatim = %s", verbatim)
    # a decomposition as the statement reads, and those nothing is linked to
    outcome = ids[WORDING]
    add_decomposition(sync, document.id, outcome, text_hash=text_hash(WORDING), object_text="Stromstärken")
    no_items: tuple[dict[str, Any], ...] = (
        {"object_text": None},
        {"object_text": "verworfen", "review_status_iri": REJECTED},
        {"object_text": "veraltet", "text_hash": text_hash("Sie maßen.")},
    )
    for position, no_item in enumerate(no_items, 2):
        columns = {"text_hash": text_hash(WORDING), "position": position} | no_item
        add_decomposition(sync, document.id, outcome, **columns)
    of_rejected = {"text_hash": text_hash("Sie verwerfen."), "object_text": "einer verworfenen Aussage"}
    add_decomposition(sync, document.id, ids["Sie verwerfen."], **of_rejected)
    # one whose statement an editor made another kind since
    await connection.execute(
        "UPDATE statement SET statement_kind_iri = %s WHERE id = %s",
        (CV + "kind_learningOutcome", ids["Hinweis für Lehrkräfte"]),
    )
    of_guidance = {"text_hash": text_hash("Hinweis für Lehrkräfte"), "object_text": "eines Hinweises"}
    add_decomposition(sync, document.id, ids["Hinweis für Lehrkräfte"], **of_guidance)
    await connection.execute(
        "UPDATE statement SET statement_kind_iri = %s WHERE id = %s",
        (CV + "kind_guidance", ids["Hinweis für Lehrkräfte"]),
    )
    # the concepts: everyone's, the document's own, and those no search returns
    general = add_concept(sync, None, "Widerstand")
    add_competency(sync, None, general)
    add_concept(sync, document.id, "Spannung")
    add_concept(sync, document.id, "Abgelehnt", review_status_iri=REJECTED)
    merge(sync, add_concept(sync, document.id, "Ohmscher Widerstand"), general)
    add_concept(sync, add_document(sync, add_conversion(sync, b"\x05" * 32)), "Fremder Vorschlag")

    concepts = {"Widerstand", "Stromstärke anwenden"}
    assert await texts(connection, document.id) == concepts | {
        "Elektrik", "Stromkreis", "Magnetismus", "Reihenschaltung", "Stromstärken", "Spannung",
    }  # fmt: skip
    assert await texts(connection, None) == concepts
    assert {each.document_id for each in await due(connection, None)} == {None}


async def test_a_concept_is_embedded_with_its_other_names(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection
) -> None:
    concept = add_concept(sync, None, "Widerstand")

    def name(label: str, role: str) -> None:
        sync.execute(
            "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, %s, %s, %s)",
            (concept, label, label.casefold(), role),
        )

    name("ohmsch", "alt")
    name("Resistanz", "alt")
    name("Wiederstand", "hidden")
    name("R", "ambiguous")

    (found,) = await due(connection, None)

    text = "Widerstand\nResistanz\nohmsch"
    assert found == DueText(concept, None, text, hashlib.sha256(text.encode()).hexdigest())
    await embed(connection, found)
    assert await due(connection, None) == []
    name("Leitungswiderstand", "alt")
    assert await texts(connection, None) == {"Widerstand\nLeitungswiderstand\nResistanz\nohmsch"}


async def test_a_text_embedded_is_not_due(connection: psycopg.AsyncConnection, document: Any) -> None:
    first, second = await content_of(connection, document, "Strom", "Spannung")

    assert await embed(connection, first) == 1

    assert await due(connection, document.id) == [second]
    assert await due(connection, document.id, "0123456789ab/2") == [first, second]
    assert await due_texts(connection, "former", VERSION, document_id=document.id, limit=9) == [first, second]


async def test_a_text_without_a_vector_is_done_for_the_version(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    (only,) = await content_of(connection, document, "???")

    assert await store_vectors(connection, MOZ, VERSION, 2, [(only, None)]) == 1

    assert await due(connection, document.id) == []
    assert await one(connection, "SELECT vector, dimensions FROM embedding") == (None, 2)


# of the setting alone too: what is embedded is the text as it stands, and its hash is no wording's
@pytest.mark.parametrize("now", ["Stromstärke", "STROM"])
async def test_a_changed_text_is_due_again(
    connection: psycopg.AsyncConnection, document: Any, now: str
) -> None:
    (found,) = await content_of(connection, document, "Strom")
    await embed(connection, found)

    await reworded(connection, found.subject_id, now)

    (again,) = await due(connection, document.id)
    assert (again.subject_id, again.text) == (found.subject_id, now)
    assert await embed(connection, again) == 1
    assert await due(connection, document.id) == []
    assert len(await kept(connection)) == 1


async def test_what_is_due_comes_in_one_order_and_goes_on_behind_what_is_stored(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    whole = await content_of(connection, document, "Strom", "Ladung", "Spannung")

    first = await due(connection, document.id, limit=2)
    await embed(connection, *first)

    assert whole == sorted(whole, key=lambda each: each.subject_id)
    assert first == whole[:2]
    assert await due(connection, document.id, limit=2) == whole[2:]


@pytest.mark.parametrize("change", ["reworded", "gone", "rejected"])
async def test_a_text_no_longer_said_leaves_no_vector_and_the_others_theirs(
    connection: psycopg.AsyncConnection, document: Any, change: str
) -> None:
    first, second = await content_of(connection, document, "Strom", "Spannung")
    if change == "reworded":
        await reworded(connection, first.subject_id, "Stromstärke")
    if change == "gone":
        await connection.execute("DELETE FROM statement WHERE id = %s", (first.subject_id,))
    if change == "rejected":
        await connection.execute(
            "UPDATE statement SET review_status_iri = %s WHERE id = %s", (REJECTED, first.subject_id)
        )

    assert await embed(connection, first, second) == 1

    assert await kept(connection) == [(second.subject_id, document.id, VERSION)]


async def test_a_vector_of_other_dimensions_is_refused(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    (found,) = await content_of(connection, document, "Strom")

    with pytest.raises(errors.CheckViolation) as refused:
        await store_vectors(connection, MOZ, VERSION, 3, [(found, (0.6, 0.8))])

    assert refused.value.diag.constraint_name == "embedding_has_its_dimensions"


async def test_a_vector_of_no_direction_is_refused(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # its cosine distance is no number, and would sort anywhere
    (found,) = await content_of(connection, document, "Strom")

    with pytest.raises(errors.CheckViolation) as refused:
        await store_vectors(connection, MOZ, VERSION, 2, [(found, (0.0, 0.0))])

    assert refused.value.diag.constraint_name == "embedding_has_a_direction"


async def test_a_vector_too_long_for_the_index_is_refused_as_it_is_stored(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # a proposal's is in no index yet: refused only there, it would keep the proposal from being confirmed
    (found,) = await content_of(connection, document, "Strom")
    await store_vectors(connection, MOZ, VERSION, 1000, [(found, (0.1,) * 1000)])
    await store_vectors(connection, "former", VERSION, 1001, [(found, (0.1,) * 1001)])

    with pytest.raises(errors.CheckViolation) as refused:
        await store_vectors(connection, MOZ, "next/1", 1001, [(found, (0.1,) * 1001)])

    assert refused.value.diag.constraint_name == "embedding_fits_the_index"


async def test_what_is_due_is_counted_as_it_is_read(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    add_concept(sync, None, "Widerstand")
    first, *_ = await content_of(connection, document, "Strom", "Spannung")

    async def counted(document_id: uuid.UUID | None, version: str = VERSION) -> int:
        return await due_count(connection, MOZ, version, document_id=document_id)

    assert (await counted(document.id), await counted(None)) == (3, 1)
    await embed(connection, first)
    assert await counted(document.id) == len(await due(connection, document.id)) == 2
    assert await counted(document.id, "0123456789ab/2") == 3


@pytest.mark.parametrize("asked", [due_count, partial(due_texts, limit=9)], ids=["count", "texts"])
async def test_what_is_due_is_looked_for_without_compiling(
    connection: psycopg.AsyncConnection, asked: Callable[..., Awaitable[Any]]
) -> None:
    before = await one(connection, "SHOW jit")

    async with connection.transaction():
        await asked(connection, MOZ, VERSION, document_id=None)
        assert await one(connection, "SHOW jit") == ("off",)

    assert before == await one(connection, "SHOW jit") == ("on",)


async def test_a_vector_is_kept_as_reckoned(connection: psycopg.AsyncConnection, document: Any) -> None:
    (found,) = await content_of(connection, document, "Strom")

    await store_vectors(connection, MOZ, VERSION, 3, [(found, (0.5, -0.25, 1e-7))])

    (vector,) = await one(connection, "SELECT vector::real[] FROM embedding")
    assert vector == pytest.approx([0.5, -0.25, 1e-7], abs=1e-7)


def test_a_number_of_another_kind_is_written_as_a_number() -> None:
    class Single(float):
        """As numpy's: its repr names its type."""

        def __repr__(self) -> str:
            return f"np.float32({float(self)})"

    assert halfvec_literal([Single(0.5), 1]) == "[0.5,1.0]"


async def test_no_texts_are_no_vectors(connection: psycopg.AsyncConnection) -> None:
    assert await store_vectors(connection, MOZ, VERSION, 2, []) == 0


async def test_a_document_s_vectors_go_with_it(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    general = add_concept(sync, None, "Widerstand")
    add_concept(sync, document.id, "Spannung")
    assert await embed(connection, *await content_of(connection, document, "Strom")) == 3

    await connection.execute("DELETE FROM document WHERE id = %s", (document.id,))

    assert await kept(connection) == [(general, None, VERSION)]


@pytest.mark.parametrize("confirmed", ["after it was embedded", "while it is embedded"])
async def test_a_confirmed_proposal_s_vector_outlives_its_document(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, confirmed: str
) -> None:
    concept = add_concept(sync, document.id, "Spannung")
    found = await due(connection, document.id)
    if confirmed == "while it is embedded":
        confirm(sync, concept)
    await embed(connection, *found, version="old/1")
    await embed(connection, *found)
    if confirmed == "after it was embedded":
        assert await kept(connection) == [(concept, document.id, each) for each in (VERSION, "old/1")]
        confirm(sync, concept)

    await connection.execute("DELETE FROM document WHERE id = %s", (document.id,))

    assert await kept(connection) == [(concept, None, each) for each in (VERSION, "old/1")]
    assert await due(connection, None) == []


async def test_two_workers_storing_one_text_keep_one_vector(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    (found,) = await content_of(connection, document, "Strom")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            assert await embed(other, found) == 1
            waiting = asyncio.create_task(embed(connection, found))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 0

    assert await kept(connection) == [(found.subject_id, document.id, VERSION)]


async def test_an_older_text_s_vector_replaces_no_newer_one(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    (old,) = await content_of(connection, document, "Strom")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await reworded(other, old.subject_id, "Stromstärke")
            assert await embed(other, *await due(other, document.id)) == 1
            waiting = asyncio.create_task(embed(connection, old))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 0

    assert await due(connection, document.id) == []


async def test_a_document_taken_away_meanwhile_takes_its_vectors(
    url: str, connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    general = add_concept(sync, None, "Widerstand")
    found = await content_of(connection, document, "Strom")
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await lock_tree(other, document.id)
            assert await drop_document(other, document.id) is not None
            waiting = asyncio.create_task(embed(connection, *found))
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 1  # the batch is not lost for it

    assert await kept(connection) == [(general, None, VERSION)]


async def written(connection: psycopg.AsyncConnection, version: str, days_ago: float) -> None:
    await connection.execute(
        "UPDATE embedding SET made_at = now() - make_interval(secs => %s) WHERE model_version = %s",
        (days_ago * 86_400, version),
    )


async def test_the_sweep_leaves_the_current_version(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    (found,) = await content_of(connection, document, "Strom")
    for version in ("old/1", "older/1", VERSION):
        await embed(connection, found, version=version)
    await store_vectors(connection, "former", "old/1", 2, [(found, (0.6, 0.8))])
    await written(connection, "old/1", IDLE_DAYS + 1)
    await written(connection, "older/1", IDLE_DAYS + 2)

    # a model it is told no version of stays: the caller may not have it, another replica may
    assert await sweep_vectors(connection, {}) == 0
    assert await sweep_vectors(connection, {MOZ: VERSION}, batch=1) == 2

    cursor = await connection.execute("SELECT model, model_version FROM embedding ORDER BY model")
    assert await cursor.fetchall() == [("former", "old/1"), (MOZ, VERSION)]


@pytest.mark.parametrize(
    ("other", "current", "swept"),
    [
        (IDLE_DAYS - 1, 0, 0),  # an embedder of the other version may still run beside the new one's
        (IDLE_DAYS + 1, None, 0),  # none of this version has embedded yet: the update is not through
        # the sweep is the one left behind: the other version is the newer
        (IDLE_DAYS + 1, IDLE_DAYS + 9, 0),
        (IDLE_DAYS + 1, IDLE_DAYS, 1),
    ],
    ids=["still-written", "current-never-written", "current-written-before", "superseded"],
)
async def test_the_sweep_takes_a_version_only_once_the_current_one_has_taken_its_place(
    connection: psycopg.AsyncConnection, document: Any, other: float, current: float | None, swept: int
) -> None:
    first, second = await content_of(connection, document, "Strom", "Spannung")
    await embed(connection, first, version="other/1")
    await written(connection, "other/1", other)
    if current is not None:
        await embed(connection, second)
        await written(connection, VERSION, current)

    assert await sweep_vectors(connection, {MOZ: VERSION}) == swept


async def test_the_sweep_takes_a_deleted_statement_s_vector(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await write_subtree(connection, document.id, node(
        "fn_unit", original_title="Elektrik",
        statements=(statement(WORDING), statement("Strom", kind=CV + "kind_content"),
                    statement("Spannung", kind=CV + "kind_content")),
    ))  # fmt: skip
    (outcome,) = await one(connection, "SELECT id FROM statement WHERE verbatim = %s", WORDING)
    replaced = add_decomposition(sync, document.id, outcome, text_hash=text_hash(WORDING))
    concept = add_concept(sync, document.id, "Ladung")
    found = await due(connection, document.id)
    assert await embed(connection, *found) == 5
    assert await sweep_vectors(connection, {MOZ: VERSION}) == 0

    (gone,) = (each.subject_id for each in found if each.text == "Strom")
    await connection.execute("DELETE FROM statement WHERE id = %s", (gone,))
    await connection.execute("DELETE FROM decomposition WHERE id = %s", (replaced,))
    # no candidate now, but there: a merge may be taken back
    merge(sync, concept, add_concept(sync, None, "Elektrische Ladung"))

    assert await sweep_vectors(connection, {MOZ: VERSION}) == 2
    assert {row[0] for row in await kept(connection)} == {
        each.subject_id for each in found
    } - {gone, replaced}  # fmt: skip


async def test_the_sweep_passes_by_what_a_job_is_storing(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    # a worker of the version before, back once more, beside the sweep of the one after
    first, second = await content_of(connection, document, "Strom", "Spannung")
    await embed(connection, first, second, version="old/1")
    await written(connection, "old/1", IDLE_DAYS + 1)
    await embed(connection, second)
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as other, other.transaction():
        await reworded(other, first.subject_id, "Stromstärke")
        changed = [each for each in await due(other, document.id, "old/1") if each.text == "Stromstärke"]
        assert await embed(other, *changed, version="old/1") == 1

        swept = asyncio.wait_for(sweep_vectors(connection, {MOZ: VERSION}), 20)
        assert await swept == 1

    assert set(await kept(connection)) == {
        (first.subject_id, document.id, "old/1"), (second.subject_id, document.id, VERSION)
    }  # fmt: skip
    assert await sweep_vectors(connection, {MOZ: VERSION}) == 0  # written just now
    await written(connection, "old/1", IDLE_DAYS + 1)
    assert await sweep_vectors(connection, {MOZ: VERSION}) == 1
