"""What the register knows of curricula (plan M4 A4): the addresses its entries name, told by the same facts
as what is held here (app/domain/facets.py), so that an empty cell of the map can say there is one.

Only entries of no account are asked: another's upload is told by nothing here, neither to them nor to the
editors, for whom the table is no other. Several entries may name one address - the seed has a row for each
subject of a plan, the Länder's research may name it again: it is one address, known by each fact of them. The
seed's facts are those of its row, whatever its title says; the research names a title alone, and one that
names no subject is told under ``none`` unless another entry knows better.
"""

from collections.abc import Hashable, Iterable
from dataclasses import dataclass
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


# The register is read with every table, and what the rules tell of an entry follows from its row alone: what
# they told of each at the last reading of its sector, by the sector. As large as the register, whatever its
# size - of a cache with fewer places than entries, read in one order, none would ever be met again.
_told: dict[str, dict[Hashable, Fact]] = {}


async def read_register(connection: psycopg.AsyncConnection, sector_iri: str) -> list[dict[str, Any]]:
    """What ``known_addresses`` tells of: apart, so that no connection waits for the rules."""
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_ENTRIES, {"sector": sector_iri})
        return await rows.fetchall()


def known_addresses(rows: Iterable[dict[str, Any]]) -> list[Address]:
    """The addresses of the entries read, each once, by country and title."""
    by_address: dict[object, list[tuple[dict[str, Any], Fact]]] = {}
    now: dict[str, dict[Hashable, Fact]] = {}
    for row in sorted(rows, key=lambda row: (row["by_title"], row["country"], row["title"], row["id"])):
        sector, key = row["sector_iri"], _said(row)
        fact = _told.get(sector, {}).get(key) or _fact(row)
        now.setdefault(sector, {})[key] = fact
        by_address.setdefault(row["url"] or row["id"], []).append((row, fact))
    _told.update(now)  # whole, so that a reading beside this one finds either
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


def _address(entries: list[tuple[dict[str, Any], Fact]]) -> Address:
    facts = tuple(dict.fromkeys(fact for _, fact in entries))
    # an entry that names no subject says nothing beside one that does
    named = tuple(fact for fact in facts if fact.subject != NONE)
    first = entries[0][0]
    return Address(
        first["id"], first["title"], first["country"], first["url"], first["register_status"], named or facts
    )


def _said(entry: dict[str, Any]) -> Hashable:
    """All of the entry ``_fact`` reads but its sector."""
    names = ("country", "subject_key", "grade_from", "grade_to", "school_form")
    return (_title(entry), *(entry[name] for name in names))


def _title(entry: dict[str, Any]) -> str:
    return entry["title"] if entry["by_title"] else ""


def _fact(entry: dict[str, Any]) -> Fact:
    row = RegisterRow(entry["subject_key"], entry["grade_from"], entry["grade_to"], entry["school_form"])
    told: Facets = facets_of(
        Known(
            sector=entry["sector_iri"], region=entry["country"], field_text=None,
            title=_title(entry), register=(row,),
        ),
        _BY_HAND,
    )  # fmt: skip
    subject = None
    if entry["sector_iri"] == SCHOOL_SECTOR:
        subject = NONE if told.subject is None else group_of(told.subject)
    return Fact(entry["country"], subject, told.stages, told.school_forms)
