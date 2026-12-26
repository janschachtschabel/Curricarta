"""A document frozen by the editors (plan M1 9.6, Paket 9b H5, H6): under the tree's lock, once it is
extracted, has its work, issuer and edition, a base to name it under, and X5's check of all it says -
its violations accepted, where it has any; then its work, the document, its nodes and statements get
their IRIs and it changes no more. Each condition unmet refuses with its own reason, and nothing is
changed."""

import asyncio
from typing import Any

import psycopg
import pytest
from psycopg import errors

from app.db.document_meta import ExistingWork, NewWork, set_work
from app.db.documents import create_document
from app.db.editing import DocumentFrozen, JobOpen, NotExtracted, edit_node
from app.db.freezing import FreezeRefused, Frozen, freeze
from app.db.nodes import write_subtree
from app.db.runs import RunStart, finish_run, stage_iri, start_run
from tests.db.test_editing import an_open_job, document, extracted, one
from tests.db.test_nodes import CV, anchor, connection, node, owner, statement, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing

BASE = "https://example.org/kk/"
DOC = BASE + "doc/de-nw/ministerium-fuer-schule/lp-physik/2024"
REJECTED = CV + "rev_rejected"


async def checked(connection: psycopg.AsyncConnection, document: Any) -> None:
    """X5 done on the document, after all it says: no check owed."""
    run = await start_run(connection, RunStart(document.id, None, None, "X5", None, None, None, None))
    await finish_run(connection, run, "done")


async def ready(connection: psycopg.AsyncConnection, document: Any, short_title: str = "lp-physik") -> Any:
    """The document with a new work of ``short_title``, issuer and edition, a node with three statements -
    one rejected - and a child of no code, every anchor found, and X5 done after: one to freeze."""
    await set_work(connection, owner(document), document.id, NewWork("Lehrplan Physik", "DE-NW", short_title))
    await connection.execute(
        "UPDATE document SET issuer = 'Ministerium für Schule', edition = '2024' WHERE id = %s",
        (document.id,),
    )
    top = await write_subtree(connection, document.id, node(
        code="LF 1", original_title="Optik",
        statements=(statement("Sie messen."), statement("Verworfen.", review_status=REJECTED),
                    statement("Sie prüfen.")),
        children=(node("fn_unit", original_title="Licht"),),
    ))  # fmt: skip
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = %s, match_kind_iri = %s WHERE document_id = %s",
        (CV + "MatchKinds", CV + "match_exact", document.id),
    )
    await checked(connection, document)
    return top


async def iris(connection: psycopg.AsyncConnection, document: Any) -> dict[str, Any]:
    cursor = await connection.execute(
        "SELECT d.iri, d.frozen_at IS NOT NULL, w.iri FROM document d JOIN work w ON w.id = d.work_id"
        " WHERE d.id = %s",
        (document.id,),
    )
    found = await cursor.fetchone()
    assert found is not None
    nodes = await connection.execute(
        "SELECT iri, statement_serial FROM node WHERE document_id = %s ORDER BY parent_id NULLS FIRST",
        (document.id,),
    )
    said = await connection.execute(
        "SELECT verbatim, iri FROM statement WHERE document_id = %s ORDER BY position", (document.id,)
    )
    return {
        "document": found[0], "frozen": found[1], "work": found[2],
        "nodes": await nodes.fetchall(), "statements": await said.fetchall(),
    }  # fmt: skip


async def test_a_ready_document_is_frozen_with_the_iris_of_its_work_nodes_and_statements(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)

    frozen = await freeze(connection, document.id, BASE, accept_violations=False)

    assert frozen == Frozen(
        iri=DOC, revision=1, nodes=2, statements=2, specifications=0, variants=0, violations=0
    )
    assert await iris(connection, document) == {
        "document": DOC,
        "frozen": True,
        "work": BASE + "work/de-nw/lp-physik",
        "nodes": [(DOC + "/lf-1", 2), (DOC + "/lf-1/pos-1", 0)],
        # the rejected statement is none of the curriculum's: no IRI, no number taken
        "statements": [
            ("Sie messen.", DOC + "/lf-1/s-1"),
            ("Verworfen.", None),
            ("Sie prüfen.", DOC + "/lf-1/s-2"),
        ],
    }


