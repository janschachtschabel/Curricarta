"""How far a document is from its freeze (plan M4 A2, app/db/standing.py): the state the editors' list says is
what a freeze answers at that moment, for each of its reasons."""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from app.db.draft_copy import copy_document
from app.db.editing import DocumentFrozen, JobOpen, NotExtracted
from app.db.freezing import FreezeRefused, freeze
from app.db.runs import RunStart, finish_run, stage_iri, start_run
from app.db.standing import standing_of
from app.domain.standing import missing_of, state_of
from app.pipeline.x4_unit import UNIT_WITHOUT_NODE
from tests.db.test_editing import an_open_job, document
from tests.db.test_freeze import BASE, ready
from tests.db.test_nodes import CV, connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared

type Change = Callable[[psycopg.AsyncConnection, Any], Awaitable[object]]


def runs(query: str, **more: Any) -> Change:
    """A change by one statement, the document bound as ``id``."""

    async def change(connection: psycopg.AsyncConnection, document: Any) -> None:
        await connection.execute(query, {"id": document.id} | more)

    return change


def of_the_document(columns: str, **more: Any) -> Change:
    return runs(f"UPDATE document SET {columns} WHERE id = %(id)s", **more)  # noqa: S608 - the tests' own


def of_the_work(columns: str) -> Change:
    return runs(f"UPDATE work SET {columns} WHERE id = (SELECT work_id FROM document WHERE id = %(id)s)")  # noqa: S608


async def nothing(connection: psycopg.AsyncConnection, document: Any) -> None: ...


async def a_job(connection: psycopg.AsyncConnection, document: Any) -> None:
    await an_open_job(connection, document)


async def a_repair(connection: psycopg.AsyncConnection, document: Any) -> None:
    await start_run(connection, RunStart(document.id, None, None, "X6", None, None, None, None))


async def frozen_now(connection: psycopg.AsyncConnection, document: Any) -> None:
    await freeze(connection, document.id, BASE, accept_violations=False)


NOT_READ = runs("DELETE FROM extraction_run WHERE document_id = %(id)s AND stage_iri = %(x4)s",
                x4=stage_iri("X4"))  # fmt: skip
NOT_CHECKED = runs("DELETE FROM extraction_run WHERE document_id = %(id)s AND stage_iri = %(x5)s",
                   x5=stage_iri("X5"))  # fmt: skip


async def neither_checked_nor_edited(connection: psycopg.AsyncConnection, document: Any) -> None:
    await NOT_CHECKED(connection, document)
    await of_the_document("edited_at = NULL")(connection, document)


OLDER_GRAPH = runs("UPDATE extraction_run SET graph_version = 1 WHERE document_id = %(id)s"
                   " AND stage_iri = %(x5)s", x5=stage_iri("X5"))  # fmt: skip
A_VIOLATION = runs(
    "INSERT INTO validation_finding (id, document_id, rule, severity, focus_id, message)"
    " VALUES (gen_random_uuid(), %(id)s, 'shacl.NodeShape', 'violation', %(id)s, 'Verstoß')"
)
A_WARNING = runs(
    "INSERT INTO validation_finding (id, document_id, rule, severity, focus_id, message)"
    " VALUES (gen_random_uuid(), %(id)s, 'shacl.NodeShape', 'warning', %(id)s, 'Hinweis')"
)
# the two statements that stand; the rejected one is asked nothing of
OPEN_ANCHORS = runs(
    "UPDATE anchor SET match_kind_scheme = NULL, match_kind_iri = NULL WHERE document_id = %(id)s"
)
_REJECTED_ANCHOR = f"""UPDATE anchor SET match_kind_scheme = NULL, match_kind_iri = NULL
    WHERE statement_id IN (SELECT id FROM statement WHERE document_id = %(id)s
        AND review_status_iri = '{CV}rev_rejected')"""  # noqa: S608 - the tests' own
CASES: list[tuple[str, Change, str, dict[str, Any]]] = [
    ("ready", nothing, "ready", {}),
    ("ready", A_WARNING, "ready", {}),
    ("ready", runs(_REJECTED_ANCHOR), "ready", {}),
    ("frozen", frozen_now, "frozen", {}),
    ("checking", a_job, "job_open", {}),
    ("unread", NOT_READ, "not_extracted", {}),
    ("gaps", of_the_document("work_id = NULL"), "incomplete", {"missing": ["work"]}),
    ("gaps", of_the_work("region = NULL"), "incomplete", {"missing": ["region"]}),
    ("gaps", of_the_work("short_title = NULL"), "incomplete", {"missing": ["short_title"]}),
    ("gaps", of_the_document("issuer = NULL"), "incomplete", {"missing": ["issuer"]}),
    ("gaps", of_the_document("edition = '\u2022'"), "incomplete", {"missing": ["edition"]}),
    ("check_owed", NOT_CHECKED, "check_owed", {"unchecked": 0}),
    ("check_owed", neither_checked_nor_edited, "check_owed", {"unchecked": 0}),
    ("check_owed", of_the_document("edited_at = clock_timestamp()"), "check_owed", {"unchecked": 0}),
    ("check_owed", a_repair, "check_owed", {"unchecked": 0}),
    ("check_owed", OLDER_GRAPH, "check_owed", {"unchecked": 0}),
    ("check_owed", OPEN_ANCHORS, "check_owed", {"unchecked": 2}),
    ("violations", A_VIOLATION, "has_violations", {"violations": 1}),
]  # fmt: skip


