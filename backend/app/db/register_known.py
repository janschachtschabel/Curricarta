"""What the register knows of curricula (plan M4 A4): the addresses its entries name, told by the same facts
as what is held here (app/domain/facets.py), so that an empty cell of the map can say there is one.

Only entries of no account are asked: another's upload is told by nothing here, neither to them nor to the
editors, for whom the table is no other. Several entries may name one address - the seed has a row for each
subject of a plan, the Länder's research may name it again: it is one address, known by each fact of them. The
seed's facts are those of its row, whatever its title says; the research names a title alone, and one that
names no subject is told under ``none`` unless another entry knows better.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.coverage import Cell
from app.domain.facets import NONE, Facets, Hand, Known, RegisterRow, facets_of
from app.domain.grades import SCHOOL_SECTOR
from app.domain.subjects import group_of

_ENTRIES = """
SELECT s.id, s.title, s.country, s.url, s.register_status, s.sector_iri,
    (e.dataset = 'laenderrecherche') IS NOT FALSE AS by_title,
    e.subject_key, e.grade_from, e.grade_to, e.school_form
FROM source s LEFT JOIN source_seed e ON e.source_id = s.id
WHERE s.owner_id IS NULL AND s.sector_iri = %(sector)s AND s.country IS NOT NULL
"""
_BY_HAND: Final = Hand()
# the register is read with every table: what the rules tell of an entry follows from it alone. The seed and
# the research have 2,200 rows together
_facets_of = lru_cache(maxsize=8192)(facets_of)


@dataclass(frozen=True)
class Fact:
    """What one entry says its address is."""

    region: str
    subject: str | None  # the line of the map; None but of school
    stages: tuple[str, ...]
    school_forms: tuple[str, ...]


@dataclass(frozen=True)
class Address:
    """An address the register names, by its first entry: one of the seed before one of the research."""

    id: UUID
    title: str
    country: str
    url: str | None
    register_status: str
    facts: tuple[Fact, ...]


async def read_register(connection: psycopg.AsyncConnection, sector_iri: str) -> list[dict[str, Any]]:
    """What ``known_addresses`` tells of: apart, so that no connection waits for the rules."""
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_ENTRIES, {"sector": sector_iri})
        return await rows.fetchall()


def known_addresses(rows: Iterable[dict[str, Any]]) -> list[Address]:
    """The addresses of the entries read, each once, by country and title."""
    by_address: dict[object, list[dict[str, Any]]] = {}
    for row in sorted(rows, key=lambda row: (row["by_title"], row["country"], row["title"], row["id"])):
        by_address.setdefault(row["url"] or row["id"], []).append(row)
    found = [_address(entries) for entries in by_address.values()]
    return sorted(found, key=lambda each: (each.country, each.title.casefold(), each.url or "", each.id))


def fits(asked: Cell, address: Address) -> bool:
    """Whether the address is known in the cell: by one of its facts, as a document is by a curriculum."""
    return any(
        asked.region in (None, fact.region)
        and asked.subject in (None, fact.subject)
        and _among(asked.stage, fact.stages)
        and _among(asked.school_form, fact.school_forms)
        for fact in address.facts
    )


def known_cells(asked: Cell, addresses: Iterable[Address]) -> set[tuple[str | None, str]]:
    """The cells, by subject and country, in which the register knows an address."""
    return {
        (fact.subject, fact.region)
        for address in addresses
        for fact in address.facts
        if _among(asked.stage, fact.stages) and _among(asked.school_form, fact.school_forms)
    }


def _among(asked: str | None, told: tuple[str, ...]) -> bool:
    return asked is None or (not told if asked == NONE else asked in told)


def _address(entries: list[dict[str, Any]]) -> Address:
    facts = tuple(dict.fromkeys(_fact(entry) for entry in entries))
    # an entry that names no subject says nothing beside one that does
    named = tuple(fact for fact in facts if fact.subject != NONE)
    first = entries[0]
    return Address(
        first["id"], first["title"], first["country"], first["url"], first["register_status"], named or facts
    )


def _fact(entry: dict[str, Any]) -> Fact:
    row = RegisterRow(entry["subject_key"], entry["grade_from"], entry["grade_to"], entry["school_form"])
    told: Facets = _facets_of(
        Known(
            sector=entry["sector_iri"], region=entry["country"], field_text=None,
            title=entry["title"] if entry["by_title"] else "", register=(row,),
        ),
        _BY_HAND,
    )  # fmt: skip
    subject = None
    if entry["sector_iri"] == SCHOOL_SECTOR:
        subject = NONE if told.subject is None else group_of(told.subject)
    return Fact(entry["country"], subject, told.stages, told.school_forms)
