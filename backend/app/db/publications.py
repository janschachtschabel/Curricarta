"""A frozen document published to every account, and taken back (plan M4v A4; table publication): from then on
whoever asks reads it, or reads it no more (app/db/access.py).

Its entry is one of no account, or the publisher's own. Another account's is private to that account, and
nobody publishes it in its place, whoever made the document (``PrivateEntry``). That is asked in the
statement that writes the row, with the entry held, so that neither its account nor its rights change before
the publication stands; so is whether these are still the ones the publisher was shown (``RightsChanged``).
What may never be published - a draft, an import from MEM-Schule - the database refuses itself (``Unfit``).
Who may publish at all is the API's to ask (app/api/publication.py).

To take it back is any editor's, and without that role the owner's of its entry, whoever made the document: it
is their file that is shown. That it was taken back, and when, stays noted for the editors' list (table
publication_withdrawn): the audit log is deleted after its time. Asked in the statement that takes the row,
the entry held as above (``NotTheirs``).
"""

from typing import Literal
from uuid import UUID

import psycopg
from psycopg import errors

from app.db.source_queries import Reader
from app.sources.register import RightsStatus

# the trigger's names of what is not published (publication_fits, migration publication)
_UNFIT: dict[str | None, Literal["not_frozen", "mem_import"]] = {
    "not_frozen": "not_frozen", "mem_import": "mem_import",
}  # fmt: skip


def entry_theirs(alias: str) -> str:
    """Whether the entry ``alias`` is one a document of which the reader may publish. Never NULL."""
    return f"({alias}.owner_id IS NULL OR {alias}.owner_id = %(me)s)"


# whether the editors' lists tell of the document ``d`` of the entry ``s`` (app/db/settling.py), and of the
# work ``w``: known by such a document, or by none at all. Never NULL. Binds: Reader.binds()
LISTS_DOCUMENT = f"(d.mem_iri IS NULL AND {entry_theirs('s')})"
LISTS_WORK = f"""(w.id NOT IN (SELECT d.work_id FROM document d WHERE d.work_id IS NOT NULL)
    OR w.id IN (SELECT d.work_id FROM document d JOIN source s ON s.id = d.source_id
        WHERE d.work_id IS NOT NULL AND {LISTS_DOCUMENT}))"""  # noqa: S608 - fixed parts


_PUBLISH = f"""
WITH asked AS MATERIALIZED (
    SELECT d.id, s.rights_status AS rights, {entry_theirs("s")} AS theirs,
        (%(seen)s::text IS NULL OR s.rights_status = %(seen)s) AS as_seen
    FROM document d JOIN source s ON s.id = d.source_id WHERE d.id = %(document)s FOR SHARE OF s
), made AS (
    INSERT INTO publication (document_id, audience, published_by)
    SELECT a.id, 'accounts', %(me)s FROM asked a WHERE a.theirs AND a.as_seen
    ON CONFLICT (document_id) DO NOTHING RETURNING document_id
)
SELECT a.theirs, a.as_seen, a.rights, EXISTS (SELECT FROM made) FROM asked a
"""  # noqa: S608 - fixed parts
# whose it is to take the publication of a document of the entry ``s`` back: asked by the statement
# that does, and told of a document to who reads it (app/db/documents.py)
WITHDRAWABLE = "(%(all)s OR coalesce(s.owner_id = %(me)s, false))"
_WITHDRAW = f"""
WITH asked AS MATERIALIZED (
    SELECT d.id, s.rights_status AS rights, {WITHDRAWABLE} AS theirs
    FROM document d JOIN source s ON s.id = d.source_id WHERE d.id = %(document)s FOR SHARE OF s
), gone AS (
    DELETE FROM publication p USING asked a WHERE p.document_id = a.id AND a.theirs RETURNING p.document_id
), noted AS (
    INSERT INTO publication_withdrawn (document_id) SELECT document_id FROM gone
    ON CONFLICT (document_id) DO UPDATE SET withdrawn_at = excluded.withdrawn_at
)
SELECT a.theirs, a.rights, EXISTS (SELECT FROM gone) FROM asked a
"""  # noqa: S608 - fixed parts
_OF_DOCUMENT = "publication_document_id_fkey"


class PrivateEntry(Exception):
    """The document's entry is another account's."""


class RightsChanged(Exception):
    """The entry's rights status is another than the one the publisher was shown."""


class NotTheirs(Exception):
    """To take the document's publication back is not the reader's: no editor, nor its entry's owner."""


class Unfit(Exception):
    """A document that is never published as it is: ``code`` says why."""

    def __init__(self, code: Literal["not_frozen", "mem_import"]) -> None:
        super().__init__(code)
        self.code = code


async def publish(
    connection: psycopg.AsyncConnection, reader: Reader, document_id: UUID, seen: RightsStatus | None = None
) -> str | None:
    """Publish the document to every account, ``reader`` the one who does: the rights status its entry had
    then, or None where it was published already or there is no such document. ``seen``: the status they were
    shown, by which others will be told its wording. PrivateEntry, RightsChanged or Unfit, and then nothing
    is changed."""
    try:
        async with connection.transaction():
            asked = reader.binds() | {"document": document_id, "seen": seen}
            cursor = await connection.execute(_PUBLISH, asked)
            found = await cursor.fetchone()
    except errors.CheckViolation as refused:
        if (code := _UNFIT.get(refused.diag.constraint_name)) is None:
            raise
        raise Unfit(code) from refused
    except errors.ForeignKeyViolation as refused:  # the draft deleted while its entry was waited for
        if refused.diag.constraint_name != _OF_DOCUMENT:
            raise
        return None
    if found is None:
        return None
    theirs, as_seen, rights, made = found
    if not theirs:
        raise PrivateEntry(f"the entry of document {document_id} is another account's")
    if not as_seen:
        raise RightsChanged(f"the entry of document {document_id} is {rights}, not {seen}")
    return str(rights) if made else None


async def withdraw(connection: psycopg.AsyncConnection, reader: Reader, document_id: UUID) -> str | None:
    """Take the document's publication back, ``reader`` the one who does: the rights status its entry has now,
    None where it had none. NotTheirs, and then nothing is changed."""
    cursor = await connection.execute(_WITHDRAW, reader.binds() | {"document": document_id})
    found = await cursor.fetchone()
    if found is None:
        return None
    theirs, rights, gone = found
    if not theirs:
        raise NotTheirs(f"the publication of document {document_id} is not theirs to take back")
    return str(rights) if gone else None