async def answer_of(connection: psycopg.AsyncConnection, document: UUID) -> tuple[str, dict[str, Any]]:
    """What a freeze answers now."""
    try:
        await freeze(connection, document, BASE, accept_violations=False)
    except FreezeRefused as refused:
        return refused.code, refused.details
    except DocumentFrozen:
        return "frozen", {}
    except JobOpen:
        return "job_open", {}
    except NotExtracted:
        return "not_extracted", {}
    return "ready", {}


@pytest.mark.parametrize(("state", "change", "code", "details"), CASES)
async def test_the_state_is_what_a_freeze_answers(
    connection: psycopg.AsyncConnection, document: Any,
    state: str, change: Change, code: str, details: dict[str, Any],
) -> None:  # fmt: skip
    await ready(connection, document)
    await change(connection, document)

    standing = await standing_of(connection, document.id)

    assert standing is not None
    assert state_of(standing) == state
    if "missing" in details:
        assert missing_of(standing) == tuple(details["missing"])
    assert await answer_of(connection, document.id) == (code, details)


async def test_an_earlier_reason_goes_before_a_later_one(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    """Each set right in turn: the list and the freeze name the same next one."""
    await ready(connection, document)
    for change in (A_VIOLATION, NOT_CHECKED, of_the_document("issuer = NULL, edition = NULL"), a_job):
        await change(connection, document)
    checked = RunStart(document.id, None, None, "X5", None, None, None, None)

    async def check(connection: psycopg.AsyncConnection, _: Any) -> None:
        await finish_run(connection, await start_run(connection, checked), "done")

    said = []
    for right in (
        runs("UPDATE job SET status = 'cancelled', finished_at = now() WHERE unique_key LIKE '%%' || %(id)s"),
        of_the_document("issuer = 'Ministerium', edition = '2024'"),
        check,
        runs("DELETE FROM validation_finding WHERE document_id = %(id)s"),
        nothing,
    ):
        standing = await standing_of(connection, document.id)
        assert standing is not None
        said.append((state_of(standing), (await answer_of(connection, document.id))[0]))
        await right(connection, document)

    assert said == [
        ("checking", "job_open"), ("gaps", "incomplete"), ("check_owed", "check_owed"),
        ("violations", "has_violations"), ("ready", "ready"),
    ]  # fmt: skip


async def test_a_heading_the_rules_made_is_no_unchecked_wording(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    top = await ready(connection, document)
    await OPEN_ANCHORS(connection, document)
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = %s, match_kind_iri = %s WHERE statement_id IS NOT NULL",
        (CV + "MatchKinds", CV + "match_exact"),
    )
    await connection.execute(
        "INSERT INTO entity (id, kind) VALUES (%(new)s, 'anchor')", {"new": (made := uuid4())}
    )
    await connection.execute(
        "INSERT INTO anchor (id, document_id, conversion_id, node_id, page_start)"
        " SELECT %s, id, conversion_id, %s, 1 FROM document WHERE id = %s",
        (made, top, document.id),
    )
    await connection.execute(
        "INSERT INTO anchor_block (anchor_id, conversion_id, block_id)"
        " SELECT id, conversion_id, 'p1-b1' FROM anchor WHERE id = %s",
        (made,),
    )

    before = await standing_of(connection, document.id)
    await connection.execute(
        "UPDATE node SET rule_id = %s, origin_iri = %s WHERE id = %s",
        (UNIT_WITHOUT_NODE, CV + "orig_rule", top),
    )
    after = await standing_of(connection, document.id)

    assert before is not None and after is not None
    assert (before.unchecked, state_of(before)) == (1, "check_owed")
    assert (after.unchecked, state_of(after)) == (0, "ready")


async def test_a_draft_copy_owes_its_first_check(connection: psycopg.AsyncConnection, document: Any) -> None:
    await ready(connection, document)
    await frozen_now(connection, document)

    copy = await copy_document(connection, document.id)
    standing = await standing_of(connection, copy)

    assert standing is not None
    assert (missing_of(standing), state_of(standing)) == ((), "check_owed")
    assert (await answer_of(connection, copy))[0] == "check_owed"


async def test_no_document_has_no_standing(connection: psycopg.AsyncConnection, url: str) -> None:
    assert await standing_of(connection, uuid4()) is None
