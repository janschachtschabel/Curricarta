"""What a frozen document's concepts export states (app/exports/concepts_rows.py, plan M3b G1): decompositions
reviewed or not, but none rejected, out of date or no longer fitting; links confirmed alone, to confirmed
concepts, followed through merges; with the concepts these need, no proposal of any document and no hidden
label among them; all of one snapshot, in batches between which the service answers others."""

import asyncio
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable
from typing import Any

import psycopg
import pytest

from app.db import interpretations
from app.db.concept_editing import ConceptLabel, edit_concept
from app.db.documents import DocumentError
from app.db.freezing import freeze
from app.db.interpretations import interpretation_of
from app.db.source_queries import SERVICE
from app.db.statement_editing import edit_statement
from app.domain.wording import text_hash
from app.exports import concepts_rows
from app.exports.concepts_rows import ConceptExportRows, read_concepts
from tests.db.alignment_rows import add_alignment
from tests.db.concept_rows import add_competency, add_concept, merge
from tests.db.interpretation_rows import add_link
from tests.db.l1 import add_conversion, add_document
from tests.db.test_decompositions import (
    CONFIRMED,
    MEASURE,
    PROPOSED,
    REJECTED,
    WORDING,
    decomposed,
    statement_id,
    sync,
)
from tests.db.test_editing import document, one
from tests.db.test_freeze import BASE, DOC, checked, ready
from tests.db.test_interpretation_copy import frozen
from tests.db.test_nodes import CV, connection, owner, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with tests/db


def linked(
    sync: psycopg.Connection,
    document: Any,
    holder: str,
    row: uuid.UUID | None,
    concept: uuid.UUID,
    text: str = WORDING,
    **columns: Any,
) -> uuid.UUID:
    """A confirmed link of the row in the column ``holder``, read from ``text`` - of the one decomposition of
    the statement of that wording where no row is given."""
    if row is None:
        found = sync.execute(
            "SELECT d.id FROM decomposition d JOIN statement s ON s.id = d.statement_id"
            " WHERE d.document_id = %s AND s.verbatim = %s",
            (document.id, text),
        ).fetchone()
        assert found is not None
        row = found[0]
    values = {"text_hash": text_hash(text), "review_status_iri": CONFIRMED} | columns
    return add_link(sync, document.id, holder, row, concept, **values)


def iri(concept: uuid.UUID) -> str:
    return f"https://example.org/concept/{concept}"


def labels(rows: ConceptExportRows) -> list[str]:
    return sorted(concept.label for concept in rows.concepts)


