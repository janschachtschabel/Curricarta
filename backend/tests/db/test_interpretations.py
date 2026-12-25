"""How a document's interpretation reads once the document changed beside it (app/db/interpretations.py; plan
M3b B2): what was read of a rejected statement or title applies no more and takes no link, and both halves of
it are of one moment."""

from typing import Any

import psycopg
import pytest

from app.db.concept_links import Holder, add_links
from app.db.interpretations import interpretation_of
from app.db.source_queries import SERVICE
from tests.db.concept_rows import add_concept
from tests.db.test_decompositions import MEASURE, REJECTED, WORDING, decomposed, mentions, statement_id, sync
from tests.db.test_editing import document
from tests.db.test_freeze import ready
from tests.db.test_nodes import CV, connection, url

pytestmark = [pytest.mark.pg, pytest.mark.anyio]
__all__ = ["connection", "document", "sync", "url"]  # the fixtures, shared with test_decompositions


@pytest.mark.parametrize(
    ("change", "left"),
    [
        # what applies still: the statement's decomposition, its link, the statement's, the node's
        ("UPDATE statement SET review_status_iri = %(rejected)s", (False, False, False, True)),
        ("UPDATE node SET review_status_iri = %(rejected)s", (True, True, True, False)),
        ("UPDATE statement SET statement_kind_iri = %(content)s", (False, False, True, True)),
    ],
    ids=["statement rejected", "node rejected", "of another kind"],
)
async def test_what_was_read_of_a_rejected_row_applies_no_more_and_takes_no_link(
    connection: psycopg.AsyncConnection,
    sync: psycopg.Connection,
    document: Any,
    change: str,
    left: tuple[bool, ...],
) -> None:
    top = await ready(connection, document)
    target = await decomposed(connection, document, WORDING, MEASURE)
    (first,) = (await interpretation_of(connection, document.id, SERVICE)).decompositions
    first_concept, second_concept = add_concept(sync, document.id), add_concept(sync, document.id, "Strom")
    holders = [
        (Holder("decomposition", first.id), WORDING), (Holder("statement", target), WORDING),
        (Holder("node", top), "Optik"),
    ]  # fmt: skip
    await add_links(connection, document.id, [mentions(h, first_concept, text) for h, text in holders])

    await connection.execute(change, {"rejected": REJECTED, "content": CV + "kind_content"})

    read = await interpretation_of(connection, document.id, SERVICE)
    (now,) = read.decompositions
    applies = {link.holder.kind: link.applies for link in read.links}
    assert (now.applies, now.links[0].applies, applies["statement"], applies["node"]) == left
    assert not now.stale
    for (holder, text), taken in zip(holders, left[1:], strict=True):
        assert await add_links(connection, document.id, [mentions(holder, second_concept, text)]) == taken


async def test_decompositions_and_their_links_are_read_at_one_moment(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    await ready(connection, document)
    await decomposed(connection, document, WORDING, MEASURE)
    before = await interpretation_of(connection, document.id, SERVICE)
    holder = Holder("decomposition", before.decompositions[0].id)
    await add_links(connection, document.id, [mentions(holder, add_concept(sync, document.id), WORDING)])
    before = await interpretation_of(connection, document.id, SERVICE)

    class Interrupted(psycopg.AsyncCursor[Any]):
        """A run replaces what stands right after the first query of the reading."""

        async def execute(self, *args: Any, **kwargs: Any) -> Any:
            done = await super().execute(*args, **kwargs)
            sync.execute("DELETE FROM decomposition")
            return done

    connection.cursor_factory = Interrupted

    assert await interpretation_of(connection, document.id, SERVICE) == before
    assert before.decompositions[0].links


async def test_a_link_rejected_is_not_made_again_to_what_its_concept_was_merged_into(
    connection: psycopg.AsyncConnection, sync: psycopg.Connection, document: Any
) -> None:
    top = await ready(connection, document)
    old, new = add_concept(sync, document.id, "Strahlen"), add_concept(sync, None, "Licht")
    await add_links(connection, document.id, [mentions(Holder("node", top), old, "Optik")])
    await connection.execute("UPDATE concept_link SET review_status_iri = %s", (REJECTED,))
    await connection.execute("UPDATE concept SET merged_into_id = %s WHERE id = %s", (new, old))
    target = await statement_id(connection, document.id, WORDING)

    assert await add_links(connection, document.id, [mentions(Holder("node", top), new, "Optik")]) == 0
    # another holder takes the concept, by either of its names once
    links = [mentions(Holder("statement", target), concept, WORDING) for concept in (new, old)]
    assert await add_links(connection, document.id, links) == 1
