"""What the walks over the reading routes share (tests/test_reading_path.py and
tests/test_third_party_reading.py): the app's own list of them, and what they are asked about - a frozen
import from MEM-Schule with a value for every parameter, and a published document with a mark in each field of
its wording."""

import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import psycopg
from fastapi.routing import APIRoute, iter_route_contexts
from psycopg.types.json import Jsonb

from app.core.storage import FileSystemStorage
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED, REJECTED
from app.db.occupations import review_occupation
from app.domain.alignment import target_iri
from app.domain.l1 import WORDING_FIELDS
from app.domain.occupation import OccupationName
from app.domain.wording import text_hash
from tests.api.test_alignments import load
from tests.api.test_concepts_export import interpreted
from tests.api.test_documents import an_account
from tests.api.test_exports import DOC, an_import
from tests.api.test_occupations import writing
from tests.api.whole_document import Whole, a_whole_document
from tests.db.alignment_rows import add_alignment
from tests.db.authority_rows import entry
from tests.db.l1 import CV, publish
from tests.db.occupation_rows import BASE, a_link, directory, of_esco, specification
from tests.db.test_authority_search import iri
from tests.filled_document import FROZEN, fill
from tests.wording_fields import WORDING

INTERNAL = "http://testserver:9000"
DOCUMENT = "/api/v1/documents/{document_id}"
ITEMS = ("Q900000001", "Q900000002")


def until_ready(client: Any) -> None:
    """The pool opens beside the app's start, and /ready gives its first connection 2 s: on a busy server
    that is not enough, and no route is to blame for it."""
    ends = time.monotonic() + 30
    while (answer := client.get(f"{INTERNAL}/ready")).status_code != 200:
        assert time.monotonic() < ends, answer.text
        time.sleep(0.2)


def reading_routes(app: Any) -> list[tuple[str, list[str]]]:
    """Each route the app answers a GET on, with the query parameters it requires."""
    routes = []
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        if "GET" in (getattr(route, "methods", None) or ()):
            asked = route.dependant.query_params if isinstance(route, APIRoute) else []
            routes.append(
                (str(context.path), [each.alias for each in asked if each.field_info.is_required()])
            )
    assert "/api/v1/documents/{document_id}/concepts.ttl" in dict(routes)
    return routes


def query_parameters(app: Any) -> dict[str, list[str]]:
    """Every parameter of the query each of those routes takes, required or not."""
    return {
        str(context.path): [each.alias for each in route.dependant.query_params]
        for context in iter_route_contexts(app.routes)
        if isinstance(route := context.original_route, APIRoute) and "GET" in (route.methods or ())
    }


def everything(url: str, files: FileSystemStorage) -> dict[str, str]:
    """A value of every parameter a GET route takes: a frozen import, which every export takes, interpreted,
    its entry's file in the store, a job, and authority data with an entry for the words asked."""
    owner, _ = an_account(url)
    document, link = interpreted(url, owner, vocational(url, owner))
    concept = aligned(url, link)
    with psycopg.connect(url, autocommit=True) as connection:

        def one(query: str, value: object = document) -> str:
            row = connection.execute(query, (value,)).fetchone()
            assert row is not None
            return str(row[0])

        source = one("SELECT source_id FROM document WHERE id = %s")
        key = one("SELECT f.storage_key FROM source s JOIN source_file f ON f.id = s.file_id WHERE s.id = %s",
                  UUID(source))  # fmt: skip
        files.put(key, b"%PDF-1.7 (invented)")
        connection.execute("INSERT INTO job_lane (lane) VALUES (%s)", (str(owner),))
        job = one("INSERT INTO job (id, kind, lane, payload) VALUES (gen_random_uuid(), 'source.fetch', %s,"
                  " '{}') RETURNING id", str(owner))  # fmt: skip
        batch = _a_batch(connection, owner, source, document)
        return {
            "account_id": str(owner), "batch_id": batch, "job_id": job, "source_id": source,
            "document_id": document,
            "node_id": one("SELECT id FROM node WHERE document_id = %s"),
            "statement_id": one("SELECT id FROM statement WHERE document_id = %s"),
            "concept_id": str(concept), "sector": "school", "page": "1", "q": "Strom", "kind": "unreviewed",
        }  # fmt: skip


def vocational(url: str, owner: UUID) -> str:
    """A frozen import of vocational education, with a specification that trains for an occupation of the KldB
    and one whose words name two; its id."""
    falter, knicker = OccupationName("99998", "Stromfalter/in"), OccupationName("99999", "Stromknicker/in")
    document = UUID(an_import(url, owner, frozen=False, sector_iri=CV + "sec_vocational"))

    async def written(connection: psycopg.AsyncConnection) -> None:
        await directory(connection, falter, knicker)
        of = await specification(connection, document, falter.name)
        await specification(connection, document, "Stromfalter und Stromknicker", key="b")
        await connection.execute("UPDATE specification SET iri = %s || '/spec/' || key", (DOC,))
        await connection.execute(
            "UPDATE document SET iri = %s, frozen_at = now() WHERE id = %s", (DOC, document)
        )
        link = await a_link(connection, document, of, falter)
        await review_occupation(connection, document, link, CONFIRMED, revision=1, base=BASE)

    writing(url, written)
    return str(document)