async def test_an_unreviewed_link_is_not_exported_but_counted(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    told, waiting = add_concept(sync, None, "Licht"), add_concept(sync, None, "Farbe")
    proposal = add_concept(sync, document.id, "Volt")
    linked(sync, document, "node_id", top, told, "Optik")
    linked(sync, document, "node_id", top, waiting, "Optik", review_status_iri=PROPOSED)
    linked(sync, document, "decomposition_id", None, proposal)  # the link is decided on, its concept is not
    # nor is this one stated, though its concept is there by another
    linked(sync, document, "decomposition_id", None, told, "Sie prüfen.", review_status_iri=PROPOSED)
    # turned down, either of the two: nothing waits for a review
    linked(sync, document, "decomposition_id", None, told, review_status_iri=REJECTED)
    down = add_concept(sync, document.id, "Watt", review_status_iri=REJECTED)
    linked(sync, document, "decomposition_id", None, down)

    rows = await read_concepts(connection, document.id, SERVICE)

    assert rows.links == ((DOC + "/lf-1", "mentions", iri(told)),)
    assert [row.links for row in rows.decompositions] == [(), ()]
    assert (labels(rows), rows.unreviewed_links) == (["Licht"], 3)


async def test_a_merged_concept_is_named_by_its_target(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    target, between = add_concept(sync, None, "Licht"), add_concept(sync, None, "Lichtstrahl")
    proposal = add_concept(sync, document.id, "Lichter")
    content = add_concept(sync, None, "Strahl")
    linked(sync, document, "node_id", top, proposal, "Optik")
    linked(sync, document, "node_id", top, target, "Optik")  # the same by now: said once
    linked(
        sync, document, "decomposition_id", None, add_competency(sync, None, content), relation="expresses"
    )
    for source, into in ((proposal, between), (between, target), (content, target)):
        merge(sync, source, into, uuid.uuid4())

    rows = await read_concepts(connection, document.id, SERVICE)

    assert rows.links == ((DOC + "/lf-1", "mentions", iri(target)),)
    # a confirmed competency keeps the content it was confirmed with; what that was merged into is named
    [competency] = [concept for concept in rows.concepts if concept.concept_class == "competency"]
    assert competency.content == iri(target)
    assert labels(rows) == ["Licht", "Stromstärke anwenden"]
    assert rows.unreviewed_links == 0


async def test_an_addressee_changed_since_takes_the_competency_out(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    target = await decomposed(connection, document, WORDING, MEASURE)
    content = add_concept(sync, None, "Stromstärke")
    competency = add_competency(sync, None, content)
    linked(sync, document, "decomposition_id", None, content)
    linked(sync, document, "decomposition_id", None, competency, relation="expresses")
    (revision,) = await one(connection, "SELECT revision FROM statement WHERE id = %s", target)
    teachers = {"addressees": [CV + "addr_educator"]}
    assert await edit_statement(connection, owner(document), target, revision, teachers)
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)

    rows = await read_concepts(connection, document.id, SERVICE)

    assert [row.links for row in rows.decompositions] == [(("mentions", iri(content)),)]
    assert (labels(rows), rows.unreviewed_links) == (["Stromstärke"], 0)


async def test_what_is_rejected_or_out_of_date_stays_out_with_its_links(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    concept = add_concept(sync, None, "Licht")
    for text in (WORDING, "Sie prüfen."):
        linked(sync, document, "decomposition_id", None, concept, text)
    [first, second] = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    sync.execute("UPDATE decomposition SET review_status_iri = %s WHERE id = %s", (REJECTED, first.id))
    sync.execute(
        "UPDATE decomposition SET text_hash = %s WHERE id = %s", (text_hash("Sie wogen."), second.id)
    )

    rows = await read_concepts(connection, document.id, SERVICE)

    assert (rows.decompositions, rows.concepts, rows.unreviewed_links) == ((), (), 0)


async def test_the_link_of_a_title_read_otherwise_stays_out(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    linked(sync, document, "node_id", top, add_concept(sync, None, "Licht"), "Optik I")

    assert (await read_concepts(connection, document.id, SERVICE)).links == ()


async def test_a_statement_s_own_link_is_named_by_the_statement(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await frozen(connection, document)
    concept = add_concept(sync, None, "Licht")
    linked(sync, document, "statement_id", await statement_id(connection, document.id, WORDING), concept)

    rows = await read_concepts(connection, document.id, SERVICE)
    assert rows.links == ((DOC + "/lf-1/s-1", "mentions", iri(concept)),)


async def test_what_is_broader_is_followed_up_and_no_proposal_is_named(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    other = add_document(sync, add_conversion(sync, b"\x07" * 32))  # someone else's, private
    leaf, middle, merged, highest = (add_concept(sync, None, label) for label in ("a", "b", "b2", "c"))
    own, foreign = add_concept(sync, document.id, "eigen"), add_concept(sync, other, "fremd")
    above_foreign = add_concept(sync, None, "darüber")
    beside = add_concept(sync, None, "nicht gebraucht")
    pairs = ((leaf, merged), (middle, highest), (leaf, own), (leaf, foreign), (foreign, above_foreign),
             (beside, leaf))  # fmt: skip
    for concept, broader in pairs:
        sync.execute("INSERT INTO concept_broader VALUES (%s, %s)", (concept, broader))
    merge(sync, merged, middle, uuid.uuid4())
    linked(sync, document, "node_id", top, leaf, "Optik")

    rows = await read_concepts(connection, document.id, SERVICE)

    assert {concept.label: concept.broader for concept in rows.concepts} == {
        "a": (iri(middle),), "b": (iri(highest),), "c": (),
    }  # fmt: skip


async def test_concepts_a_merge_made_broader_than_each_other_say_neither(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await frozen(connection, document)
    low, high, merged, highest = (add_concept(sync, None, label) for label in ("a", "b", "a2", "c"))
    for concept, broader in ((low, high), (high, merged), (high, highest)):
        sync.execute("INSERT INTO concept_broader VALUES (%s, %s)", (concept, broader))
    merge(sync, merged, low, uuid.uuid4())
    linked(sync, document, "node_id", top, low, "Optik")

    rows = await read_concepts(connection, document.id, SERVICE)

    assert {concept.label: concept.broader for concept in rows.concepts} == {
        "a": (), "b": (iri(highest),), "c": (),
    }  # fmt: skip


async def test_a_wording_given_up_is_not_published(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    # the first label came from a document of someone else's; the editors renamed the concept
    top = await frozen(connection, document)
    concept = add_concept(sync, None, "Lichtlein im Heft")
    names = [ConceptLabel("Licht", "alt"), ConceptLabel("Leuchten", "alt"),
             ConceptLabel("Lampe", "ambiguous"), ConceptLabel("Kerze", "context"),
             ConceptLabel("Gewicht", "counter")]  # fmt: skip
    await edit_concept(connection, concept, 1, {"label": "Licht", "labels": names})
    assert await one(
        connection, "SELECT label FROM concept_label WHERE concept_id = %s AND role = 'hidden'", concept
    ) == ("Lichtlein im Heft",)
    linked(sync, document, "node_id", top, concept, "Optik")

    [stated] = (await read_concepts(connection, document.id, SERVICE)).concepts

    # nor is the label itself an alternative to it
    assert (stated.label, stated.alternatives) == ("Licht", (("Leuchten", "de"),))


async def test_the_rows_and_their_counts_are_of_one_snapshot(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # the link is confirmed between two of the reading's queries: the editors go on beside it
    top = await frozen(connection, document)
    concept = add_concept(sync, None, "Licht")
    link = linked(sync, document, "node_id", top, concept, "Optik", review_status_iri=PROPOSED)
    # an alignment too, of a concept that is linked already
    known = add_concept(sync, None, "Farbe")
    linked(sync, document, "node_id", top, known, "Optik")
    alignment = add_alignment(sync, known)
    original = concepts_rows.interpreted

    async def reviewed_meanwhile(*args: Any) -> AsyncIterator[Any]:
        sync.execute("UPDATE concept_link SET review_status_iri = %s WHERE id = %s", (CONFIRMED, link))
        sync.execute("UPDATE alignment SET review_status_iri = %s WHERE id = %s", (CONFIRMED, alignment))
        async for row in original(*args):
            yield row

    with monkeypatch.context() as patched:
        patched.setattr(concepts_rows, "interpreted", reviewed_meanwhile)
        before = await read_concepts(connection, document.id, SERVICE)
    after = await read_concepts(connection, document.id, SERVICE)

    assert (len(before.links), labels(before), before.unreviewed_links) == (1, ["Farbe"], 1)
    assert (before.alignments.stated, before.alignments.unreviewed) == ((), 1)
    assert (len(after.links), labels(after), after.unreviewed_links) == (2, ["Farbe", "Licht"], 0)
    assert (len(after.alignments.stated), after.alignments.unreviewed) == (1, 0)


async def test_a_large_document_is_read_in_batches_between_which_the_loop_turns(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # counted, not timed: what one turn of the loop fetches and makes, of each kind
    await frozen(connection, document)
    for n in range(4):
        concept = add_concept(sync, None, f"Licht {n}")
        for text in (WORDING, "Sie prüfen."):
            linked(sync, document, "decomposition_id", None, concept, text)
    monkeypatch.setattr(interpretations, "BATCH", 1)
    turn, handled = 0, Counter[tuple[str, int]]()

    async def turning() -> None:
        nonlocal turn
        while True:
            turn += 1
            await asyncio.sleep(0)

    def counted(module: Any, name: str) -> None:
        made: Callable[..., Any] = getattr(module, name)

        def make(*args: Any, **kwargs: Any) -> Any:
            handled[name, turn] += 1
            return made(*args, **kwargs)

        monkeypatch.setattr(module, name, make)

    counted(interpretations, "LinkRow")
    counted(interpretations, "DecompositionRow")
    counted(concepts_rows, "StatedDecomposition")
    ticker = asyncio.create_task(turning())
    try:
        rows = await read_concepts(connection, document.id, SERVICE)
    finally:
        ticker.cancel()

    assert [len(row.links) for row in rows.decompositions] == [4, 4]
    kinds = Counter(name for name, _ in handled.elements())
    assert kinds == {"LinkRow": 8, "DecompositionRow": 2, "StatedDecomposition": 2}
    assert max(handled.values()) == 1, handled


async def test_a_batch_is_of_the_rows_asked_for_at_most(
    connection: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(interpretations, "BATCH", 3)
    cursor = await connection.execute("SELECT generate_series(1, 7)")

    read = [[number for (number,) in batch] async for batch in interpretations.in_batches(cursor)]

    assert read == [[1, 2, 3], [4, 5, 6], [7]]


async def test_a_draft_is_none_to_export(connection: psycopg.AsyncConnection, document: Any) -> None:
    await ready(connection, document)

    with pytest.raises(DocumentError):
        await read_concepts(connection, document.id, SERVICE)
