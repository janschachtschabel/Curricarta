"""What N1 reads of a document's statements, written and read back (app/db/decompositions.py,
app/db/interpretations.py; plan M3b B2): a new run replaces what nobody decided on, and a statement
decomposed, decided on or without anything to decompose is not asked again. Links: test_concept_links.py."""

import asyncio
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, get_args

import psycopg
import pytest
from psycopg import sql

from app.db.concept_links import LEARNERS, Holder, NewLink, add_links
from app.db.decompositions import (
    _COUNT_DUE,
    _DUE,
    NewDecomposition,
    asking,
    due_statements,
    empty_answer,
    replace_decompositions,
)
from app.db.freezing import freeze
from app.db.interpretation_next import NextKind, next_query
from app.db.interpretation_status import _TITLES
from app.db.interpretations import interpretation_of
from app.db.nodes import write_subtree
from app.db.runs import RunStart, finish_run, stage_iri, start_run, x5_owed
from app.db.source_queries import SERVICE
from app.db.statement_editing import edit_statement
from app.domain.wording import text_hash
from app.exports.kern_child import turtle
from app.exports.kern_rows import read_document
from tests.db.concept_rows import OP, add_concept
from tests.db.l1 import add_conversion, add_document
from tests.db.test_editing import document, one
from tests.db.test_freeze import BASE, checked, ready
from tests.db.test_nodes import CV, connection, node, owner, statement, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

CONFIRMED, REJECTED, PROPOSED = CV + "rev_confirmed", CV + "rev_rejected", CV + "rev_proposed"
MEASURE = NewDecomposition(
    action_text="messen",
    object_text="Stromstärken",
    operator_iri=OP + "anwenden",
    confidence=Decimal("0.9"),
)
WORDING = "Sie messen."


@dataclass(frozen=True)
class Copy:
    id: uuid.UUID  # what the helpers here read of a document
    owner_id: uuid.UUID


@pytest.fixture
def sync(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, autocommit=True) as opened:
        yield opened


async def a_run(connection: psycopg.AsyncConnection, document: Any) -> uuid.UUID:
    return await start_run(connection, RunStart(document.id, None, None, "N1", None, None, None, None))


async def statement_id(connection: psycopg.AsyncConnection, document_id: Any, verbatim: str) -> uuid.UUID:
    (found,) = await one(
        connection,
        "SELECT id FROM statement WHERE document_id = %s AND verbatim = %s",
        document_id,
        verbatim,
    )
    assert isinstance(found, uuid.UUID)
    return found


async def decomposed(
    connection: psycopg.AsyncConnection, document: Any, verbatim: str, *made: NewDecomposition
) -> uuid.UUID:
    """The statement of the document decomposed by a run into ``made``; its id."""
    target = await statement_id(connection, document.id, verbatim)
    run = await a_run(connection, document)
    written = await replace_decompositions(connection, document.id, run, target, text_hash(verbatim), made)
    assert written == len(made)
    return target


def mentions(holder: Holder, concept: uuid.UUID, text: str, **columns: Any) -> NewLink:
    values: dict[str, Any] = {"origin": CV + "orig_model", "method": CV + "meth_llmChoice"} | columns
    return NewLink(holder, "mentions", concept, text_hash(text), **values)


async def due(connection: psycopg.AsyncConnection, document: Any) -> list[str]:
    return [found.verbatim for found in await due_statements(connection, document.id)]


async def actions(connection: psycopg.AsyncConnection, document: Any) -> list[str | None]:
    read = await interpretation_of(connection, document.id, SERVICE)
    return [found.action_text for found in read.decompositions]


async def reworded(connection: psycopg.AsyncConnection, document: Any, target: uuid.UUID, to: str) -> None:
    (revision,) = await one(connection, "SELECT revision FROM statement WHERE id = %s", target)
    assert await edit_statement(connection, owner(document), target, revision, {"verbatim": to})


