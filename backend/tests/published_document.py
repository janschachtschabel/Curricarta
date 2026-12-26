"""A published document with a mark in every field of its wording, and what else of it, of its entry and of
its owner is told to nobody who has no part in it: what tests/test_third_party_reading.py walks the reading
routes with (plan M4v A6)."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.core.storage import FileSystemStorage
from app.db.concept_standing import CONFIRMED
from app.db.decompositions import PROPOSED, REJECTED
from app.db.section_words import as_searched
from app.domain.l1 import WORDING_FIELDS
from app.domain.wording import text_hash
from tests.api.whole_document import ADDRESS, Whole, a_whole_document
from tests.db.alignment_rows import ITEM, add_alignment
from tests.db.l1 import publish
from tests.db.searched_plans import write_words
from tests.filled_document import FROZEN, fill
from tests.reading_routes import a_batch
from tests.wording_fields import WORDING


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
    private: bool  # its entry is its owner's, not one of no account

    def told(self, mark: Mark) -> bool:
        """Whether others are told the mark once the rights of the entry are open: a private file never."""
        return mark.told and not (self.private and mark.column == "source_file")

    def untold(self) -> list[str]:
        """What is told to no other account and to no visitor, whatever the rights: the owner, where the file
        lies, the rows they are not shown, and of a private entry all there is."""
        rows = [str(row) for name, row in self.whole.rows.items() if _is_untold(name)]
        always = [OWNER, KEY, str(self.whole.owner), f"sources/{DIGEST}", *rows]
        return always + ([DIGEST, ADDRESS, ENTRY, FILE, RECEIVED, DETOUR] if self.private else [])


# what stands at the beginning of every mark, in its middle and at its end: a wording cut short at either
# side is found by it as well. Letters alone, so that a label's key keeps it
MARK = "Pruefzeichen"
# the owner's name and that of their key; the entry's title, its file's name, the name it came with, and its
# way here
OWNER, KEY = "Eigentuemerin-erfunden", "Schluessel-erfunden"
ENTRY, FILE, RECEIVED = "Eintrag-erfunden", "Datei-erfunden.pdf", "Empfangen-erfunden.pdf"
DETOUR = "https://example.org/umweg-erfunden"
DIGEST = "01" * 32  # tests/api/test_documents.py, ``a_conversion``
# columns no route reads, and a row whose passage is told to who edits alone (app/exports/kern_rows.py)
# (a marker's count is told, never the marker: plan M4 A3)
MARKER = "document_measure.key"
# the words a section is searched by: a search tells the sections, never the words (plan M4 A5)
STEMS = "section_words.words"
NO_ROUTE_READS = {"conversion.markdown", "frame_part.content.unbekannt", MARKER, STEMS}
THE_EDITORS = {"anchor of rule"}
INTERPRETATION = {"decomposition", "concept_link", "occupation_link"}
# confirmed, but of a decomposition that is not told, of a title or a wording before, or to a proposed concept
UNTOLD_LINKS = {
    "decomposition outdated", "link to a proposal", "link of an open one", "link of an outdated one",
    "link of the node, outdated", "link of the title before",
}  # fmt: skip
# rows of the interpretation nobody confirmed, an edition that is not published, and the working state
_UNTOLD_ROWS = UNTOLD_LINKS | THE_EDITORS | {
    "decomposition open", "link open", "occupation link open", "concept open", "edition before", "run X4",
    "run X5", "job",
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


def _is_untold(name: str) -> bool:
    return name in _UNTOLD_ROWS or any(word in name for word in ("rejected", "under it", "outdated"))


def published_document(url: str, files: FileSystemStorage, *, private: bool = False) -> Published:
    """A document of a conversion and its runs, frozen and published, of an entry of no account or,
    ``private``, of its owner's own: with a mark in every field of its wording (tests/wording_fields.py), on
    confirmed, proposed and rejected rows. Its own copy of the rights says ``amtlich``, whatever the entry
    says: nothing may ask it."""
    made = a_whole_document(url)
    with psycopg.connect(url, autocommit=True) as connection:
        publish(connection, made.document)
    whole = fill(url, made)
    with psycopg.connect(url, autocommit=True) as connection:
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        connection.execute("UPDATE document SET rights_status = 'amtlich' WHERE id = %s", (whole.document,))
        _a_table(connection, whole)
        marks = [mark for column in sorted(WORDING - {MARKER, STEMS}) if column.islower()
                 for mark in _marked(connection, whole, column)]  # fmt: skip
        marks.append(_a_counted_marker(connection, whole.document))
        write_words(connection, whole.document)  # as they stand now, the marks among them
        marks.append(_a_searched_word(connection, whole.rows["node"]))
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
        _the_entry(connection, whole, private=private)
        batch = a_batch(connection, whole.owner, whole.source, whole.document)
        for item, label, status in (("6", "Vorgeschlagen", PROPOSED), ("7", "Verworfen", REJECTED)):
            add_alignment(connection, whole.rows["concept"], target_iri=ITEM + item, target_label=label,
                          review_status_iri=status)  # fmt: skip
    marks.append(Mark("source_file", "source", None, _text("source_file", "source")))
    files.put(f"sources/{DIGEST}", marks[-1].text.encode())
    rows = {f"{name}_id": str(whole.rows[name]) for name in ("work", "node", "statement", "concept", "job")}
    return Published(whole, rows | {
        "account_id": str(whole.owner), "source_id": str(whole.source), "document_id": str(whole.document),
        "sector": "vocational", "region": "DE-NW", "country": "DE-NW", "status": "acquired",
        "provenance": "upload", "system": "wikidata", "page": "1", "q": "Strom", "kind": "unreviewed",
        "title": "Ganz", "batch_id": batch,
    }, tuple(marks), private)  # fmt: skip


def reworded(url: str, made: Published) -> list[Mark]:
    """Every wording of the document written anew with ``MARK`` as it is now, and what the map keeps of it,
    with one marker more; the marks as they stand then, without the file's."""
    whole = made.whole
    with psycopg.connect(url, autocommit=True) as connection:
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        marks = [mark for column in sorted(WORDING - {MARKER, STEMS}) if column.islower()
                 for mark in _marked(connection, whole, column)]  # fmt: skip
        for table in FROZEN:
            connection.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
        marks.append(_a_counted_marker(connection, whole.document))
        write_words(connection, whole.document)
        marks.append(_a_searched_word(connection, whole.rows["node"]))
    return marks


