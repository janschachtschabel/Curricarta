"""A repair keeps the statements the editors named elsewhere without touching them (plan M3a I, J): one a rule
links, one an assessment assesses, one whose interpretation a person decided on - none counts the statement's
revision -, as it keeps one they changed (app/pipeline/x6_unit.py); and it is told not to bring them again
(app/pipeline/x6_units.py)."""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.db.assessments import add_assessment
from app.db.concept_links import Holder, HolderKind, NewLink, add_links
from app.db.decompositions import NewDecomposition, replace_decompositions
from app.db.findings import Finding, add_findings
from app.db.interpretation_review import InterpretationItem, review_interpretation, set_link
from app.db.rules import edit_rule
from app.db.runs import RunStart, start_run
from app.db.source_queries import Reader
from app.domain.assessments import AssessmentDraft
from app.pipeline.x6_unit import Rewritten, rewrite_unit
from app.pipeline.x6_units import repairable_units
from tests.db.concept_rows import add_concept
from tests.db.test_freeze_naming import framed
from tests.pipeline.n1_link_support import sync
from tests.pipeline.test_run import CV, rows, setup
from tests.pipeline.test_x4_unit import read, statement, statements_of
from tests.pipeline.test_x6_unit import written

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup", "sync"]  # the fixtures


async def named_by(connection: psycopg.AsyncConnection, document: Any, node: UUID, kind: str) -> UUID:
    """The statement "Aussage alt", linked by a rule or assessed by an assessment of the document."""
    await connection.execute(
        "UPDATE extraction_run SET outcome = 'done', finished_at = now() WHERE document_id = %s"
        " AND stage_iri = %s",
        (document.id, CV + "stage_X4"),
    )  # X4 done: the tree is the editors' to change
    ((said,),) = await rows(connection, "SELECT id FROM statement WHERE verbatim = 'Aussage alt'")
    reader = Reader(document.owner_id, sees_all=False)
    if kind == "rule":
        rule = await framed(connection, document.id)
        content = '{"verbatim": "Die Schule wählt.", "ruleKind": "selection"}'
        await connection.execute("UPDATE frame_part SET content = %s WHERE id = %s", (content, rule))
        assert await edit_rule(connection, reader, rule, 1, {"options": [said]}) == 2
    else:
        draft = AssessmentDraft(node, CV + "ak_exam", targets=(said,))
        assert await add_assessment(connection, reader, document.id, draft) is not None
    assert await rows(connection, "SELECT revision FROM statement WHERE verbatim = 'Aussage alt'") == [(1,)]
    return UUID(str(said))


@pytest.mark.parametrize(("kind", "table"), [("rule", "rule_link"), ("assessment", "assessment_target")])
async def test_a_repair_keeps_a_statement_a_rule_links_or_an_assessment_assesses(
    setup: Any, kind: str, table: str
) -> None:
    _, connection = setup
    document, job, node, x6, unit = await written(connection)
    said = await named_by(connection, document, node, kind)

    made = await rewrite_unit(connection, job, document, unit, read(statement("Neu")), run_id=x6)

    assert made == Rewritten(statements=1, dropped=0)
    assert [verbatim for _, _, verbatim, _ in await statements_of(connection, document)] == [
        "Aussage alt", "Neu",
    ]  # fmt: skip
    kept = await connection.execute(
        psycopg.sql.SQL("SELECT statement_id FROM {}").format(psycopg.sql.Identifier(table))
    )
    assert await kept.fetchall() == [(said,)]


async def _confirmed(connection: psycopg.AsyncConnection, document: UUID, kind: Any, row: UUID) -> None:
    seen = InterpretationItem(kind, row, 1)
    await review_interpretation(connection, document, [seen], CV + "rev_confirmed")


async def _rejected(connection: psycopg.AsyncConnection, document: UUID, kind: Any, row: UUID) -> None:
    seen = InterpretationItem(kind, row, 1)
    await review_interpretation(connection, document, [seen], CV + "rev_rejected")


async def _taken_back(connection: psycopg.AsyncConnection, document: UUID, kind: Any, row: UUID) -> None:
    await _confirmed(connection, document, kind, row)
    await review_interpretation(connection, document, [InterpretationItem(kind, row, 2)], CV + "rev_proposed")


