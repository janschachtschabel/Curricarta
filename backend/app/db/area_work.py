"""Which nodes of a document are to be linked to the area concept their title names (plan M3c E1; migration
area_link; cur:inArea): the nodes of the function cv:fn_area, by their titles' keys (app/domain/concepts.py).

A title that recurs in the document names an area; one that stands there once only where a confirmed area is
called so, which recurs over the documents. What a person decided on is left alone: a node whose link they
confirmed, rejected or set, whatever it says by now, and an area they rejected in this document, though
another document's was confirmed since. A link a run made of another title than the node has, or of a node
that is no area any more, is outdated and goes.

The number of a section before a title is not the area's: "2.1 Urteilskompetenz" and "3.1 Urteilskompetenz"
are one (``area_label``). A single number may be the name's own ("1. Weltkrieg") and stays.
"""

import re
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import psycopg

from app.db.anchors import CV
from app.db.concepts import checked_label, led_to
from app.db.decompositions import HUMAN, LINK_DECIDED, PLACE, PROPOSED, REJECTED
from app.db.link_choice import named_by
from app.domain.wording import text_hash, unbroken

AREA_RECURS: Final = 2  # nodes of one title, from which on it names an area
# of two levels at least, before a blank and a letter
_SECTION = re.compile(r"\d{1,2}(?:\.\d{1,2})+\.? (?=[^\W\d_])")

_AREAS = f"""
WITH RECURSIVE {PLACE}
SELECT n.id, n.original_title FROM node n JOIN place p ON p.id = n.id
WHERE n.function_iri = %(area)s AND n.original_title IS NOT NULL AND n.review_status_iri <> %(rejected)s
ORDER BY p.positions
"""  # noqa: S608 - fixed parts
# A rejected node's links stay as they are: its readers leave them out, and taken back it is linked still
_LINKS = f"""
SELECT l.id, l.node_id, l.text_hash, l.mention_text, {LINK_DECIDED}
FROM concept_link l JOIN node n ON n.id = l.node_id
WHERE l.document_id = %(document)s AND l.relation = 'inArea' AND n.review_status_iri <> %(rejected)s
"""  # noqa: S608 - fixed parts
_OWN = """
SELECT id, label_key FROM concept WHERE home_document_id = %s AND concept_class = 'area' AND language = 'de'
    AND label_key = ANY(%s) AND qualifier = ''
"""
_CONFIRMED = "SELECT id FROM concept WHERE id = ANY(%s) AND home_document_id IS NULL"


@dataclass(frozen=True)
class AreaNode:
    id: UUID
    title: str  # to the letter
    text_hash: str


@dataclass(frozen=True)
class AreaTitle:
    """A title that names an area, and the nodes of it still to be linked: to ``concept``, or to one to be
    proposed. ``label`` is what the title that stands first in the document says as one (``area_label``)."""

    label_key: str
    label: str
    nodes: tuple[AreaNode, ...]
    concept: UUID | None


@dataclass(frozen=True)
class AreasDue:
    titles: list[AreaTitle]
    outdated: list[UUID]  # links

    @property
    def anything(self) -> bool:
        return bool(self.titles or self.outdated)


def area_label(title: str) -> str:
    """The title as the label of an area: on one line, without soft hyphens and the number of its section."""
    line = " ".join(unbroken(title).replace("\N{SOFT HYPHEN}", "").split())
    return line[section.end() :] if (section := _SECTION.match(line)) else line


def _key(title: str) -> str | None:
    """The key of the area a title names; None where it names none - without a letter, or too long."""
    try:
        key = checked_label(area_label(title))
    except ValueError:
        return None
    return key if any(sign.isalpha() for sign in key) else None


async def areas_due(connection: psycopg.AsyncConnection, document_id: UUID) -> AreasDue:
    """What of the document is to be done, its titles in its order; nothing (more) once it is done."""
    asked = {
        "document": document_id, "area": CV + "fn_area", "human": HUMAN, "proposed": PROPOSED,
        "rejected": REJECTED,
    }  # fmt: skip
    cursor = await connection.execute(_AREAS, asked)
    nodes = {row: AreaNode(row, title, text_hash(title)) for row, title in await cursor.fetchall()}
    by_key: dict[str, list[AreaNode]] = {}
    key_of = {node.id: _key(node.title) for node in nodes.values()}
    for node_id, key in key_of.items():
        if key is not None:
            by_key.setdefault(key, []).append(nodes[node_id])
    cursor = await connection.execute(_LINKS, asked)
    settled: set[UUID] = set()
    outdated = []
    for link, node, read_from, said, decided in await cursor.fetchall():
        # the key too: the hash drops every numbering, and does not tell "Maße" from "Masse"
        if decided or (
            node in nodes and nodes[node].text_hash == read_from and key_of[node] == _key(said or "")
        ):
            settled.add(node)
        else:
            outdated.append(link)
    open_ones = {
        key: tuple(each for each in named if each.id not in settled) for key, named in by_key.items()
    }
    keys = [key for key, some in open_ones.items() if some]
    names = await named_by(connection, document_id, keys, "area", confirmed_first=True)
    turned_down = await _turned_down(connection, document_id, keys)
    found = [name.concept for name in names.values() if name.concept is not None]
    cursor = await connection.execute(_CONFIRMED, (found,))
    confirmed = {concept for (concept,) in await cursor.fetchall()}
    return AreasDue(
        [
            AreaTitle(key, area_label(by_key[key][0].title), open_ones[key], names[key].concept)
            for key in keys
            if not names[key].rejected
            and key not in turned_down
            and (names[key].concept in confirmed or len(by_key[key]) >= AREA_RECURS)
        ],
        outdated,
    )


async def _turned_down(connection: psycopg.AsyncConnection, document_id: UUID, keys: list[str]) -> set[str]:
    """The keys of ``keys`` whose area the editors rejected in this document, itself or what it became."""
    cursor = await connection.execute(_OWN, (document_id, keys))
    own: dict[UUID, str] = dict(await cursor.fetchall())
    return {own[concept] for concept, end in (await led_to(connection, own)).items() if end.rejected}
