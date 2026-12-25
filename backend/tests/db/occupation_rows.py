"""What the tests of the occupations share (migration occupation): an invented directory with its key and
ESCO's occupations, a specification of a document, and an occupation with its IRI."""

from datetime import date
from typing import Any
from uuid import UUID

import psycopg

from app.db.anchors import new_entity
from app.db.authority import Entry, Relation, replace_release
from app.db.occupations import NewOccupationLink, add_occupation_link, occupation_of
from app.domain.occupation import OccupationName, occupation_iri
from tests.db.l1 import CV
from tests.db.test_authority_search import entry, iri

BASE = "https://example.org/"
FALTER, KNICKER = OccupationName("99998", "Glimmerfalter/in"), OccupationName("99999", "Glimmerknicker/in")


async def directory(
    connection: psycopg.AsyncConnection, *names: OccupationName, key: tuple[Relation, ...] = (),
    version: str = "2020",
) -> None:  # fmt: skip
    """The KldB's release with these names, each code called "Berufe <code>"."""
    codes = {
        name.code: entry(
            name.code, f"Berufe {name.code}", *(each.name for each in names if each.code == name.code),
            kind="kldb", code=name.code,
        )
        for name in names
    }  # fmt: skip
    await replace_release(connection, "kldb", version, date(2020, 1, 1), "0" * 64, codes.values(), key)


def of_esco(number: int, label: str, *alternatives: str, group: str = "9998", **changes: Any) -> Entry:
    """An occupation of ESCO in the group of ISCO."""
    values = {"kind": "occupation", "code": group} | changes
    return entry(iri(number, "occupation"), label, *alternatives, **values)


async def specification(
    connection: psycopg.AsyncConnection, document_id: UUID, field_text: str | None, title: str = "Lehrplan",
    key: str = "a",
) -> UUID:  # fmt: skip
    made = await new_entity(connection, "specification")
    await connection.execute(
        "INSERT INTO specification (id, document_id, key, spec_kind, title, field_text)"
        " VALUES (%s, %s, %s, 'curriculum', %s, %s)",
        (made, document_id, key, title, field_text),
    )
    return made


async def an_occupation(
    connection: psycopg.AsyncConnection, name: OccupationName = FALTER, *, base: str | None = BASE
) -> UUID:
    """An occupation as its first confirmed link leaves it, or without an IRI where ``base`` is None."""
    made = await occupation_of(connection, name, "2020")
    if base is not None:
        await connection.execute(
            "UPDATE occupation SET iri = %s, revision = 2 WHERE id = %s", (occupation_iri(base, made), made)
        )
    return made


async def a_link(
    connection: psycopg.AsyncConnection, document_id: UUID, specification_id: UUID,
    name: OccupationName = FALTER,
) -> UUID:  # fmt: skip
    """The rule's proposal that the specification trains for the occupation."""
    link = NewOccupationLink(
        specification_id, await occupation_of(connection, name, "2020"), "Glimmerfalter/in",
        origin=CV + "orig_rule", rule_id="n1.occupation", method=CV + "meth_lookup", confidence=None,
        run_id=None,
    )  # fmt: skip
    return await add_occupation_link(connection, document_id, link)