async def test_a_decomposition_is_read_back_as_it_was_written(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    whole = NewDecomposition(
        action_text="wählen … aus", object_text=None, operator_iri=None, condition_text="im Team",
        quality_criterion="sachgerecht", development_qualifier="zunehmend", autonomy=CV + "aut_guided",
        knowledge_type=CV + "kt_factual", checks=("object_not_verbatim", "lemma_unknown"),
        confidence=Decimal("0.4"),
    )  # fmt: skip
    target = await decomposed(connection, document, WORDING, MEASURE, whole)
    first = (await interpretation_of(connection, document.id, SERVICE)).decompositions[0]
    concept = add_concept(sync, document.id)
    holder = Holder("decomposition", first.id)

    assert await add_links(
        connection, document.id, [mentions(holder, concept, WORDING, mention_text="Strom", candidate_rank=2)]
    ) == 1  # fmt: skip

    read = await interpretation_of(connection, document.id, SERVICE)
    measure, choose = read.decompositions
    assert (measure.statement_id, measure.position, choose.position) == (target, 1, 2)
    assert (measure.action_text, measure.object_text, measure.operator_iri) == (
        "messen", "Stromstärken", OP + "anwenden",
    )  # fmt: skip
    assert (choose.condition_text, choose.quality_criterion, choose.development_qualifier) == (
        "im Team", "sachgerecht", "zunehmend",
    )  # fmt: skip
    assert (choose.object_text, choose.autonomy, choose.knowledge_type, choose.checks, choose.confidence) == (
        None, whole.autonomy, whole.knowledge_type, whole.checks, Decimal("0.4"),
    )  # fmt: skip
    assert (measure.origin, measure.review_status, measure.revision, measure.stale, measure.applies) == (
        CV + "orig_model", PROPOSED, 1, False, True,
    )  # fmt: skip
    (link,) = measure.links
    assert (link.holder, link.relation, link.concept_id, link.mention_text, link.candidate_rank) == (
        holder, "mentions", concept, "Strom", 2,
    )  # fmt: skip
    assert (link.review_status, link.revision, link.stale, link.applies) == (PROPOSED, 1, False, True)
    assert (choose.links, read.links) == ((), ())


@pytest.mark.parametrize(
    "said",
    [{"action_text": " "}, {"action_text": "a\0b"}, {"object_text": ""}, {"condition_text": "x" * 20_001}],
    ids=["no action", "a NUL", "a blank object", "too long"],
)
def test_a_text_the_table_keeps_not_is_no_decomposition(said: dict[str, Any]) -> None:
    # so the answer's reader drops one entry, and no batch fails on it
    with pytest.raises(ValueError):
        NewDecomposition(**{"action_text": "messen", "object_text": "Strom"} | said)


async def test_a_new_run_replaces_what_nobody_decided_on(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    await decomposed(connection, document, WORDING, MEASURE, MEASURE)

    await decomposed(connection, document, WORDING, NewDecomposition("prüfen", "Strom"))

    assert await actions(connection, document) == ["prüfen"]


@pytest.mark.parametrize(
    ("table", "column", "value"),
    [
        ("decomposition", "review_status_iri", CONFIRMED),
        ("decomposition", "review_status_iri", REJECTED),
        ("decomposition", "origin_iri", CV + "orig_human"),
        ("concept_link", "review_status_iri", REJECTED),
        ("concept_link", "origin_iri", CV + "orig_human"),
    ],
    ids=["confirmed", "rejected", "written", "link rejected", "link set"],
)
async def test_a_decision_of_a_person_outlives_a_new_run(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    table: str,
    column: str,
    value: str,
) -> None:
    await ready(connection, document)
    target = await decomposed(connection, document, WORDING, MEASURE, MEASURE)
    first = (await interpretation_of(connection, document.id, SERVICE)).decompositions[0]
    concept = add_concept(sync, document.id)
    await add_links(connection, document.id, [mentions(Holder("decomposition", first.id), concept, WORDING)])
    # one row of the statement's is enough
    await connection.execute(
        f"UPDATE {table} SET {column} = %s WHERE id = (SELECT max(id::text)::uuid FROM {table})",  # noqa: S608
        (value,),
    )
    before = await interpretation_of(connection, document.id, SERVICE)
    run = await a_run(connection, document)

    made = await replace_decompositions(
        connection, document.id, run, target, text_hash(WORDING), [NewDecomposition("prüfen", "Strom")]
    )

    assert made == 0
    assert await interpretation_of(connection, document.id, SERVICE) == before

    # nor is it asked again once it reads otherwise, to be paid for and thrown away each time: it is
    # stale, and is due when the decision is taken back
    await reworded(connection, document, target, "Sie messen genau.")
    assert await due(connection, document) == ["Sie prüfen."]
    assert all(
        found.stale for found in (await interpretation_of(connection, document.id, SERVICE)).decompositions
    )
    await connection.execute(
        f"UPDATE {table} SET review_status_iri = %s, origin_iri = %s",  # noqa: S608
        (PROPOSED, CV + "orig_model"),
    )
    assert await due(connection, document) == ["Sie messen genau.", "Sie prüfen."]


@pytest.mark.parametrize("change", ["reworded", "gone", "of another kind", "rejected", "of another document"])
async def test_a_statement_that_reads_otherwise_takes_no_decomposition(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, change: str
) -> None:
    await ready(connection, document)
    target = await statement_id(connection, document.id, WORDING)
    run = await a_run(connection, document)
    of = document.id
    if change == "reworded":
        await reworded(connection, document, target, "Sie messen genau.")
    if change == "gone":
        await connection.execute("DELETE FROM statement WHERE id = %s", (target,))
    if change == "of another kind":
        await connection.execute(
            "UPDATE statement SET statement_kind_iri = %s WHERE id = %s", (CV + "kind_content", target)
        )
    if change == "rejected":
        await connection.execute(
            "UPDATE statement SET review_status_iri = %s WHERE id = %s", (REJECTED, target)
        )
    if change == "of another document":
        of = add_document(sync, add_conversion(sync, b"\x05" * 32))

    made = await replace_decompositions(connection, of, run, target, text_hash(WORDING), [MEASURE])

    assert made is None
    assert await actions(connection, document) == []


async def test_what_is_due_is_named_in_the_document_s_order_with_its_place(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await write_subtree(connection, document.id, node(
        code="1", original_title="Optik",
        children=(node("fn_unit", original_title="Licht", statements=(
            statement("Sie prüfen."), statement("Linsen", kind=CV + "kind_content"),
            statement("Sie sollen.", kind=CV + "kind_standard"),
            statement("Verworfen.", review_status=REJECTED),
        )),),
        statements=(statement(WORDING, kind=CV + "kind_developmentGoal"),),
    ))  # fmt: skip

    found = await due_statements(connection, document.id)

    assert [(each.verbatim, each.kind, each.path) for each in found] == [
        (WORDING, "developmentGoal", ("Optik",)),
        ("Sie prüfen.", "learningOutcome", ("Optik", "Licht")),
        ("Sie sollen.", "standard", ("Optik", "Licht")),
    ]
    assert found[0].text_hash == text_hash(WORDING)
    assert found[0].statement_id == await statement_id(connection, document.id, WORDING)


async def test_a_statement_is_due_until_it_is_decomposed_as_it_reads(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    assert await due(connection, document) == [WORDING, "Sie prüfen."]

    target = await decomposed(connection, document, WORDING, MEASURE)
    assert await due(connection, document) == ["Sie prüfen."]

    await reworded(connection, document, target, "Sie messen genau.")
    assert await due(connection, document) == ["Sie messen genau.", "Sie prüfen."]
    assert [
        each.stale for each in (await interpretation_of(connection, document.id, SERVICE)).decompositions
    ] == [True]


async def test_an_empty_answer_is_not_asked_again(connection: psycopg.AsyncConnection, document: Any) -> None:
    await ready(connection, document)
    target = await decomposed(connection, document, WORDING)  # nothing to decompose
    assert await due(connection, document) == [WORDING, "Sie prüfen."]
    # what the second stage says is empty is nothing to link, a count or a list: not the first stage's
    for empty in (3, [empty_answer(target, text_hash(WORDING))]):
        linking = await a_run(connection, document)
        await finish_run(connection, linking, "done", {"part": "link", "empty": empty})
    assert await due(connection, document) == [WORDING, "Sie prüfen."]

    # however the run ended: what it was told it was told
    run = await a_run(connection, document)
    result = {"part": "decompose", "empty": [empty_answer(target, text_hash(WORDING))]}
    await finish_run(connection, run, "budget_exhausted", result)
    assert await due(connection, document) == ["Sie prüfen."]

    await reworded(connection, document, target, "Sie messen genau.")
    assert await due(connection, document) == ["Sie messen genau.", "Sie prüfen."]


async def test_two_runs_at_once_leave_one_set_of_decompositions(
    url: str, connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    target = await statement_id(connection, document.id, WORDING)
    first, second = await a_run(connection, document), await a_run(connection, document)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        async with other.transaction():
            await replace_decompositions(
                other, document.id, first, target, text_hash(WORDING), [MEASURE, MEASURE]
            )
            waiting = asyncio.create_task(
                replace_decompositions(connection, document.id, second, target, text_hash(WORDING), [MEASURE])
            )
            await waiting_for_a_lock(watcher, connection.info.backend_pid)
        assert await waiting == 1

    assert await actions(connection, document) == ["messen"]


async def test_an_interpretation_leaves_the_kern_export_as_it_was(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)

    before = turtle(await read_document(connection, document.id, SERVICE))

    await decomposed(connection, document, WORDING, MEASURE)
    await add_links(
        connection, document.id, [mentions(Holder("node", top), add_concept(sync, document.id), "Optik")]
    )
    await finish_run(connection, await a_run(connection, document), "done", {"part": "decompose"})

    assert turtle(await read_document(connection, document.id, SERVICE)) == before
    assert await x5_owed(connection, document.id) is False


async def test_what_the_runs_say_is_read_once_for_all_statements(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # looked into for each statement, the runs' results took over 25 s for 1,500 statements: kept apart, they
    # are a step of their own in the plan
    cursor = await connection.execute(
        sql.SQL("EXPLAIN ") + sql.SQL(_DUE),
        asking(document.id) | {"stage": stage_iri("N1")},
    )

    assert "CTE empty" in [str(line).strip() for (line,) in await cursor.fetchall()]


async def test_the_notes_are_not_compared_with_each_statement(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # 1,500 notes took seconds of every look at the status, joined to the statements or looked into for each:
    # their wording is a key to group by, and no condition of a step of the plan
    cursor = await connection.execute(
        sql.SQL("EXPLAIN ") + sql.SQL(_COUNT_DUE), asking(document.id) | {"stage": stage_iri("N1")}
    )
    plan = [str(line).strip() for (line,) in await cursor.fetchall()]

    conditions = [line for line in plan if re.match(r".*(Filter|Cond):", line)]
    compared = {name for line in conditions for name in re.findall(r"(\w+)\W*text_hash", line)}
    assert compared == {"d", "s"}  # a decomposition's own with its statement's


@pytest.mark.parametrize("kind", get_args(NextKind))
async def test_the_way_finds_the_statements_by_their_node(
    connection: psycopg.AsyncConnection, document: Any, kind: NextKind
) -> None:
    # found by the document, all its statements were gone through for each of its nodes, as the titles below
    for way in ("hashjoin", "mergejoin", "seqscan"):
        await connection.execute(sql.SQL("SET {} = off").format(sql.Identifier(f"enable_{way}")))
    given: dict[str, Any] = {"after": None, "titles": [], "learners": LEARNERS, "stage": stage_iri("N1")}
    query = next_query(kind, back=False)
    cursor = await connection.execute(sql.SQL("EXPLAIN ") + sql.SQL(query), asking(document.id) | given)
    plan = [str(line).strip() for (line,) in await cursor.fetchall()]

    assert any(re.fullmatch(r"Index Cond: \(node_id = \w+\.id\)", line) for line in plan)


async def test_the_links_of_a_title_are_found_by_its_node(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # found by the document, all its links were gone through for each of its nodes where the statistics were
    # older than the document: here a plan that compares row by row is all there is
    for way in ("hashjoin", "mergejoin", "seqscan"):
        await connection.execute(sql.SQL("SET {} = off").format(sql.Identifier(f"enable_{way}")))
    cursor = await connection.execute(sql.SQL("EXPLAIN ") + sql.SQL(_TITLES), asking(document.id))
    plan = [str(line).strip() for (line,) in await cursor.fetchall()]

    assert any("concept_link_once" in line for line in plan)
    assert not any("concept_link_of_document" in line or "l.document_id" in line for line in plan)
