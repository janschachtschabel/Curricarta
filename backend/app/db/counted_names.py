"""Names given by a document's counter when it is frozen (app/db/freezing.py): a row of the document's without
an IRI gets ``<document>/<kind>-<n>``, in the order the rows were made, counting on from the document's
counter of the kind (document.serials), which a draft copy takes along - no number is given twice under one
document IRI - and past what a node holds there. An assessment (plan M3a J) and a placement (plan M3a K) are
named so. What the revisions of a document gave in such segments, to nodes and to the rows numbered - rules
too -, is read here for all of them (``given_under``)."""

from typing import Literal, LiteralString
from uuid import UUID

import psycopg
from psycopg import sql

from app.domain.naming import GivenUnder

CountedKind = Literal["assessment", "placement"]  # each its table's name and the key of its counter

# of the revisions of the document's IRI and the document itself - its first freeze gives it the IRI last -:
# whether a node holds it, and a node's only in a segment a number could make too (the others meet none)
_GIVEN = """
WITH revision (id) AS (SELECT d.id FROM document d WHERE d.iri = %(iri)s OR d.id = %(document)s)
SELECT true, n.iri FROM node n JOIN revision r ON r.id = n.document_id
WHERE n.iri ~ '/(rule|assessment|placement)-[0-9]+$'
UNION SELECT false, f.iri FROM frame_part f JOIN revision r ON r.id = f.document_id WHERE f.iri IS NOT NULL
UNION SELECT false, a.iri FROM assessment a JOIN revision r ON r.id = a.document_id WHERE a.iri IS NOT NULL
UNION SELECT false, p.iri FROM placement p JOIN revision r ON r.id = p.document_id WHERE p.iri IS NOT NULL
"""


async def given_under(connection: psycopg.AsyncConnection, document_id: UUID, iri: str) -> GivenUnder:
    """What the document and the revisions of its IRI ``iri`` gave their nodes and their numbered rows, as the
    module says."""
    cursor = await connection.execute(_GIVEN, {"document": document_id, "iri": iri})
    found = await cursor.fetchall()
    return GivenUnder(
        nodes=frozenset(given for of_node, given in found if of_node),
        numbered=frozenset(given for of_node, given in found if not of_node),
    )


async def name_by_counter(
    connection: psycopg.AsyncConnection, kind: CountedKind, document_id: UUID, iri: str
) -> int:
    """Give each row of ``kind`` of the document without an IRI its own under the document's IRI ``iri``, as
    the module says; how many were named. Within the freeze, under the tree's lock, its nodes named, before
    the document is frozen."""
    table: LiteralString = kind
    cursor = await connection.execute(
        sql.SQL("SELECT id FROM {} WHERE document_id = %s AND iri IS NULL ORDER BY created_at, id").format(
            sql.Identifier(table)
        ),
        (document_id,),
    )
    unnamed = [row for (row,) in await cursor.fetchall()]
    if not unnamed:
        return 0
    cursor = await connection.execute(
        "SELECT coalesce((serials ->> %s)::integer, 0) FROM document WHERE id = %s", (kind, document_id)
    )
    found = await cursor.fetchone()
    given = 0 if found is None else int(found[0])
    nodes = (await given_under(connection, document_id, iri)).nodes
    names: list[tuple[str, UUID]] = []
    for row in unnamed:
        given += 1
        while (name := f"{iri}/{kind}-{given}") in nodes:
            given += 1
        names.append((name, row))
    async with connection.cursor() as writing:
        await writing.executemany(
            sql.SQL("UPDATE {} SET iri = %s WHERE id = %s").format(sql.Identifier(table)),
            names,
        )
    await connection.execute(
        "UPDATE document SET serials = serials || jsonb_build_object(%s::text, %s::integer) WHERE id = %s",
        (kind, given, document_id),
    )
    return len(unnamed)