async def _undecided(connection: psycopg.AsyncConnection, document: UUID, kind: Any, row: UUID) -> None:
    """Nobody saw it yet."""


async def interpreted(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any, wording: str, run: UUID
) -> dict[str, UUID]:
    """The statement of this wording as the model read it: of content, linked itself; else decomposed, with
    the decomposition linked."""
    ((said, hashed, kind),) = await rows(
        connection, "SELECT id, text_hash, statement_kind_iri FROM statement WHERE verbatim = %s", wording
    )
    of, holder = "statement", said
    found: dict[str, UUID] = {}
    if kind != CV + "kind_content":
        new = NewDecomposition("Erklären", "alt")
        assert await replace_decompositions(connection, document.id, run, said, hashed, [new]) == 1
        ((holder,),) = await rows(connection, "SELECT id FROM decomposition WHERE statement_id = %s", said)
        of, found["decomposition"] = "decomposition", holder
    kinds: dict[str, HolderKind] = {"statement": "statement", "decomposition": "decomposition"}
    concept = add_concept(sync, None, f"Zu {wording}")
    link = NewLink(
        Holder(kinds[of], holder), "mentions", concept, hashed,
        origin=CV + "orig_model", method=CV + "meth_llmChoice",
    )  # fmt: skip
    assert await add_links(connection, document.id, [link]) == 1
    ((found["concept_link"],),) = await rows(
        connection, "SELECT id FROM concept_link WHERE concept_id = %s", concept
    )
    return found


Decide = Callable[[psycopg.AsyncConnection, UUID, Any, UUID], Awaitable[None]]


@pytest.mark.parametrize(
    ("wording", "kind", "decide", "stays"),
    [
        ("Erklären alt", "decomposition", _confirmed, True),
        ("Erklären alt", "decomposition", _rejected, True),
        ("Erklären alt", "concept_link", _confirmed, True),
        ("Erklären alt", "concept_link", _rejected, True),
        ("Licht alt", "concept_link", _confirmed, True),
        ("Licht alt", "concept_link", _rejected, True),
        ("Erklären alt", "decomposition", _undecided, False),
        ("Erklären alt", "decomposition", _taken_back, False),
        ("Licht alt", "concept_link", _undecided, False),
        ("Licht alt", "concept_link", _taken_back, False),
    ],
)
async def test_a_repair_keeps_a_statement_whose_interpretation_a_person_decided_on(
    setup: Any, sync: psycopg.Connection, wording: str, kind: str, decide: Decide, stays: bool
) -> None:
    _, connection = setup
    document, job, _, x6, unit = await written(connection)
    read_as = await interpreted(connection, sync, document, wording, x6)
    await decide(connection, document.id, kind, read_as[kind])

    made = await rewrite_unit(
        connection, job, document, unit, read(statement(wording), statement("Neu")), run_id=x6
    )

    # the answer's wording is written anew where the statement goes, left out where it stays
    assert made == (Rewritten(1, 1) if stays else Rewritten(2, 0))
    assert [verbatim for _, _, verbatim, _ in await statements_of(connection, document)] == [wording, "Neu"]
    left = await rows(connection, "SELECT id FROM decomposition UNION ALL SELECT id FROM concept_link")
    assert {row for (row,) in left} == (set(read_as.values()) if stays else set())


@pytest.mark.parametrize("wording", ["Erklären alt", "Licht alt"])
async def test_a_repair_keeps_a_statement_a_person_linked_by_hand(
    setup: Any, sync: psycopg.Connection, wording: str
) -> None:
    _, connection = setup
    document, job, _, x6, unit = await written(connection)
    read_as = await interpreted(connection, sync, document, wording, x6)
    ((holder, of),) = await rows(
        connection,
        "SELECT coalesce(decomposition_id, statement_id), decomposition_id IS NULL FROM concept_link",
    )
    chosen = Holder("statement" if of else "decomposition", holder)
    by_hand = await set_link(
        connection, document.id, chosen, add_concept(sync, None, "Von Hand"), replaces=None
    )

    await rewrite_unit(connection, job, document, unit, read(statement("Neu")), run_id=x6)

    left = await rows(connection, "SELECT id FROM concept_link")
    assert {row for (row,) in left} == {read_as["concept_link"], by_hand.id}


