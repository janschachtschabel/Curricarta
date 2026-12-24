"""The rule ``n1.occupation`` of interpret.link (plan M3c F1; app/pipeline/n1_link.py): the specifications of
a document of vocational education linked to the occupation they name, of the KldB's directory. No model is
asked.

Read are the field and then the title of a specification: the first that names an occupation tells it
(app/domain/occupation.py, ``named_in``), and where that is two at once, none is linked and the case counted
as ``open``. A specification with a link a person decided on is left alone, whatever it says by now and
whatever the directory's release has; else a link that is not what the rule says any more goes. Without a
release of the KldB nothing is said, and nothing taken away; outside vocational education the directory is not
even asked.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Final, Literal
from uuid import UUID

import psycopg

from app.db.anchors import CV
from app.db.authority import active_release
from app.db.documents import Document
from app.db.link_choice import RULE
from app.db.occupation_search import directory_names
from app.db.occupations import (
    LinkStanding,
    NewOccupationLink,
    SpecificationSaid,
    add_occupation_link,
    drop_occupation_links,
    occupation_of,
    specifications_said,
)
from app.domain.interpretation import link_confidence
from app.domain.occupation import Named, OccupationName, named_in, occupation_key

OCCUPATION_RULE: Final = "n1.occupation"
VOCATIONAL: Final = CV + "sec_vocational"


@dataclass(frozen=True)
class OccupationDue:
    """A specification as it was read, what is to be linked to it, if anything, and the links that go."""

    specification: SpecificationSaid
    named: Named | None
    outdated: tuple[UUID, ...]


@dataclass(frozen=True)
class OccupationsDue:
    """What of the document is to be written, by names of the KldB's release ``version``, and how many
    specifications name two occupations at once."""

    due: tuple[OccupationDue, ...] = ()
    open: int = 0
    version: str = ""

    @property
    def anything(self) -> bool:
        return bool(self.due)


async def occupations_due(connection: psycopg.AsyncConnection, document: Document) -> OccupationsDue:
    """What the rule has to do in the document; nothing (more) once it is done."""
    if document.sector_iri != VOCATIONAL or await active_release(connection, "kldb") is None:
        return OccupationsDue()
    said = [
        each
        for each in await specifications_said(connection, document.id)
        if not any(link.decided for link in each.links)
    ]
    directory = await directory_names(connection, [text for each in said for text in each.texts])
    due, open_ones = [], 0
    for each in said:
        named = _named(each, directory.names)
        open_ones += named == "open"
        wanted = named if isinstance(named, Named) else None
        kept = {link.id for link in each.links if wanted is not None and _says(link, wanted)}
        outdated = tuple(link.id for link in each.links if link.id not in kept)
        if outdated or (wanted is not None and not kept):
            due.append(OccupationDue(each, None if kept else wanted, outdated))
    return OccupationsDue(tuple(due), open_ones, directory.version)


async def link_occupations(
    writing: Callable[[], AbstractAsyncContextManager[psycopg.AsyncConnection]],
    document_id: UUID,
    run_id: UUID,
    found: OccupationsDue,
) -> int:
    """Write what was ``found`` due, in one transaction of ``writing``, which holds the attempt's lease, the
    tree's lock and the concepts'; how many links were made. Under these locks each specification is read
    again: one edited or decided on since is the next run's."""
    if not found.anything:
        return 0
    made = 0
    async with writing() as connection:
        now = {each.id: each for each in await specifications_said(connection, document_id)}
        for due in found.due:
            if now.get(due.specification.id) != due.specification:
                continue
            await drop_occupation_links(connection, due.outdated)
            if due.named is None:
                continue
            link = NewOccupationLink(
                specification_id=due.specification.id,
                occupation_id=await occupation_of(connection, due.named.name, found.version),
                mention_text=due.named.mention, origin=RULE, rule_id=OCCUPATION_RULE,
                method=CV + "meth_lookup",
                confidence=link_confidence(1, 2),  # as sure as the search is of any
                run_id=run_id,
            )  # fmt: skip
            await add_occupation_link(connection, document_id, link)
            made += 1
    return made


def _named(said: SpecificationSaid, names: tuple[OccupationName, ...]) -> Named | Literal["open"] | None:
    for text in said.texts:
        if (named := named_in(text, names)) is not None:
            return named
    return None


def _says(link: LinkStanding, named: Named) -> bool:
    return (link.kldb_code, link.label_key, link.mention_text) == (
        named.name.code, occupation_key(named.name.name), named.mention,
    )  # fmt: skip
