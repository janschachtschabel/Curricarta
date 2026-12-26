"""``python -m app.db.map_rules``: what the map holds of the documents frozen before the rules it is told by
were what they are now (app/domain/map_rules.py), or by an image that did not write it - written anew, once
after an update that raises their state (plan M4 A3).

Until then such a document stays where it is on the map: ``older_rules`` tells it, and ``not_counted`` the one
of which something was never written. One without the words it is searched by (app/db/section_words.py,
``no_words``) is due too: the search says of it that it cannot be searched yet.
No change of the rules empties the map.

Each document is written as its freeze would write it now (app/db/map_writing.py), in a transaction of its own
under its tree's lock, which a freeze and whoever sets a fact by hand take too; that it is still due is asked
again under the lock, so a second run beside the first finds nothing left. A fact set by hand stays, its row
is of the new state then. A document of which later rules than this image's wrote anything is left whole.
Repeatable: a run with nothing due changes nothing. To be run once no replica of the image before freezes any
more: what such a one freezes after is due again.

Prints one line of JSON, counts alone - ``documents`` written, ``failed`` - and ends with exit code 0, or 1
where one failed: that one stays as it was, named in the log by its id and the kind of its error, never by
what the database says of a row; the others are written. What ends the run
itself - the database gone - is one log line and exit code 1, and what was written until then stays.
"""

import asyncio
import json
import logging
import sys
from dataclasses import asdict, dataclass
from uuid import UUID

import psycopg

from app.db.map_writing import write_map
from app.db.nodes import lock_tree
from app.db.pool import CONNECTION_OPTIONS
from app.db.section_words import no_words
from app.domain.map_rules import MAP_RULES

log = logging.getLogger("app.db.map_rules")  # also when run as __main__


def not_counted(alias: str) -> str:
    """Whether something of the frozen document ``alias`` was never written: its numbers, or what one of its
    specifications is counted by."""
    return f"""(NOT EXISTS (SELECT FROM document_measure number
        WHERE number.document_id = {alias}.id AND number.measure = 'nodes')
    OR EXISTS (SELECT FROM specification told LEFT JOIN specification_facet facet
        ON facet.specification_id = told.id
        WHERE told.document_id = {alias}.id AND facet.specification_id IS NULL))"""  # noqa: S608 - fixed parts


def older_rules(alias: str) -> str:
    """Whether all of the frozen document ``alias`` is written, and some of it by older rules than these."""
    return f"""(NOT {not_counted(alias)} AND (
    EXISTS (SELECT FROM document_measure number
        WHERE number.document_id = {alias}.id AND number.rule_version < {MAP_RULES})
    OR EXISTS (SELECT FROM specification_facet facet
        WHERE facet.document_id = {alias}.id AND facet.rule_version < {MAP_RULES})))"""  # noqa: S608 - fixed parts


def _later_rules(alias: str) -> str:
    """Whether later rules than these wrote something of the document ``alias``: a newer image is there, whose
    own command counts what is missing."""
    return f"""(EXISTS (SELECT FROM document_measure number
        WHERE number.document_id = {alias}.id AND number.rule_version > {MAP_RULES})
    OR EXISTS (SELECT FROM specification_facet facet
        WHERE facet.document_id = {alias}.id AND facet.rule_version > {MAP_RULES}))"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Renewed:
    documents: int
    failed: int


async def renew_map(connection: psycopg.AsyncConnection) -> Renewed:
    """Write what is due, as above; how many documents."""
    due = f"""SELECT d.id FROM document d
        WHERE d.frozen_at IS NOT NULL AND ({not_counted("d")} OR {older_rules("d")} OR {no_words("d")})
            AND NOT {_later_rules("d")}"""  # noqa: S608 - fixed parts
    cursor = await connection.execute(due + " ORDER BY d.id")
    documents = failed = 0
    for (document_id,) in await cursor.fetchall():
        try:
            documents += await _renew(connection, document_id, due)
        except Exception as error:  # of this document alone: the others are written
            if connection.closed:
                raise
            failed += 1
            log.error("document %s is not written: %s", document_id, _kind(error))
    return Renewed(documents, failed)


async def _renew(connection: psycopg.AsyncConnection, document_id: UUID, due: str) -> bool:
    """Whether the document was due still once its lock was had, and is written now."""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        cursor = await connection.execute(due + " AND d.id = %s", (document_id,))
        if await cursor.fetchone() is None:
            return False
        await write_map(connection, document_id)
        return True


def _kind(error: Exception) -> str:
    """The error without its message, which may quote a row: its class and what the database calls it."""
    if not isinstance(error, psycopg.Error):
        return type(error).__name__
    said = (type(error).__name__, error.sqlstate, error.diag.constraint_name)
    return " ".join(part for part in said if part)


async def _run(url: str) -> Renewed:
    options = {**CONNECTION_OPTIONS, "application_name": "curricarta-map-rules"}
    async with await psycopg.AsyncConnection.connect(url, autocommit=True, **options) as connection:
        return await renew_map(connection)


def main() -> int:
    from app.core.logging import configure_logging
    from app.core.settings import Settings

    settings = Settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stderr)
    try:
        renewed = asyncio.run(
            _run(settings.database_url.get_secret_value()), loop_factory=asyncio.SelectorEventLoop
        )
    except Exception as error:  # any failure ends the command in one line, never a traceback
        # a server out of reach has no words of a row to quote
        apart = isinstance(error, psycopg.OperationalError) and error.sqlstate is None
        said = " ".join(str(error).split()) if apart else ""
        log.error("counting for the map stopped: %s %s", _kind(error), said)
        return 1
    sys.stdout.write(json.dumps(asdict(renewed)) + "\n")
    sys.stdout.flush()
    return 1 if renewed.failed else 0


if __name__ == "__main__":
    sys.exit(main())
