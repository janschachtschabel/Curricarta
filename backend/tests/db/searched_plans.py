"""Invented curricula for the tests of the search in their wording (plan M4 A5): made as rows, their words
written as a freeze writes them, and searched as the route does."""

import asyncio
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

import psycopg

from app.db.access import Level
from app.db.section_words import write_section_words
from app.db.source_queries import Reader
from app.db.wording_search import SearchFilters, SearchPage, search_wording
from tests.db.l1 import CV, add_conversion, add_document, add_entity, add_node, add_statement, publish

REJECTED = CV + "rev_rejected"
STRANGER = uuid.uuid4()
LIGHT = {"Optik": ["Sie beschreiben die Brechung des Lichts."], "Wärme": ["Sie messen Temperaturen."]}
type Sections = Mapping[str, Sequence[str]]  # a title, and what stands under it


def an_entry(connection: psycopg.Connection, rights: str = "amtlich", **of: Any) -> dict[str, uuid.UUID]:
    """An entry of its own account, or of ``owner``, with the rights given."""
    made = add_conversion(connection, uuid.uuid4().bytes * 2, **of)
    set_rights(connection, made["source"], rights)
    return made


def set_rights(connection: psycopg.Connection, source: uuid.UUID, rights: str) -> None:
    connection.execute(
        "UPDATE source SET rights_status = %s, rights_evidence = 'Impressum' WHERE id = %s", (rights, source)
    )


def a_draft(
    connection: psycopg.Connection, made: dict[str, uuid.UUID], sections: Sections, **columns: Any
) -> uuid.UUID:
    """A draft with a section for each title, in their order."""
    document = add_document(connection, made, **{"title": "Lehrplan", "regions": ["DE-NW"]} | columns)
    for position, (title, said) in enumerate(sections.items(), start=1):
        node = add_node(connection, document, position=position, original_title=title)
        for place, verbatim in enumerate(said, start=1):
            add_statement(connection, document, node, position=place, verbatim=verbatim)
    return document


def freeze_rows(connection: psycopg.Connection, document: uuid.UUID, *, published: bool = True) -> None:
    """The document frozen, its words written, and published."""
    work = add_entity(connection, "work")
    connection.execute("INSERT INTO work (id, title, region) VALUES (%s, 'Werk', 'DE-NW')", (work,))
    connection.execute(
        "UPDATE document SET frozen_at = now(), work_id = %s,"
        " iri = coalesce(iri, 'https://example.org/doc/' || id) WHERE id = %s",
        (work, document),
    )
    write_words(connection, document)
    if published:
        publish(connection, document)


def a_plan(
    connection: psycopg.Connection, sections: Sections, *, rights: str = "amtlich", published: bool = True,
    made: dict[str, uuid.UUID] | None = None, **columns: Any,
) -> uuid.UUID:  # fmt: skip
    """A frozen document of ``made``, or of an entry of its own with ``rights``."""
    document = a_draft(connection, made or an_entry(connection, rights), sections, **columns)
    freeze_rows(connection, document, published=published)
    return document


def write_words(connection: psycopg.Connection, document: uuid.UUID) -> None:
    """The document's words as its freeze writes them, by the function itself."""

    async def written() -> None:
        async with await psycopg.AsyncConnection.connect(
            connection.info.dsn, password=connection.info.password, autocommit=True
        ) as beside:
            await write_section_words(beside, document)

    asyncio.run(written(), loop_factory=asyncio.SelectorEventLoop)


class Recorded(psycopg.AsyncConnection[Any]):
    """A connection that notes what is asked over it."""

    asked: list[tuple[Any, Any]]

    async def execute(self, query: Any, params: Any = None, **options: Any) -> Any:
        self.asked.append((query, params))
        return await super().execute(query, params, **options)


def search(
    connection: psycopg.Connection, term: str, who: uuid.UUID = STRANGER, *, sees_all: bool = False,
    verbatim: Level = "full", limit: int = 20, offset: int = 0, plans: list[Any] | None = None,
    **filters: Any,
) -> SearchPage:  # fmt: skip
    """What ``who`` is answered; the plan of each query of it in ``plans``, run once more."""

    async def asked() -> SearchPage:
        reader = Reader(who, sees_all=sees_all, verbatim=verbatim, opened=True)
        async with await Recorded.connect(connection.info.dsn, password=connection.info.password) as beside:
            beside.asked = []
            page = await search_wording(
                beside, reader, term, SearchFilters(**filters), limit=limit, offset=offset
            )
            if plans is not None:
                async with beside.transaction():
                    for query, params in list(beside.asked):
                        if str(query).lstrip().startswith("SET"):
                            await beside.execute(query)
                            continue
                        told = await beside.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + query, params)
                        plans.append((await told.fetchone())[0][0]["Plan"])
            return page

    return asyncio.run(asked(), loop_factory=asyncio.SelectorEventLoop)


def told(page: SearchPage) -> dict[str | None, list[str]]:
    """The titles of the sections shown of each document found."""
    return {
        found.title: ["".join(piece.text for piece in hit.title or ()) for hit in found.first]
        for found in page.documents
    }


def numbers(page: SearchPage) -> tuple[int, int, int, int]:
    return page.searched_whole, page.searched_titles, page.not_searchable, page.drafts_left_out