def aligned(url: str, link: UUID) -> UUID:
    """A release of each source beside the KldB with an entry for "Strom", their introductions,
    and the concept ``link`` leads to aligned to one item for certain and to another as a proposal; its id."""
    load(url, "wikidata", entry(ITEMS[0], "Strom (Physik)"), entry(ITEMS[1], "Strom (Technik)"))
    load(url, "wikipedia", *(
        entry(item, label, kind="article", description="Erfunden.")
        for item, label in zip(ITEMS, ("Strom (Physik)", "Strom (Technik)"), strict=True)
    ))  # fmt: skip
    load(url, "gnd", entry("900000001", "Strom"))
    load(url, "esco", entry(iri(1), "Strom messen", kind="skill"), of_esco(2, "Stromfalter"))
    with psycopg.connect(url, autocommit=True) as connection:
        row = connection.execute("SELECT concept_id FROM concept_link WHERE id = %s", (link,)).fetchone()
        assert row is not None
        concept: UUID = row[0]
        for item, label, status in (
            (ITEMS[0], "Strom (Physik)", CONFIRMED),
            (ITEMS[1], "Strom (Technik)", PROPOSED),
        ):
            target = {"target_iri": target_iri("wikidata", item), "target_label": label}
            add_alignment(connection, concept, **target, review_status_iri=status)
    return concept


@dataclass(frozen=True)
class Mark:
    """A word of the published document that stands in one column of one row and nowhere else."""

    column: str  # of WORDING, and the key within it
    row: str  # as tests/api/whole_document.py names it
    status: str | None  # of the row, an anchor's of what it is of
    text: str

    @property
    def told(self) -> bool:
        """Whether others are told it once the rights of the entry are open: content until it is rejected,
        interpretation once it is confirmed, neither under a row that is not told."""
        if self.row.endswith("under it") or self.row in THE_EDITORS or self.column in NO_ROUTE_READS:
            return False
        if self.column.partition(".")[0] in INTERPRETATION:
            return self.status == CONFIRMED and self.row not in UNTOLD_LINKS
        return self.status != REJECTED


@dataclass(frozen=True)
class Published:
    whole: Whole
    values: Mapping[str, str]  # of every parameter a GET route takes
    marks: tuple[Mark, ...]


# what every mark begins with: a wording cut short is found by it as well
MARK = "Pruefzeichen-"
# columns no route reads, and a row whose passage is told to who edits alone (app/exports/kern_rows.py)
NO_ROUTE_READS = {"conversion.markdown", "frame_part.content.unbekannt"}
THE_EDITORS = {"anchor of rule"}
INTERPRETATION = {"decomposition", "concept_link", "occupation_link"}
# confirmed, but of a decomposition that is not told, of a title or a wording before, or to a proposed concept
UNTOLD_LINKS = {
    "decomposition outdated", "link to a proposal", "link of an open one", "link of an outdated one",
    "link of the node, outdated", "link of the title before",
}  # fmt: skip
# the rows of a column's table that are the document's, with the status of each: an anchor's is that of the
# row it is of; a specification, a conversion and a block have none
_OF_THE_DOCUMENT = "SELECT id, {status} FROM {table} t WHERE document_id = %(document)s ORDER BY id"
_STATUS = dict.fromkeys(("applicability_context", "assessment", "concept_link", "decomposition", "frame_part",
                         "occupation_link", "statement"), "review_status_iri") | {
    "specification": "NULL",
    "anchor": "(SELECT h.review_status_iri FROM (SELECT id, review_status_iri FROM node"
    " UNION ALL SELECT id, review_status_iri FROM statement"
    " UNION ALL SELECT id, review_status_iri FROM frame_part"
    ") h WHERE h.id = coalesce(t.node_id, t.statement_id, t.frame_part_id))",
}  # fmt: skip
_OF_THE_CONVERSION = {
    "conversion.markdown": "SELECT id, NULL FROM conversion WHERE id = %(conversion)s",
    "document_block.text": "SELECT block_id, NULL FROM document_block WHERE conversion_id = %(conversion)s",
    "document_block.cells": "SELECT block_id, NULL FROM document_block WHERE conversion_id = %(conversion)s"
    " AND cells IS NOT NULL",
}
# the texts held in a column, by the way to each
_HELD: dict[str, list[tuple[str, ...]]] = {
    "statement.details": [(name,) for name in WORDING_FIELDS],
    "frame_part.content": [("verbatim",), ("optionTexts",), ("unbekannt",)],
    "document_block.cells": [("0", "text")],
}