async def _points_to(connection: psycopg.AsyncConnection, wording: str, targets: list[int]) -> None:
    await connection.execute(
        "UPDATE statement SET details = details || %s WHERE verbatim = %s",
        (Jsonb({"targetsContent": targets}), wording),
    )


async def _held(connection: psycopg.AsyncConnection, sync: psycopg.Connection, how: str, *of: Any) -> None:
    """ "Erklären alt" held: by a decision on its decomposition, by an edit, or by a rule that links it."""
    document, node, x6 = of
    if how == "decided":
        read_as = await interpreted(connection, sync, document, "Erklären alt", x6)
        await _confirmed(connection, document.id, "decomposition", read_as["decomposition"])
    elif how == "edited":
        await connection.execute("UPDATE statement SET revision = 2 WHERE verbatim = 'Erklären alt'")
    else:
        await connection.execute("UPDATE statement SET verbatim = 'x' WHERE verbatim = 'Aussage alt'")
        await connection.execute("UPDATE statement SET verbatim = 'Aussage alt' WHERE position = 2")
        await named_by(connection, document, node, how)
        await connection.execute("UPDATE statement SET verbatim = 'Erklären alt' WHERE position = 2")


async def _lost(connection: psycopg.AsyncConnection) -> list[tuple[Any, ...]]:
    return await rows(
        connection,
        "SELECT s.verbatim, f.severity, f.details FROM validation_finding f"
        " JOIN statement s ON s.id = f.focus_id WHERE f.rule = 'x6.target_lost'",
    )


@pytest.mark.parametrize("how", ["decided", "edited", "rule"])
async def test_a_kept_statement_points_to_its_content_where_that_is_written_anew(
    setup: Any, sync: psycopg.Connection, how: str
) -> None:
    _, connection = setup
    document, job, node, x6, unit = await written(connection)
    await _points_to(connection, "Erklären alt", [9, 3])  # at 9 nothing stood before the repair
    await _held(connection, sync, how, document, node, x6)
    before = await rows(connection, "SELECT revision, updated_at FROM statement WHERE position = 2")

    answer = read(statement("Neu"), statement("Licht alt", kind="kind_content"))
    made = await rewrite_unit(connection, job, document, unit, answer, run_id=x6)

    assert (made.statements, made.targets_lost) == (2, 0)
    assert [(at, said, details) for _, at, said, details in await statements_of(connection, document)] == [
        (2, "Erklären alt", {"targetsContent": [9, 5]}),
        (4, "Neu", {}),
        (5, "Licht alt", {}),
    ]
    assert await rows(connection, "SELECT revision, updated_at FROM statement WHERE position = 2") == before
    assert await _lost(connection) == []


@pytest.mark.parametrize("kind", [None, "kind_learningOutcome"])
async def test_a_target_the_answer_lost_goes_and_is_told(
    setup: Any, sync: psycopg.Connection, kind: str | None
) -> None:
    # not in the answer, or no content there any more
    _, connection = setup
    document, job, node, x6, unit = await written(connection)
    await _points_to(connection, "Erklären alt", [3])
    await _held(connection, sync, "decided", document, node, x6)
    answer = read(statement("Neu"), *([statement("Licht alt", kind=kind)] if kind else []))

    made = await rewrite_unit(connection, job, document, unit, answer, run_id=x6)

    assert made.targets_lost == 1
    assert (await statements_of(connection, document))[0][2:] == ("Erklären alt", {})
    assert await _lost(connection) == [("Erklären alt", "info", {"lost": 1})]


async def test_a_target_goes_on_to_the_equal_content_that_is_held(
    setup: Any, sync: psycopg.Connection
) -> None:
    # two of one wording, the one pointed to untouched, the other confirmed: the answer brings it once
    _, connection = setup
    document, job, node, x6, unit = await written(connection)
    await connection.execute(
        "UPDATE statement SET (verbatim, text_hash, statement_kind_iri, subkind_iri, review_status_iri)"
        " = (SELECT verbatim, text_hash, statement_kind_iri, subkind_iri, %s FROM statement"
        " WHERE position = 3) WHERE position = 1",
        (CV + "rev_confirmed",),
    )
    await _points_to(connection, "Erklären alt", [1, 3])
    await _held(connection, sync, "decided", document, node, x6)

    answer = read(statement("Neu"), statement("Licht alt", kind="kind_content"))
    made = await rewrite_unit(connection, job, document, unit, answer, run_id=x6)

    assert made == Rewritten(statements=1, dropped=1)
    assert [(at, said, details) for _, at, said, details in await statements_of(connection, document)] == [
        (1, "Licht alt", {}),
        (2, "Erklären alt", {"targetsContent": [1]}),
        (4, "Neu", {}),
    ]