def _a_counted_marker(connection: psycopg.Connection, document: UUID) -> Mark:
    """A marker the map counts of the document, its key a mark."""
    mark = Mark(MARKER, "marker", None, _text(MARKER, "marker"))
    connection.execute(
        "INSERT INTO document_measure (document_id, measure, key, value, rule_version)"
        " VALUES (%s, 'marker', %s, 1, 1) ON CONFLICT DO NOTHING",
        (document, mark.text),
    )
    return mark


def _a_searched_word(connection: psycopg.Connection, node: UUID) -> Mark:
    """A word a section is found by that stands in no text of it."""
    mark = Mark(STEMS, "searched word", None, _text(STEMS, "searched word"))
    word = as_searched("%(word)s::text")
    connection.execute(
        f"UPDATE section_words SET words = words || strip(to_tsvector('german', {word}))"  # noqa: S608 - fixed
        " WHERE node_id = %(node)s",
        {"word": mark.text, "node": node},
    )
    return mark


def _the_entry(connection: psycopg.Connection, whole: Whole, *, private: bool) -> None:
    """What the register says of the entry and of who brought it, each in words of its own."""
    connection.execute("UPDATE account SET name = %s WHERE id = %s", (OWNER, whole.owner))
    connection.execute("UPDATE api_key SET label = %s WHERE account_id = %s", (KEY, whole.owner))
    connection.execute(
        "UPDATE source SET owner_id = %s, title = %s, file_name = %s, country = 'DE-NW' WHERE id = %s",
        (whole.owner if private else None, f"{ENTRY} Ganz", FILE, whole.source),
    )
    connection.execute(
        "INSERT INTO acquisition (id, source_id, file_id, method, account_id, chain, received_name)"
        " SELECT gen_random_uuid(), id, file_id, 'url', %s, %s, %s FROM source WHERE id = %s",
        (whole.owner, Jsonb([DETOUR]), RECEIVED, whole.source),
    )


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
    return f"{MARK}-{column}-{MARK}-{re.sub('[^a-z0-9]+', '-', row)}-{MARK}"


def _read_anew(connection: psycopg.Connection, document: UUID, statement: UUID, text: str) -> None:
    """What was read of the statement as it stands is of its marked wording now; what was outdated stays."""
    for table in ("decomposition", "concept_link"):
        connection.execute(
            f"UPDATE {table} t SET text_hash = %s FROM statement s"  # noqa: S608 - the tests' own names
            " WHERE t.document_id = %s AND s.id = %s AND t.text_hash = s.text_hash",
            (text, document, statement),
        )