def published_document(url: str, files: FileSystemStorage) -> Published:
    """A document of a conversion and its runs, frozen and published, of an entry of no account: with a mark
    in every field of its wording (tests/wording_fields.py), on confirmed, proposed and rejected rows. Its own
    copy of the rights says ``amtlich``, whatever the entry says: nothing may ask it."""
    made = a_whole_document(url)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, made.document)
    whole = fill(url, made)
    with psycopg.connect(url, autocommit=True) as connection:
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        connection.execute("UPDATE document SET rights_status = 'amtlich' WHERE id = %s", (whole.document,))
        _a_table(connection, whole)
        marks = [mark for column in sorted(WORDING) if column.islower()
                 for mark in _marked(connection, whole, column)]  # fmt: skip
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
        file = connection.execute(
            "UPDATE source s SET owner_id = NULL, title = 'Lehrplan Ganz', country = 'DE-NW'"
            " FROM source_file f WHERE s.id = %s AND f.id = s.file_id RETURNING f.storage_key",
            (whole.source,),
        ).fetchone()
        batch = _a_batch(connection, whole.owner, whole.source, whole.document)
    assert file is not None
    marks.append(Mark("source_file", "source", None, f"{MARK}source_file-Z"))
    files.put(file[0], marks[-1].text.encode())
    rows = {f"{name}_id": str(whole.rows[name]) for name in ("work", "node", "statement", "concept", "job")}
    return Published(whole, rows | {
        "account_id": str(whole.owner), "batch_id": batch, "source_id": str(whole.source),
        "document_id": str(whole.document), "sector": "vocational", "region": "DE-NW", "country": "DE-NW",
        "status": "acquired", "provenance": "upload", "system": "wikidata", "page": "1", "q": "Strom",
        "kind": "unreviewed",
    }, tuple(marks))  # fmt: skip


def _a_batch(connection: psycopg.Connection, owner: object, source: object, document: object) -> str:
    """A batch of ``owner``'s with the document made of the entry in it."""
    batch = str(uuid4())
    connection.execute("INSERT INTO batch (id, account_id, title) VALUES (%s, %s, 'Physik')", (batch, owner))
    connection.execute(
        "INSERT INTO batch_item (batch_id, position, source_id, document_id, sector)"
        " VALUES (%s, 1, %s, %s, 'school')",
        (batch, source, document),
    )
    return batch


def _a_table(connection: psycopg.Connection, whole: Whole) -> None:
    """A table on the page asked for, in place of the block on the page after it."""
    conversion = whole.rows["conversion"]
    connection.execute("DELETE FROM document_block WHERE conversion_id = %s AND page = 2", (conversion,))
    cell = {"id": "T1:r1c1", "page": 1, "row": 1, "column": 1, "text": "", "header": False}
    connection.execute(
        "INSERT INTO document_block (conversion_id, block_id, page, last_page, seq, kind, text, x0, top, x1,"
        " bottom, bold, italic, cells)"
        " VALUES (%s, 'p1-b2', 1, 1, 2, 'table', '', 0, 0, 1, 1, false, false, %s)",
        (conversion, Jsonb([cell])),
    )


def _marked(connection: psycopg.Connection, whole: Whole, column: str) -> list[Mark]:
    """The marks written into the column, one for each of its rows and each text held in it."""
    table, name = column.split(".")
    asked = _OF_THE_CONVERSION.get(column) or _OF_THE_DOCUMENT.format(table=table, status=_STATUS[table])
    ids = {"document": whole.document, "conversion": whole.rows["conversion"]}
    key = "block_id" if table == "document_block" else "id"
    marks = []
    for row, status in connection.execute(asked, ids).fetchall():
        named = whole.named().get(str(row), str(row))
        for way in _HELD.get(column, [()]):
            held = ".".join((column, *way))
            text = _text(held, named)
            if name == "text_hash":
                text = text_hash(_text("statement.verbatim", named))
                _read_anew(connection, whole.document, row, text)
            if column == "specification.field_text":  # says what the link reads in it
                text = f"{text}, {_text('occupation_link.mention_text', 'occupation link')}"
            value = Jsonb([text] if way == ("optionTexts",) else text) if way else text
            to = f"jsonb_set({name}, '{{{','.join(way)}}}', %(value)s)" if way else "%(value)s"
            connection.execute(
                f"UPDATE {table} SET {name} = {to} WHERE {key} = %(row)s",  # noqa: S608 - the tests' own names
                {"value": value, "row": row},
            )
            marks.append(Mark(held, named, status, text))
    return marks


def _text(column: str, row: str) -> str:
    return f"{MARK}{column}-{re.sub('[^a-z0-9]+', '-', row)}-Z"


def _read_anew(connection: psycopg.Connection, document: UUID, statement: UUID, text: str) -> None:
    """What was read of the statement as it stands is of its marked wording now; what was outdated stays."""
    for table in ("decomposition", "concept_link"):
        connection.execute(
            f"UPDATE {table} t SET text_hash = %s FROM statement s"  # noqa: S608 - the tests' own names
            " WHERE t.document_id = %s AND s.id = %s AND t.text_hash = s.text_hash",
            (text, document, statement),
        )
