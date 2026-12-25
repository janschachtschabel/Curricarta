"""What the map holds of a document, written as it is frozen (plan M4, V2, V16; app/db/freezing.py, in its
transaction, under the tree's lock): what its curricula are counted by. The same function writes it anew for
a later state of the rules (app/domain/map_rules.py). Whatever else the map stores of a document is written
here."""

from uuid import UUID

import psycopg

from app.db.facets import write_facets


async def write_map(connection: psycopg.AsyncConnection, document_id: UUID) -> None:
    await write_facets(connection, document_id)
