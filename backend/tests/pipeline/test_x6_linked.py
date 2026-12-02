"""A repair keeps the statements the editors named elsewhere without touching them (plan M3a I, J): one a rule
links, one an assessment assesses - neither counts the statement's revision -, as it keeps one they changed
(app/pipeline/x6_unit.py); and it is told not to bring them again (app/pipeline/x6_units.py)."""

from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.db.assessments import add_assessment
from app.db.findings import Finding, add_findings
from app.db.rules import edit_rule
from app.db.runs import RunStart, start_run
from app.db.source_queries import Reader
from app.domain.assessments import AssessmentDraft
from app.pipeline.x6_unit import Rewritten, rewrite_unit
from app.pipeline.x6_units import repairable_units
from tests.db.test_freeze_naming import framed
from tests.pipeline.test_run import CV, rows, setup
from tests.pipeline.test_x4_unit import read, statement, statements_of
from tests.pipeline.test_x6_unit import written

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["setup"]  # the fixture, shared with test_run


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
