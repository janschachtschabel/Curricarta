"""The rule ``n1.occupation`` of interpret.link (plan M3c F1; app/pipeline/n1_link.py): the specifications of
a document of vocational education linked to the occupation they name, of the KldB's directory. No model is
asked.

Read are the field and then the title of a specification: the first that names an occupation tells it
(app/domain/occupation.py, ``named_in``), and where that is left open, none is linked and the case counted as
``open``; ``open_occupations`` tells which these are. A specification with a link a person set or confirmed is
left alone, whatever it says by now and whatever the directory's release has; an occupation rejected there is
not linked again, another may be. Else a link that is not what the rule says any more goes. Without a release
of the KldB nothing is said, and nothing taken away; outside vocational education the directory is not even
asked.
"""

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import psycopg
from psycopg_pool import AsyncConnectionPool

from app.core.settings import Settings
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
    sector_of,
    specifications_said,
)
from app.db.source_queries import SERVICE
from app.domain.interpretation import link_confidence
from app.domain.occupation import Named, OccupationName, Open, occupation_key
from app.pipeline.occupation_said import Said, occupations_said

log = logging.getLogger(__name__)
OCCUPATION_RULE: Final = "n1.occupation"
VOCATIONAL: Final = CV + "sec_vocational"
MOST_IN_QUESTION: Final = 10


@dataclass(frozen=True)
class OccupationDue:
    """A specification as it was read, what is to be linked to it, if anything, and the links that go."""

    specification: SpecificationSaid
    named: Named | None
    outdated: tuple[UUID, ...]


@dataclass(frozen=True)
class OccupationsDue:
    """What of the document is to be written, by names of the KldB's release ``version``, and how many
    specifications name an occupation left open."""

    due: tuple[OccupationDue, ...] = ()
    open: int = 0
    version: str = ""

    @property
    def anything(self) -> bool:
        return bool(self.due)


@dataclass(frozen=True)
class OpenSpecification:
    """A specification that names an occupation, but not which: its texts, the field before the title, and of
    the directory's names in question the first ``MOST_IN_QUESTION``."""

    id: UUID
    texts: tuple[str, ...]
    names: tuple[OccupationName, ...]


async def occupations_due(
    pool: AsyncConnectionPool, settings: Settings, document: Document
) -> OccupationsDue:
    """What the rule has to do in the document; nothing (more) once it is done."""
    version, answers = await _answers(pool, settings, document)
    due, open_ones = [], 0
    for each, said in answers:
        open_ones += isinstance(said, Open)
        wanted = said if isinstance(said, Named) else None
        undecided = [link for link in each.links if not link.decided]
        kept = {link.id for link in undecided if wanted is not None and _says(link, wanted)}
        outdated = tuple(link.id for link in undecided if link.id not in kept)
        if kept or any(link.rejected and wanted is not None and _is_to(link, wanted) for link in each.links):
            wanted = None
        if outdated or wanted is not None:
            due.append(OccupationDue(each, wanted, outdated))
    if open_ones:
        log.info("document %s: %d specifications name an occupation left open", document.id, open_ones)
    return OccupationsDue(tuple(due), open_ones, version)


async def open_occupations(
    pool: AsyncConnectionPool, settings: Settings, document: Document
) -> list[OpenSpecification]:
    """The document's specifications that name an occupation the rule left open, by their keys: reckoned anew,
    as nothing keeps them. None the rule leaves alone. The caller holds no connection."""
    _, answers = await _answers(pool, settings, document)
    return [
        OpenSpecification(each.id, each.texts, said.names[:MOST_IN_QUESTION])
        for each, said in answers
        if isinstance(said, Open)
    ]


async def _answers(
    pool: AsyncConnectionPool, settings: Settings, document: Document
) -> tuple[str, list[tuple[SpecificationSaid, Said]]]:
    """What each specification that is not settled names, and the KldB's release it is told by."""
    if document.sector_iri != VOCATIONAL:
        return "", []
    async with pool.connection() as connection:
        if await active_release(connection, "kldb") is None:
            return "", []
        said = [
            each
            for each in await specifications_said(connection, document.id, SERVICE)
            if not any(link.decided and not link.rejected for link in each.links)
        ]
        directory = await directory_names(connection, [text for each in said for text in each.texts])
    if not directory.version:
        # no name has a word of theirs; the links the rule made before go all the same
        return "", [(each, None) for each in said]
    answers = await occupations_said(settings, [each.texts for each in said], directory.names)
    return directory.version, list(zip(said, answers, strict=True))


async def link_occupations(
    writing: Callable[[], AbstractAsyncContextManager[psycopg.AsyncConnection]],
    document_id: UUID,
    run_id: UUID,
    found: OccupationsDue,
) -> int:
    """Write what was ``found`` due, in one transaction of ``writing``, which holds the attempt's lease, the
    tree's lock and the concepts'; how many links were made. Under these locks the sector and each
    specification are read again: what was edited or decided on since is the next run's."""
    if not found.anything:
        return 0
    made = 0
    async with writing() as connection:
        if await sector_of(connection, document_id) != VOCATIONAL:
            return 0
        now = {each.id: each for each in await specifications_said(connection, document_id, SERVICE)}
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


def _is_to(link: LinkStanding, named: Named) -> bool:
    return (link.kldb_code, link.label_key) == (named.name.code, occupation_key(named.name.name))


def _says(link: LinkStanding, named: Named) -> bool:
    return _is_to(link, named) and link.mention_text == named.mention
