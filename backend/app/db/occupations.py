"""The occupations a document's specifications train for (plan M3c F1; migration occupation; cur:occupation):
one for each code and name of the KldB (``occupation_of``), and the links to them, proposed by the rule
(``add_occupation_link``), read (``occupations_of``) and reviewed (``review_occupation``).

An occupation is everyone's and names no document. It gets its IRI as a link to it is first confirmed, and
keeps it whatever becomes of that link: from then on it is aligned to ESCO (app/db/alignment_source.py). What
a person decided on stays, whatever the specification or a new release of the KldB says since.
"""

from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final
from uuid import UUID

import psycopg
from psycopg.rows import class_row, dict_row

from app.db.access import SHOWN, interpretation_shown
from app.db.anchors import CV, new_entity
from app.db.concept_review import NoIriBase
from app.db.concept_standing import CONFIRMED
from app.db.concepts import lock_concepts
from app.db.decompositions import HUMAN, LINK_DECIDED, PROPOSED, REJECTED
from app.db.interpretation_review import StaleInterpretation
from app.db.nodes import lock_tree
from app.db.source_queries import Reader
from app.domain.l1 import REVIEW_STATUSES
from app.domain.occupation import OccupationName, occupation_iri, occupation_key
from app.vocab.form_values import FieldError

_SPECIFICATIONS = f"""
WITH RECURSIVE {SHOWN}
SELECT s.id, CASE WHEN a.whole THEN s.field_text END, s.title FROM specification s CROSS JOIN asked a
WHERE s.document_id = %(document)s ORDER BY s.key, s.id
"""  # noqa: S608 - fixed parts
# a link its reader is told: every one who edits the document, a confirmed one others
_LINK_TOLD = f"(a.edits OR {interpretation_shown('l')})"
_STANDING: Final = f"""
WITH RECURSIVE {SHOWN}
SELECT l.specification_id, l.id, o.kldb_code, o.label_key,
    CASE WHEN a.whole THEN l.mention_text END AS mention_text, {LINK_DECIDED} AS decided,
    l.review_status_iri = %(rejected)s AS rejected
FROM occupation_link l JOIN occupation o ON o.id = l.occupation_id CROSS JOIN asked a
WHERE l.document_id = %(document)s AND {_LINK_TOLD} ORDER BY l.id
"""  # noqa: S608 - fixed parts
_KNOWN = "SELECT id FROM occupation WHERE kldb_code = %s AND label_key = %s"
_NEW = """
INSERT INTO occupation (id, name, label_key, kldb_code, kldb_version) VALUES (%s, %s, %s, %s, %s)
"""
_LINK = """
INSERT INTO occupation_link (id, document_id, specification_id, occupation_id, mention_text, origin_scheme,
    origin_iri, rule_id, method_scheme, method_iri, review_status_scheme, review_status_iri, confidence,
    run_id)
VALUES (%(id)s, %(document)s, %(specification_id)s, %(occupation_id)s, %(mention_text)s, %(origins)s,
    %(origin)s, %(rule_id)s, %(methods)s, %(method)s, %(statuses)s, %(proposed)s, %(confidence)s, %(run_id)s)
"""
_OF = f"""
WITH RECURSIVE {SHOWN}
SELECT l.id, l.specification_id, l.occupation_id,
    CASE WHEN %(all)s THEN o.name END AS name, o.kldb_code, o.kldb_version, o.iri,
    CASE WHEN a.whole THEN l.mention_text END AS mention_text,
    l.origin_iri AS origin, l.rule_id, l.method_iri AS method, l.review_status_iri AS review_status,
    l.confidence, l.revision
FROM occupation_link l JOIN occupation o ON o.id = l.occupation_id
    JOIN specification s ON s.id = l.specification_id CROSS JOIN asked a
WHERE l.document_id = %(document)s AND {_LINK_TOLD} ORDER BY s.key, l.id
"""  # noqa: S608 - fixed parts
_REVIEWED = """
SELECT l.revision, l.review_status_iri, l.occupation_id, o.iri
FROM occupation_link l JOIN occupation o ON o.id = l.occupation_id WHERE l.document_id = %s AND l.id = %s
"""
_NAME = "UPDATE occupation SET iri = %s, revision = revision + 1, updated_at = now() WHERE id = %s"
_SET = """
UPDATE occupation_link SET review_status_iri = %s, revision = revision + 1, updated_at = now() WHERE id = %s
"""


@dataclass(frozen=True)
class LinkStanding:
    """A link as the rule looks at it: to which occupation, and whether a person ``decided`` on it, or
    ``rejected`` it."""

    id: UUID
    kldb_code: str
    label_key: str
    mention_text: str | None
    decided: bool
    rejected: bool


@dataclass(frozen=True)
class SpecificationSaid:
    """What a specification says of its field, and its links."""

    id: UUID
    field_text: str | None
    title: str
    links: tuple[LinkStanding, ...]

    @property
    def texts(self) -> tuple[str, ...]:
        """Its texts, in the order they are read in."""
        return tuple(text for text in (self.field_text, self.title) if text)


@dataclass(frozen=True)
class NewOccupationLink:
    """A link as it is proposed, the values of lists by their IRIs; ``mention_text`` are the specification's
    words for the occupation, none where a person chose one it does not say."""

    specification_id: UUID
    occupation_id: UUID
    mention_text: str | None
    origin: str
    rule_id: str | None
    method: str
    confidence: Decimal | None
    run_id: UUID | None