async def test_a_wording_held_once_is_left_out_once(setup: Any) -> None:
    _, connection = setup
    document, job, _, x6, unit = await written(connection)
    await connection.execute(
        "UPDATE statement SET (verbatim, text_hash) = (SELECT verbatim, text_hash FROM statement"
        " WHERE position = 3) WHERE position = 1"
    )
    await connection.execute(
        "UPDATE statement SET review_status_iri = %s WHERE position = 3", (CV + "rev_confirmed",)
    )
    twice = statement("Licht alt", kind="kind_content")

    made = await rewrite_unit(
        connection, job, document, unit, read(twice, twice, statement("Neu", targets=(0, 1))), run_id=x6
    )

    assert made == Rewritten(statements=2, dropped=1)
    assert [(at, said, details) for _, at, said, details in await statements_of(connection, document)] == [
        (3, "Licht alt", {}),
        (4, "Licht alt", {}),
        (5, "Neu", {"targetsContent": [3, 4]}),
    ]


async def test_a_statement_so_interpreted_is_none_a_repair_is_asked_for_and_is_told_to_the_model(
    setup: Any, sync: psycopg.Connection
) -> None:
    _, connection = setup
    document, _, _, x6, unit = await written(connection)
    x2 = await start_run(connection, RunStart(document.id, None, None, "X2", None, None, None, None))
    await connection.execute(
        "UPDATE extraction_run SET outcome = 'done', finished_at = now(), result = %s WHERE id = %s",
        (Jsonb({"packages": [unit.package.as_result()]}), x2),
    )
    read_as = await interpreted(connection, sync, document, "Erklären alt", x6)
    ((said,),) = await rows(connection, "SELECT id FROM statement WHERE verbatim = 'Erklären alt'")
    await add_findings(connection, document.id, x6, [Finding("t.rule", "violation", said, "Fehler")])
    assert len(await repairable_units(connection, document.id, None)) == 1

    await _confirmed(connection, document.id, "decomposition", read_as["decomposition"])
    assert await repairable_units(connection, document.id, None) == []

    ((other,),) = await rows(connection, "SELECT id FROM statement WHERE verbatim = 'Licht alt'")
    await add_findings(connection, document.id, x6, [Finding("t.rule", "violation", other, "Fehler")])
    [asked] = await repairable_units(connection, document.id, None)
    assert asked.kept == ("Erklären alt",)


@pytest.mark.parametrize("kind", ["rule", "assessment"])
async def test_a_statement_so_named_is_none_a_repair_is_asked_for_and_is_told_to_the_model(
    setup: Any, kind: str
) -> None:
    # a violation on it starts no repair that would keep it; one on another tells the model what stays
    _, connection = setup
    document, _, node, x6, unit = await written(connection)
    x2 = await start_run(connection, RunStart(document.id, None, None, "X2", None, None, None, None))
    await connection.execute(
        "UPDATE extraction_run SET outcome = 'done', finished_at = now(), result = %s WHERE id = %s",
        (Jsonb({"packages": [unit.package.as_result()]}), x2),
    )
    said = await named_by(connection, document, node, kind)
    await add_findings(connection, document.id, x6, [Finding("t.rule", "violation", said, "Fehler")])
    assert await repairable_units(connection, document.id, None) == []

    ((other,),) = await rows(connection, "SELECT id FROM statement WHERE verbatim = 'Licht alt'")
    await add_findings(connection, document.id, x6, [Finding("t.rule", "violation", other, "Fehler")])
    [asked] = await repairable_units(connection, document.id, None)

    assert [defect.wording for defect in asked.defects] == ["Licht alt"]
    assert asked.kept == ("Aussage alt",)
