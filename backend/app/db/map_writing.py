"""What the map holds of a document, written as it is frozen (plan M4, V2, V16; app/db/freezing.py, in its
transaction, under the tree's lock): what its curricula are counted by, its numbers, and the words it is
searched by. The same function writes it anew for a later state of the rules (app/domain/map_rules.py;
python -m app.db.map_rules). Whatever else the map stores of a document is written here."""

from uuid import UUID

import psycopg

from app.db.document_measures import write_measures
from app.db.facets import write_facets
from app.db.section_words import write_section_words


async def write_map(connection: psycopg.AsyncConnection, document_id: UUID) -> None:
    await write_facets(connection, document_id)
    await write_measures(connection, document_id)
    await write_section_words(connection, document_id)