@dataclass(frozen=True)
class OccupationLink:
    """A link and its occupation, as they stand."""

    id: UUID
    specification_id: UUID
    occupation_id: UUID
    name: str | None  # the directory's, which the editors alone are told, and the service
    kldb_code: str
    kldb_version: str
    iri: str | None
    mention_text: str | None
    origin: str
    rule_id: str | None
    method: str
    review_status: str
    confidence: Decimal | None
    revision: int


async def specifications_said(
    connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader
) -> list[SpecificationSaid]:
    """The document's specifications with their links, rejected ones too, as ``reader`` is told them: who does
    not edit the document only the confirmed ones, and the words where its wording is told."""
    asked = reader.binds() | {"document": document_id}
    links: dict[UUID, list[LinkStanding]] = {}
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_STANDING, asked | {"human": HUMAN, "proposed": PROPOSED, "rejected": REJECTED})
        for row in await rows.fetchall():
            links.setdefault(row.pop("specification_id"), []).append(LinkStanding(**row))
    cursor = await connection.execute(_SPECIFICATIONS, asked)
    return [
        SpecificationSaid(row, field_text, title, tuple(links.get(row, ())))
        for row, field_text, title in await cursor.fetchall()
    ]


async def sector_of(connection: psycopg.AsyncConnection, document_id: UUID) -> str | None:
    """The document's sector now; None where there is no such document any more."""
    row = await (
        await connection.execute("SELECT sector_iri FROM document WHERE id = %s", (document_id,))
    ).fetchone()
    return None if row is None else str(row[0])


async def kldb_names(
    connection: psycopg.AsyncConnection, ids: Collection[UUID]
) -> dict[UUID, OccupationName]:
    """The code and the name of each occupation of ``ids``; an id of none is left out."""
    cursor = await connection.execute(
        "SELECT id, kldb_code, name FROM occupation WHERE id = ANY(%s)", (list(ids),)
    )
    return {row: OccupationName(code, name) for row, code, name in await cursor.fetchall()}


async def occupation_of(connection: psycopg.AsyncConnection, name: OccupationName, version: str) -> UUID:
    """The occupation of the code and name of the KldB's release ``version``, a new one where there is none:
    one for all the forms of a name, under the name and version it was made with. The caller holds
    ``lock_concepts``."""
    key = occupation_key(name.name)
    known = await (await connection.execute(_KNOWN, (name.code, key))).fetchone()
    if known is not None:
        return UUID(str(known[0]))
    made = await new_entity(connection, "occupation")
    await connection.execute(_NEW, (made, name.name, key, name.code, version))
    return made


async def add_occupation_link(
    connection: psycopg.AsyncConnection, document_id: UUID, link: NewOccupationLink
) -> UUID:
    """Propose the link. The caller holds the tree's lock and has seen that the specification has none to the
    occupation."""
    made = await new_entity(connection, "occupation_link")
    values: dict[str, Any] = vars(link) | {
        "id": made, "document": document_id, "origins": CV + "Origins", "methods": CV + "Methods",
        "statuses": CV + "ReviewStatuses", "proposed": PROPOSED,
    }  # fmt: skip
    await connection.execute(_LINK, values)
    return made


async def drop_occupation_links(connection: psycopg.AsyncConnection, ids: Collection[UUID]) -> None:
    """Take away links nobody decided on, as the caller has seen under the tree's lock."""
    await connection.execute("DELETE FROM occupation_link WHERE id = ANY(%s)", (list(ids),))


async def occupations_of(
    connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader
) -> list[OccupationLink]:
    """The document's links to occupations, rejected ones too, by its specifications, as ``reader`` is told
    them (``specifications_said``)."""
    async with connection.cursor(row_factory=class_row(OccupationLink)) as rows:
        await rows.execute(_OF, reader.binds() | {"document": document_id})
        return await rows.fetchall()


async def review_occupation(
    connection: psycopg.AsyncConnection, document_id: UUID, link_id: UUID, status: str, *, revision: int,
    base: str | None,
) -> int:  # fmt: skip
    """Set the review status ``status`` (an IRI of cv:ReviewStatuses) of the document's link as it stood at
    ``revision``; its revision after, the same where it had the status. The first confirmation of a link to
    an occupation gives that its IRI under ``base``; one it has stays, whatever is decided later or the base
    is by then. FieldError for no such status, StaleInterpretation - also where the document has no such link
    (any more) - or NoIriBase, and then nothing is changed. A job's row is locked before, never after."""
    if status not in REVIEW_STATUSES:
        raise FieldError("status", "not_offered")
    async with connection.transaction():
        await lock_tree(connection, document_id)
        await lock_concepts(connection)
        row = await (await connection.execute(_REVIEWED, (document_id, link_id))).fetchone()
        if row is None or row[0] != revision:
            raise StaleInterpretation({link_id: None if row is None else row[0]})
        _, stands, occupation, iri = row
        if stands == status:
            return revision
        if status == CONFIRMED and iri is None:
            if base is None:
                raise NoIriBase("the service names no IRI base (IRI_BASE)")
            await connection.execute(_NAME, (occupation_iri(base, occupation), occupation))
        await connection.execute(_SET, (status, link_id))
        return revision + 1