async def test_a_frozen_document_takes_no_change_after(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    top = await ready(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)

    with pytest.raises(DocumentFrozen):
        await edit_node(connection, owner(document), top, 1, {"code": "2"})
    with pytest.raises(DocumentFrozen):
        await freeze(connection, document.id, BASE, accept_violations=False)
    with pytest.raises(errors.ObjectNotInPrerequisiteState):
        await connection.execute("UPDATE node SET code = '2' WHERE id = %s", (top,))


async def test_violations_are_frozen_with_where_the_editors_accept_them(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    top = await ready(connection, document)
    await connection.execute(
        "INSERT INTO validation_finding (id, document_id, rule, severity, focus_id, message)"
        " VALUES (gen_random_uuid(), %s, 'shacl.NodeShape', 'violation', %s, 'Verstoß')",
        (document.id, top),
    )

    with pytest.raises(FreezeRefused) as refused:
        await freeze(connection, document.id, BASE, accept_violations=False)
    assert (refused.value.code, refused.value.details) == ("has_violations", {"violations": 1})
    assert (await iris(connection, document))["frozen"] is False

    frozen = await freeze(connection, document.id, BASE, accept_violations=True)
    assert frozen.violations == 1


async def test_a_document_short_of_its_work_issuer_or_edition_is_refused_with_what_it_lacks(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    await connection.execute("UPDATE work SET short_title = NULL, region = NULL")
    await connection.execute("UPDATE document SET edition = NULL WHERE id = %s", (document.id,))

    with pytest.raises(FreezeRefused) as short:
        await freeze(connection, document.id, BASE, accept_violations=False)
    await connection.execute(
        "UPDATE document SET work_id = NULL, issuer = NULL WHERE id = %s", (document.id,)
    )
    with pytest.raises(FreezeRefused) as none:
        await freeze(connection, document.id, BASE, accept_violations=False)

    assert (short.value.code, short.value.details) == (
        "incomplete",
        {"missing": ["region", "short_title", "edition"]},
    )
    assert none.value.details == {"missing": ["work", "issuer", "edition"]}


async def test_an_issuer_or_edition_with_nothing_to_name_it_by_is_what_the_document_lacks(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # the document's IRI is named by them (app/domain/iris.py): a bullet or a Greek letter names nothing
    await ready(connection, document)
    await connection.execute("UPDATE document SET issuer = '•', edition = 'Ω' WHERE id = %s", (document.id,))

    with pytest.raises(FreezeRefused) as unnamed:
        await freeze(connection, document.id, BASE, accept_violations=False)

    assert (unnamed.value.code, unnamed.value.details) == ("incomplete", {"missing": ["issuer", "edition"]})


async def test_works_of_two_countries_named_alike_freeze_their_documents_under_iris_of_their_own(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # one issuer's name, one short title, one edition: the work's country tells the documents apart
    await ready(connection, document)
    other = await create_document(
        connection, owner(document), source_id=document.source_id,
        conversion_id=document.conversion_id, sector="school",
    )  # fmt: skip
    await extracted(connection, other)
    await ready(connection, other, "lp-andere")
    await set_work(connection, owner(document), other.id, NewWork("Lehrplan Physik", "DE-BY", "lp-physik"))
    await checked(connection, other)

    first = await freeze(connection, document.id, BASE, accept_violations=False)
    second = await freeze(connection, other.id, BASE, accept_violations=False)

    assert (first.iri, second.iri) == (DOC, BASE + "doc/de-by/ministerium-fuer-schule/lp-physik/2024")


async def test_no_document_is_frozen_without_a_base_to_name_it_under(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)

    with pytest.raises(FreezeRefused) as refused:
        await freeze(connection, document.id, None, accept_violations=False)

    assert refused.value.code == "no_iri_base"


async def test_a_document_x5_owes_a_check_or_with_an_anchor_unchecked_is_refused(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = NULL, match_kind_iri = NULL WHERE statement_id ="
        " (SELECT id FROM statement WHERE verbatim = 'Sie messen.')"
    )
    with pytest.raises(FreezeRefused) as unchecked:
        await freeze(connection, document.id, BASE, accept_violations=False)
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = %s, match_kind_iri = %s WHERE match_kind_iri IS NULL",
        (CV + "MatchKinds", CV + "match_exact"),
    )
    await connection.execute("UPDATE document SET edited_at = now() WHERE id = %s", (document.id,))
    with pytest.raises(FreezeRefused) as owed:
        await freeze(connection, document.id, BASE, accept_violations=False)

    assert (unchecked.value.code, unchecked.value.details) == ("check_owed", {"unchecked": 1})
    assert (owed.value.code, owed.value.details) == ("check_owed", {"unchecked": 0})
    assert (await iris(connection, document))["frozen"] is False


async def test_a_document_with_anchors_left_unchecked_is_not_frozen(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # X5 past its time (app/pipeline/x5_stage.py): its run is done, two anchors are left for the next check
    await ready(connection, document)
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = NULL, match_kind_iri = NULL WHERE statement_id IN"
        " (SELECT id FROM statement WHERE verbatim IN ('Sie messen.', 'Sie prüfen.'))"
    )
    run = await start_run(connection, RunStart(document.id, None, None, "X5", None, None, None, None))
    await finish_run(connection, run, "done", {"anchors_left": 2})

    with pytest.raises(FreezeRefused) as refused:
        await freeze(connection, document.id, BASE, accept_violations=True)

    assert (refused.value.code, refused.value.details) == ("check_owed", {"unchecked": 2})
    assert (await iris(connection, document))["frozen"] is False


async def test_a_document_x5_never_checked_is_refused_though_nobody_edited_it(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # no X6 and no edit: x5_owed finds nothing owed where no check was ever done
    await ready(connection, document)
    await connection.execute(
        "DELETE FROM extraction_run WHERE document_id = %s AND stage_iri = %s", (document.id, stage_iri("X5"))
    )

    with pytest.raises(FreezeRefused) as never:
        await freeze(connection, document.id, BASE, accept_violations=False)

    assert (never.value.code, never.value.details) == ("check_owed", {"unchecked": 0})


async def test_an_unchecked_anchor_of_a_rejected_statement_holds_nothing_up(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # X5 checks no rejected statement (app/db/anchors.py): its anchors stay as they were
    await ready(connection, document)
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = NULL, match_kind_iri = NULL WHERE statement_id ="
        " (SELECT id FROM statement WHERE verbatim = 'Verworfen.')"
    )

    assert (await freeze(connection, document.id, BASE, accept_violations=False)).iri == DOC


async def test_the_title_of_a_node_x4_made_for_a_unit_of_none_holds_nothing_up(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # its title is the document's, not a wording of its blocks: X5 never checks its anchor
    await ready(connection, document)
    await write_subtree(connection, document.id, node(
        "fn_unit", original_title="Dokument", origin=CV + "orig_rule", rule_id="x4.unit_without_node",
        anchors=(anchor("p1-b1"),),
    ))  # fmt: skip

    assert (await freeze(connection, document.id, BASE, accept_violations=False)).nodes == 3


async def test_a_document_beside_its_job_or_before_x4_is_not_frozen(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    early = await create_document(
        connection, owner(document), source_id=document.source_id,
        conversion_id=document.conversion_id, sector="school",
    )  # fmt: skip
    await an_open_job(connection, document)

    with pytest.raises(JobOpen):
        await freeze(connection, document.id, BASE, accept_violations=False)
    with pytest.raises(NotExtracted):
        await freeze(connection, early.id, BASE, accept_violations=False)
    await extracted(connection, early)  # then on to what it lacks
    with pytest.raises(FreezeRefused):
        await freeze(connection, early.id, BASE, accept_violations=False)


async def test_the_conditions_are_asked_in_their_order_each_once_the_one_before_is_met(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # a document that meets none: each refusal names the first condition unmet, every later one unmet too
    # (no base until the base is asked), and nothing is changed
    frozen_beside_a_job = await create_document(
        connection, owner(document), source_id=document.source_id,
        conversion_id=document.conversion_id, sector="school",
    )  # fmt: skip
    await an_open_job(connection, frozen_beside_a_job)
    await connection.execute(
        "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s",
        (BASE + "doc/a/b/c/1", frozen_beside_a_job.id),
    )
    lacking = await create_document(
        connection, owner(document), source_id=document.source_id,
        conversion_id=document.conversion_id, sector="school",
    )  # fmt: skip
    job = await an_open_job(connection, lacking)
    await connection.execute(
        "INSERT INTO validation_finding (id, document_id, rule, severity, focus_id, message)"
        " VALUES (gen_random_uuid(), %s, 'shacl.DocumentShape', 'violation', %s, 'Verstoß')",
        (lacking.id, lacking.id),
    )

    async def refusal(base: str | None = BASE) -> str:
        try:
            await freeze(connection, lacking.id, base, accept_violations=False)
        except FreezeRefused as refused:
            return refused.code
        except (DocumentFrozen, JobOpen, NotExtracted) as refused:
            return type(refused).__name__
        raise AssertionError("frozen, though a condition is unmet")

    with pytest.raises(DocumentFrozen):
        await freeze(connection, frozen_beside_a_job.id, BASE, accept_violations=False)
    asked = [await refusal(None)]
    await connection.execute("UPDATE job SET status = 'done', finished_at = now() WHERE id = %s", (job,))
    asked.append(await refusal(None))
    await extracted(connection, lacking)
    asked.append(await refusal(None))
    await ready(connection, lacking)
    await connection.execute(
        "DELETE FROM extraction_run WHERE document_id = %s AND stage_iri = %s", (lacking.id, stage_iri("X5"))
    )
    asked.append(await refusal(None))
    asked.append(await refusal())
    await checked(connection, lacking)
    asked.append(await refusal())

    assert asked == [
        "JobOpen", "NotExtracted", "incomplete", "no_iri_base", "check_owed", "has_violations",
    ]  # fmt: skip
    assert await one(connection, "SELECT iri, frozen_at FROM document WHERE id = %s", lacking.id) == (
        None,
        None,
    )
    assert await one(connection, "SELECT count(iri) FROM node WHERE document_id = %s", lacking.id) == (0,)
    work = "SELECT w.iri FROM work w JOIN document d ON d.work_id = w.id WHERE d.id = %s"
    assert await one(connection, work, lacking.id) == (None,)
    assert (await freeze(connection, lacking.id, BASE, accept_violations=True)).violations == 1


async def test_an_iri_another_document_or_work_holds_is_refused(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    await ready(connection, document)
    other = await create_document(
        connection, owner(document), source_id=document.source_id,
        conversion_id=document.conversion_id, sector="school",
    )  # fmt: skip
    await connection.execute("UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s", (DOC, other.id))
    with pytest.raises(FreezeRefused) as document_taken:
        await freeze(connection, document.id, BASE, accept_violations=False)
    # the work's IRI is looked at first
    third = await create_document(
        connection, owner(document), source_id=document.source_id,
        conversion_id=document.conversion_id, sector="school",
    )  # fmt: skip
    work = await set_work(connection, owner(document), third.id, NewWork("Andere", "DE-BY", "andere"))
    assert work is not None
    await connection.execute(
        "UPDATE work SET iri = %s WHERE id = %s", (BASE + "work/de-nw/lp-physik", work.work_id)
    )
    with pytest.raises(FreezeRefused) as work_taken:
        await freeze(connection, document.id, BASE, accept_violations=False)

    assert (document_taken.value.code, document_taken.value.details) == ("iri_taken", {"iri": DOC})
    assert work_taken.value.details == {"iri": BASE + "work/de-nw/lp-physik"}
    assert (await iris(connection, document))["frozen"] is False


@pytest.mark.parametrize("shared", [True, False], ids=["one work", "two works"])
async def test_of_two_documents_frozen_at_once_under_one_iri_the_second_is_told_it_is_taken(
    url: str, connection: psycopg.AsyncConnection, document: Any, shared: bool
) -> None:
    # neither sees the other's IRI before it commits: the unique keys decide, the second waits for them
    await ready(connection, document)
    second = await create_document(
        connection, owner(document), source_id=document.source_id,
        conversion_id=document.conversion_id, sector="school",
    )  # fmt: skip
    await extracted(connection, second)
    await ready(connection, second, "lp-double")
    # a work of its own, named as the first one's: none is made any more, but some may be there
    await connection.execute("UPDATE work SET short_title = 'lp-physik' WHERE short_title = 'lp-double'")
    if shared:
        [(work,)] = await (
            await connection.execute("SELECT work_id FROM document WHERE id = %s", (document.id,))
        ).fetchall()
        await set_work(connection, owner(document), second.id, ExistingWork(work))
        await checked(connection, second)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        waiting: asyncio.Task[Frozen] | None = None
        try:
            async with other.transaction():
                await freeze(other, document.id, BASE, accept_violations=False)
                waiting = asyncio.create_task(freeze(connection, second.id, BASE, accept_violations=False))
                await waiting_for_a_lock(watcher, connection.info.backend_pid, "transactionid")
        finally:
            with pytest.raises(FreezeRefused) as taken:
                if waiting is not None:
                    await waiting

    expected = DOC if shared else BASE + "work/de-nw/lp-physik"
    assert (taken.value.code, taken.value.details) == ("iri_taken", {"iri": expected})
    assert (await iris(connection, second))["frozen"] is False
