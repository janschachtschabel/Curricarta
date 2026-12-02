"""What a node taken away, or a statement deleted, does to the rules and assessments that stay (plan M3a I, J;
app/db/drop_cascade.py): those that named it lose the link or target, and count their revision one up - so a
form read before is stale, not one that saves a gone target - and are proposed again, as an edit of theirs
would leave them; a rejected one stays rejected. How many assessments went and links were cut is told."""

import asyncio
from typing import Any
from uuid import UUID

import psycopg
import pytest

from app.db.assessments import edit_assessment
from app.db.editing import StaleRevision
from app.db.node_drop import Dropped, drop_node
from app.db.nodes import write_subtree
from app.db.rules import edit_rule
from app.db.statement_editing import Taken, drop_or_reject_statement
from tests.db.test_assessments import MODULE, PART, an_exam
from tests.db.test_editing import document, one
from tests.db.test_freeze_naming import framed
from tests.db.test_nodes import CV, connection, node, owner, statement, url, waiting_for_a_lock

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing
PROPOSED, CONFIRMED, REJECTED = (CV + "rev_" + status for status in ("proposed", "confirmed", "rejected"))
REVISION = {
    "rule": "SELECT revision, review_status_iri FROM frame_part WHERE id = %s",
    "assessment": "SELECT revision, review_status_iri FROM assessment WHERE id = %s",
}


class Held:
    """A document with a node that goes ("away", a statement of it written by hand) and one that stays."""

    def __init__(self, away: UUID, stays: UUID, said: UUID, kept: UUID) -> None:
        self.away, self.stays, self.said, self.kept = away, stays, said, kept


async def held(connection: psycopg.AsyncConnection, document: Any) -> Held:
    away = await write_subtree(connection, document.id, node(statements=(statement("Sie messen."),)))
    stays = await write_subtree(connection, document.id, node(statements=(statement("Sie lesen."),)))
    said, kept = [
        (await one(connection, "SELECT id FROM statement WHERE node_id = %s", at))[0] for at in (away, stays)
    ]
    await connection.execute("UPDATE statement SET by_hand = true WHERE id = %s", (said,))
    return Held(away, stays, said, kept)


async def naming(connection: psycopg.AsyncConnection, document: Any, at: Held, kind: str) -> UUID:
    """A confirmed rule of the options "away", its statement and what stays, or an assessment of them, at the
    specification; on revision 3."""
    targets = [at.away, at.said, at.stays]
    if kind == "rule":
        made = await framed(connection, document.id)
        content = '{"verbatim": "Die Schule wählt.", "ruleKind": "selection"}'
        await connection.execute("UPDATE frame_part SET content = %s WHERE id = %s", (content, made))
        assert await edit_rule(connection, owner(document), made, 1, {"options": targets}) == 2
    else:
        made = await an_exam(connection, document, at.stays, kind=MODULE)
        assert await edit_assessment(connection, owner(document), made, 1, {"targets": targets}) == 2
    await reviewed(connection, kind, made, CONFIRMED)
    return made


async def reviewed(connection: psycopg.AsyncConnection, kind: str, row: UUID, status: str) -> None:
    table = psycopg.sql.Identifier("frame_part" if kind == "rule" else kind)
    await connection.execute(
        psycopg.sql.SQL("UPDATE {} SET review_status_iri = %s, revision = revision + 1 WHERE id = %s").format(
            table
        ),
        (status, row),
    )


async def links(connection: psycopg.AsyncConnection, kind: str) -> list[UUID]:
    query = {
        "rule": "SELECT coalesce(node_id, statement_id) FROM rule_link ORDER BY position",
        "assessment": "SELECT coalesce(node_id, statement_id) FROM assessment_target ORDER BY position",
    }[kind]
    return [target for (target,) in await (await connection.execute(query)).fetchall()]


