"""The rule ``n1.area`` of interpret.link (plan M3c E1; app/pipeline/n1_link.py): the nodes whose title names
an area that recurs (app/db/area_work.py) linked to its concept, which is proposed where there is none.
No model is asked."""

from collections.abc import Callable, Collection
from contextlib import AbstractAsyncContextManager
from typing import Final
from uuid import UUID

import psycopg

from app.db.anchors import CV
from app.db.area_work import AreasDue, areas_due
from app.db.concept_links import Holder, NewLink, add_links
from app.db.concepts import NewConcept, propose
from app.db.link_choice import RULE
from app.domain.interpretation import link_confidence
from app.domain.wording import unbroken

AREA_RULE: Final = "n1.area"
TITLES_AT_ONCE: Final = 100  # every other writer of concepts waits meanwhile


async def link_areas(
    writing: Callable[[], AbstractAsyncContextManager[psycopg.AsyncConnection]],
    document_id: UUID,
    run_id: UUID,
    due: AreasDue,
) -> int:
    """Link the nodes of the titles ``due``, and take the outdated links away, each time in a transaction of
    ``writing``, which holds the attempt's lease, the tree's lock and the concepts'; how many links were
    made. Under these locks what is due is asked again: a title changed or decided on since is not linked."""
    keys = [title.label_key for title in due.titles]
    made = 0
    for start in range(0, max(len(keys), len(due.outdated[:1])), TITLES_AT_ONCE):
        async with writing() as connection:
            made += await _link(connection, document_id, run_id, keys[start : start + TITLES_AT_ONCE])
    return made


async def _link(
    connection: psycopg.AsyncConnection, document_id: UUID, run_id: UUID, only: Collection[str]
) -> int:
    due = await areas_due(connection, document_id)
    await connection.execute("DELETE FROM concept_link WHERE id = ANY(%s)", (due.outdated,))
    sure = link_confidence(1, 2)  # as sure as the search is of any
    links = []
    for title in due.titles:
        if title.label_key not in only:
            continue
        if (area := title.concept) is None:
            new = NewConcept(
                "area", " ".join(unbroken(title.label).split()), origin=RULE, rule_id=AREA_RULE,
                method=CV + "meth_pattern", confidence=sure, run_id=run_id,
            )  # fmt: skip
            area = await propose(connection, document_id, new)
        links += [
            NewLink(
                Holder("node", node.id), "inArea", area, node.text_hash, origin=RULE, rule_id=AREA_RULE,
                method=CV + "meth_pattern", mention_text=node.title, confidence=sure, run_id=run_id,
            )
            for node in title.nodes
        ]  # fmt: skip
    return await add_links(connection, document_id, links)
