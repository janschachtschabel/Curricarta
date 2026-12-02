"""One name for one thing under a document's IRI (plan M3a E4): a node at its top is named by its code's slug,
a rule, an assessment and a placement by their numbers - in the same segments, ``rule-1`` as the number and as
the slug of "Rule 1". No two kinds share an IRI, in one revision or over the revisions of the document's IRI:
each passes over what another kind holds there or held."""

from typing import Any
from uuid import UUID

import psycopg
import pytest

from app.db.draft_copy import copy_document
from app.db.freezing import freeze
from app.db.nodes import write_subtree
from app.db.placements import replace_placements
from app.domain.placements import PlacementDraft
from tests.db.test_assessments import an_exam
from tests.db.test_editing import document, one
from tests.db.test_freeze import BASE, DOC, checked, ready
from tests.db.test_freeze_naming import framed, specified
from tests.db.test_nodes import CV, connection, node, owner, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "url"]  # the fixtures, shared with test_editing
KINDS = ("rule", "assessment", "placement")
TABLES = {"rule": "frame_part", "assessment": "assessment", "placement": "placement"}
CODES = {"rule": "Rule 1", "assessment": "Assessment 1", "placement": "Placement 1"}


async def coded(connection: psycopg.AsyncConnection, document_id: UUID, code: str) -> UUID:
    """A node of this code at the document's top."""
    return await write_subtree(connection, document_id, node(code=code, original_title="Abschnitt"))


async def add(connection: psycopg.AsyncConnection, document: Any, kind: str) -> None:
    """One more rule, assessment or placement of the document, at its node "LF 1"."""
    top, revision = await one(
        connection, "SELECT id, revision FROM node WHERE document_id = %s AND code = 'LF 1'", document.id
    )
    if kind == "rule":
        await framed(connection, document.id)
    elif kind == "assessment":
        await an_exam(connection, document, top)
    else:
        (specification,) = await one(
            connection, "SELECT id FROM specification WHERE document_id = %s", document.id
        )
        held = await connection.execute("SELECT id FROM placement WHERE document_id = %s", (document.id,))
        drafts = [PlacementDraft(CV + "obl_binding", specification_id=specification, id=row)
                  for (row,) in [*await held.fetchall(), (None,)]]  # fmt: skip
        await replace_placements(connection, owner(document), top, revision, drafts)


async def frozen(connection: psycopg.AsyncConnection, document: Any) -> None:
    await connection.execute(
        "UPDATE anchor SET match_kind_scheme = %s, match_kind_iri = %s WHERE document_id = %s",
        (CV + "MatchKinds", CV + "match_exact", document.id),
    )
    await checked(connection, document)
    await freeze(connection, document.id, BASE, accept_violations=False)


async def copied(connection: psycopg.AsyncConnection, document: Any) -> Any:
    made = await copy_document(connection, document.id)
    (owner_id,) = await one(connection, "SELECT owner_id FROM document WHERE id = %s", made)
    return type("Copy", (), {"id": made, "owner_id": owner_id})


async def take_away(connection: psycopg.AsyncConnection, document: Any, kind: str) -> None:
    """The document's rows of the kind deleted; of "node", the one of a code in CODES."""
    if kind == "node":
        await connection.execute(
            "DELETE FROM node WHERE document_id = %s AND code = ANY(%s)", (document.id, list(CODES.values()))
        )
        return
    table = psycopg.sql.Identifier(TABLES[kind])
    await connection.execute(
        psycopg.sql.SQL("DELETE FROM {} WHERE document_id = %s").format(table), (document.id,)
    )


async def named(connection: psycopg.AsyncConnection, document: Any, kind: str) -> list[str]:
    table = psycopg.sql.Identifier(TABLES[kind])
    cursor = await connection.execute(
        psycopg.sql.SQL("SELECT iri FROM {} WHERE document_id = %s ORDER BY iri").format(table),
        (document.id,),
    )
    return [iri for (iri,) in await cursor.fetchall()]


async def of_node(connection: psycopg.AsyncConnection, row: UUID) -> Any:
    return (await one(connection, "SELECT iri FROM node WHERE id = %s", row))[0]


@pytest.mark.parametrize("kind", KINDS)
async def test_a_row_numbered_passes_over_the_iri_of_a_node_coded_alike(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    await ready(connection, document)
    await specified(connection, document.id, "lp")
    top = await coded(connection, document.id, CODES[kind])
    await add(connection, document, kind)
    await add(connection, document, kind)

    await frozen(connection, document)

    assert await of_node(connection, top) == f"{DOC}/{kind}-1"
    assert await named(connection, document, kind) == [f"{DOC}/{kind}-2", f"{DOC}/{kind}-3"]
    (serials,) = await one(connection, "SELECT serials FROM document WHERE id = %s", document.id)
    assert serials[kind] == 3  # the highest number given: a copy counts on past it


@pytest.mark.parametrize("kind", KINDS)
async def test_a_node_a_copy_adds_passes_over_the_iri_of_a_row_numbered_alike(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    await ready(connection, document)
    await specified(connection, document.id, "lp")
    await add(connection, document, kind)
    await frozen(connection, document)
    copy = await copied(connection, document)
    top = await coded(connection, copy.id, CODES[kind])

    await frozen(connection, copy)

    assert await named(connection, copy, kind) == [f"{DOC}/{kind}-1"]
    assert await of_node(connection, top) == f"{DOC}/{kind}-1-2"


@pytest.mark.parametrize("kind", KINDS)
async def test_a_node_passes_over_the_iri_of_a_row_the_copy_took_away(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    # revision 1 named the row: the IRI stays its, though the copy holds it no more
    await ready(connection, document)
    await specified(connection, document.id, "lp")
    await add(connection, document, kind)
    await frozen(connection, document)
    copy = await copied(connection, document)
    await take_away(connection, copy, kind)
    top = await coded(connection, copy.id, CODES[kind])

    await frozen(connection, copy)

    assert await of_node(connection, top) == f"{DOC}/{kind}-1-2"


@pytest.mark.parametrize("kind", KINDS)
async def test_a_row_numbered_passes_over_the_iri_of_a_node_the_copy_dropped(
    connection: psycopg.AsyncConnection, document: Any, kind: str
) -> None:
    await ready(connection, document)
    await specified(connection, document.id, "lp")
    top = await coded(connection, document.id, CODES[kind])
    await frozen(connection, document)
    copy = await copied(connection, document)
    await take_away(connection, copy, "node")
    await add(connection, copy, kind)

    await frozen(connection, copy)

    assert await of_node(connection, top) == f"{DOC}/{kind}-1"
    assert await named(connection, copy, kind) == [f"{DOC}/{kind}-2"]


async def test_a_node_made_anew_takes_the_iri_its_code_had_in_an_earlier_revision(
    connection: psycopg.AsyncConnection, document: Any
) -> None:
    # over the revisions a node passes over the other kinds' names alone: its own path comes back
    await ready(connection, document)
    first = await coded(connection, document.id, "Rule 1")
    await frozen(connection, document)
    copy = await copied(connection, document)
    await take_away(connection, copy, "node")
    again = await coded(connection, copy.id, "Rule 1")

    await frozen(connection, copy)

    assert await of_node(connection, first) == await of_node(connection, again) == f"{DOC}/rule-1"