@pytest.mark.parametrize("kind", ["rule", "assessment"])
async def test_a_node_taken_away_counts_on_what_loses_a_link_to_it_or_its_statement(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    at = await held(connection, document)
    named = await naming(connection, document, at, kind)
    other = await an_exam(connection, document, at.stays, targets=(at.kept,))  # names nothing that goes

    gone = await drop_node(connection, owner(document), at.away, 1)

    assert gone == Dropped(nodes=1, statements=1, assessments=0, links=2)
    assert set(await links(connection, kind)) == ({at.stays} if kind == "rule" else {at.stays, at.kept})
    # one up, whatever it lost, and no longer confirmed: its content is another
    assert await one(connection, REVISION[kind], named) == (4, PROPOSED)
    assert await one(connection, REVISION["assessment"], other) == (1, PROPOSED)
    edit = edit_rule if kind == "rule" else edit_assessment
    with pytest.raises(StaleRevision) as stale:
        await edit(connection, owner(document), named, 3, {"options" if kind == "rule" else "targets": []})
    assert stale.value.current == 4


@pytest.mark.parametrize("kind", ["rule", "assessment"])
async def test_a_statement_deleted_counts_on_what_loses_its_link(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    at = await held(connection, document)
    named = await naming(connection, document, at, kind)

    taken = await drop_or_reject_statement(connection, owner(document), at.said, 1)

    assert taken == Taken("deleted", None)
    assert await links(connection, kind) == [at.away, at.stays]
    assert await one(connection, REVISION[kind], named) == (4, PROPOSED)


@pytest.mark.parametrize("kind", ["rule", "assessment"])
async def test_a_rejected_one_that_loses_a_link_stays_rejected(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    # taking a node away brings nothing rejected back into the graph
    at = await held(connection, document)
    named = await naming(connection, document, at, kind)
    await reviewed(connection, kind, named, REJECTED)

    await drop_node(connection, owner(document), at.away, 1)

    assert await one(connection, REVISION[kind], named) == (5, REJECTED)


async def test_the_assessments_that_go_with_a_node_are_told_their_parts_included_and_their_targets_not(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    at = await held(connection, document)
    module = await an_exam(connection, document, at.away, kind=MODULE, targets=(at.away,))
    part = await an_exam(connection, document, module, kind=PART, targets=(at.said, at.stays))
    stays = await an_exam(connection, document, at.stays, kind=MODULE, targets=(at.away,))
    (revision,) = await one(connection, "SELECT revision FROM node WHERE id = %s", at.away)

    gone = await drop_node(connection, owner(document), at.away, revision)

    # the module and its part went, with what they assess: one target of the one that stays was cut
    assert gone == Dropped(nodes=1, statements=1, assessments=2, links=1)
    assert await one(connection, "SELECT array_agg(id) FROM assessment") == ([stays],)
    assert part is not None


@pytest.mark.parametrize("kind", ["rule", "assessment"])
async def test_what_names_a_node_under_the_one_taken_away_is_counted_on_too(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    at = await held(connection, document)
    under = await write_subtree(connection, document.id, node(), parent_id=at.away)
    await connection.execute("UPDATE statement SET node_id = %s WHERE id = %s", (under, at.said))
    named = await naming(connection, document, Held(under, at.stays, at.said, at.kept), kind)
    await an_exam(connection, document, under, kind=MODULE)  # an assessment at it goes
    (revision,) = await one(connection, "SELECT revision FROM node WHERE id = %s", at.away)

    gone = await drop_node(connection, owner(document), at.away, revision)

    assert gone == Dropped(nodes=2, statements=1, assessments=1, links=2)
    assert set(await links(connection, kind)) == {at.stays}
    assert await one(connection, REVISION[kind], named) == (4, PROPOSED)


async def test_a_rule_that_names_the_node_in_two_roles_loses_two_links_and_counts_on_once(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    at = await held(connection, document)
    named = await naming(connection, document, at, "rule")  # options: the node, its statement, the other node
    edited = await edit_rule(connection, owner(document), named, 3, {"applies_to": [at.away]})
    assert edited == 4

    gone = await drop_node(connection, owner(document), at.away, 1)

    assert gone == Dropped(nodes=1, statements=1, assessments=0, links=3)
    assert await one(connection, REVISION["rule"], named) == (5, PROPOSED)


@pytest.mark.parametrize("kind", ["rule", "assessment"])
async def test_an_edit_beside_a_node_taken_away_finds_the_revision_it_counted(
    url: str, connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    # the edit waits for the tree's lock, then finds its row's revision counted on: no save of a gone target
    at = await held(connection, document)
    named = await naming(connection, document, at, kind)
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as other,
        await psycopg.AsyncConnection.connect(url, autocommit=True) as watcher,
    ):
        waiting: asyncio.Task[int | None] | None = None
        try:
            async with other.transaction():
                assert await drop_node(other, owner(document), at.away, 1) is not None
                waiting = asyncio.create_task(
                    edit_rule(connection, owner(document), named, 3, {"options": [at.away]})
                    if kind == "rule"
                    else edit_assessment(connection, owner(document), named, 3, {"targets": [at.away]})
                )
                await waiting_for_a_lock(watcher, connection.info.backend_pid)
        finally:
            with pytest.raises(StaleRevision) as lost:
                if waiting is not None:
                    await waiting

    assert lost.value.current == 4
    assert await links(connection, kind) == [at.stays]
