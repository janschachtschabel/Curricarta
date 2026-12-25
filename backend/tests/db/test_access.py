"""Who reads a document and who edits it (app/db/access.py; plan M4v A1): its owner and the editors both,
every other account reads a published one alone; and how much of its wording a reader is told, by the rights
of its entry and THIRD_PARTY_VERBATIM, the stricter of the two."""

import uuid
from collections.abc import AsyncIterator
from typing import Any, get_args

import psycopg
import pytest

from app.db.access import WORDING, Level
from app.db.assessments import DOCUMENT_OF_ASSESSMENT
from app.db.document_meta import set_metadata
from app.db.documents import documents_of, get_document, get_editable_document
from app.db.editing import DOCUMENT, DOCUMENT_OF_NODE, target_of
from app.db.migrate import migrate
from app.db.placements import DOCUMENT_OF_PLACEMENT
from app.db.rules import DOCUMENT_OF_RULE
from app.db.source_queries import Reader
from app.db.statement_editing import DOCUMENT_OF_STATEMENT
from app.db.tree import read_tree
from app.db.values import DOCUMENT_OF_SPECIFICATION
from app.vocab.form_values import FieldError
from tests.db.l1 import (
    add_conversion,
    add_document,
    add_run,
    frozen_document,
    listed_values,
    publish,
)
from tests.db.l2 import seed_l2_vocabulary
from tests.db.test_freeze_schema import filled

pytestmark = [pytest.mark.pg, pytest.mark.anyio]

LEVELS: tuple[Level, ...] = ("hidden", "quote", "full")  # the strictest first
# what an entry of each status lets others be told at most
ALLOWED: dict[str | None, Level] = {
    "amtlich": "full", "offen_lizenziert": "full", "geschuetzt": "quote", "unklar": "hidden",
    None: "hidden", "erfunden": "hidden",
}  # fmt: skip


@pytest.fixture
def sync(database_url: str) -> Any:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_l2_vocabulary(opened)
        yield opened


@pytest.fixture
async def connection(sync: psycopg.Connection, database_url: str) -> AsyncIterator[psycopg.AsyncConnection]:
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as opened:
        yield opened


@pytest.fixture
def made(sync: psycopg.Connection) -> dict[str, Any]:
    """A frozen document with a row of every kind."""
    rows = filled(sync)
    rows["rule"] = sync.execute(
        "UPDATE frame_part SET part_kind = 'rules' WHERE id = %s RETURNING id", (rows["frame_part"],)
    ).fetchone()[0]  # type: ignore[index]
    sync.execute(
        "UPDATE document SET iri = 'https://example.org/doc/a', frozen_at = now() WHERE id = %s",
        (rows["document"],),
    )
    return rows


def owner(made: dict[str, Any]) -> Reader:
    return Reader(made["owner"], sees_all=False)


def stranger() -> Reader:
    return Reader(uuid.uuid4(), sees_all=False)


def an_editor() -> Reader:
    return Reader(uuid.uuid4(), sees_all=True)


async def test_a_published_document_is_read_by_every_account(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, made: dict[str, Any]
) -> None:
    document = made["document"]
    publish(sync, document)

    for reader in (owner(made), an_editor(), stranger()):
        found = await get_document(connection, reader, document)
        assert found is not None and found.id == document
        assert [each.id for each in await documents_of(connection, reader)] == [document]
        tree = await read_tree(connection, reader, document)
        assert tree is not None and len(tree) == 1

    sync.execute("DELETE FROM publication")  # taken back, it is none to them from the next question on
    assert await get_document(connection, stranger(), document) is None


async def test_a_document_not_published_is_none_to_others(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, made: dict[str, Any]
) -> None:
    # another one's publication opens no other
    publish(sync, other := frozen_document(sync, made))
    reader = stranger()

    assert await get_document(connection, reader, made["document"]) is None
    assert await read_tree(connection, reader, made["document"]) is None
    assert [each.id for each in await documents_of(connection, reader)] == [other]
    assert await get_document(connection, owner(made), made["document"]) is not None
    assert await get_document(connection, an_editor(), made["document"]) is not None


async def test_who_only_reads_a_document_finds_no_row_of_it_to_edit(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, made: dict[str, Any]
) -> None:
    publish(sync, made["document"])
    queries = {
        DOCUMENT: "document", DOCUMENT_OF_NODE: "node", DOCUMENT_OF_STATEMENT: "statement",
        DOCUMENT_OF_SPECIFICATION: "specification", DOCUMENT_OF_ASSESSMENT: "assessment",
        DOCUMENT_OF_PLACEMENT: "placement", DOCUMENT_OF_RULE: "rule",
    }  # fmt: skip

    for query, row in queries.items():
        assert await target_of(connection, query, stranger(), made[row]) is None, row
        for reader in (owner(made), an_editor()):
            target = await target_of(connection, query, reader, made[row])
            assert target is not None and target.document_id == made["document"], row
    assert await get_editable_document(connection, stranger(), made["document"]) is None
    for reader in (owner(made), an_editor()):
        assert await get_editable_document(connection, reader, made["document"]) is not None
    assert await set_metadata(connection, stranger(), made["document"], {"title": "Neu"}) is None


async def test_a_published_edition_is_one_to_supersede_for_every_account(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection
) -> None:
    # what one chooses there is to be read, not to be edited
    first = add_conversion(sync)
    work = sync.execute(
        "WITH e AS (INSERT INTO entity (id, kind) VALUES (gen_random_uuid(), 'work') RETURNING id)"
        " INSERT INTO work (id, title, region, short_title, owner_id)"
        " SELECT id, 'Physik', 'DE', 'physik', %s FROM e RETURNING id",
        (first["owner"],),
    ).fetchone()
    assert work is not None
    older = frozen_document(sync, first, work_id=work[0])
    second = add_conversion(sync, b"\x02" * 32)
    newer = add_document(sync, second, work_id=work[0])
    sync.execute("UPDATE extraction_run SET finished_at = now(), outcome = 'done', attempt = 1 WHERE id = %s",
                 (add_run(sync, newer),))  # fmt: skip

    with pytest.raises(FieldError):
        await set_metadata(connection, owner(second), newer, {"supersedes": older})
    publish(sync, older)
    assert await set_metadata(connection, owner(second), newer, {"supersedes": older}) is True


def test_the_stricter_of_rights_and_setting_holds(sync: psycopg.Connection) -> None:
    # a status added to the register is hidden until somebody says here what others are told of it
    assert listed_values(sync, "source", "rights_status") | {None, "erfunden"} == ALLOWED.keys()
    assert set(get_args(Level)) == set(LEVELS)

    for rights, allowed in ALLOWED.items():
        for setting in LEVELS:
            found = sync.execute("SELECT wording_level(%s, %s)", (rights, setting)).fetchone()
            assert found == (min(allowed, setting, key=LEVELS.index),), (rights, setting)
        for unset in (None, "alles"):
            assert sync.execute("SELECT wording_level(%s, %s)", (rights, unset)).fetchone() == ("hidden",)


async def test_the_wording_is_whole_to_who_edits_and_follows_the_entry_to_others(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, made: dict[str, Any]
) -> None:
    async def told(reader: Reader) -> object:
        cursor = await connection.execute(
            f"SELECT {WORDING} FROM document d WHERE d.id = %(id)s",  # noqa: S608 - a fixed part
            reader.binds() | {"id": made["document"]},
        )
        found = await cursor.fetchone()
        return found and found[0]

    publish(sync, made["document"])
    others = Reader(uuid.uuid4(), sees_all=False, verbatim="full")
    # the document's own copy of the status, taken as it was made, is asked no more
    sync.execute("UPDATE document SET rights_status = 'amtlich'")
    assert await told(others) == "hidden"  # its entry is unclear
    sync.execute("UPDATE source SET rights_status = 'amtlich', rights_evidence = 'Amtsblatt'")
    assert await told(others) == "full"
    sync.execute("UPDATE document SET rights_status = 'unklar'")
    assert await told(others) == "full"
    sync.execute("UPDATE source SET rights_status = 'geschuetzt'")
    assert await told(others) == "quote"
    for reader in (owner(made), an_editor()):  # whatever the setting
        assert await told(reader) == "full"


async def test_who_forgets_the_setting_hides(
    sync: psycopg.Connection, connection: psycopg.AsyncConnection, made: dict[str, Any]
) -> None:
    publish(sync, made["document"])
    sync.execute("UPDATE source SET rights_status = 'amtlich', rights_evidence = 'Amtsblatt'")
    reader = stranger()

    assert reader.verbatim == "hidden"
    cursor = await connection.execute(f"SELECT {WORDING} FROM document d", reader.binds())  # noqa: S608
    assert await cursor.fetchall() == [("hidden",)]


# The queries of the image before this migration, as it sends them: its one rule of who sees a document
_SEEN_BEFORE = "(d.owner_id = %(me)s OR %(all)s)"
_BEFORE = {
    "document": (
        "SELECT d.id, d.source_id, d.conversion_id, d.owner_id, d.work_id, d.draft_iri, d.iri, d.revision,"
        " d.frozen_at, d.title, d.document_type_iri, d.sector_iri, d.regions, d.rights_status, d.created_at,"
        " d.updated_at, d.copy_of, d.issuer, d.edition, d.mem_iri, d.mem_attribution, d.mem_licence,"
        " d.supersedes_id FROM document d WHERE d.id = %(id)s AND <seen>"
    ),
    "documents": (
        "SELECT d.id FROM document d WHERE <seen> AND (%(source)s::uuid IS NULL"
        " OR d.source_id = %(source)s) AND (%(work)s::uuid IS NULL OR d.work_id = %(work)s)"
        " ORDER BY d.created_at DESC, d.id DESC LIMIT %(limit)s"
    ),
    "nodes": (
        "SELECT n.id, n.parent_id, n.position, n.function_iri, n.node_type_iri, n.code, n.code_assigned,"
        " n.original_title, n.obligation_iri, n.origin_iri, n.review_status_iri, n.revision, n.iri"
        " FROM node n JOIN document d ON d.id = n.document_id"
        " WHERE n.document_id = %(id)s AND <seen> ORDER BY n.position"
    ),
    "statements": (
        "SELECT s.id, s.node_id, s.position, s.verbatim, s.lead_in, s.statement_kind_iri, s.subkind_iri,"
        " s.obligation_iri, s.details, s.origin_iri, s.review_status_iri, s.text_hash, s.revision, s.iri,"
        " s.by_hand, array(SELECT a.addressee_iri FROM statement_addressee a WHERE a.statement_id = s.id"
        " ORDER BY 1) AS addressees FROM statement s JOIN document d ON d.id = s.document_id"
        " WHERE s.document_id = %(id)s AND <seen> ORDER BY s.position"
    ),
    "anchors": (
        "SELECT a.id, a.node_id, a.statement_id, a.page_start, a.quote, a.match_score::float8,"
        " array(SELECT ab.block_id FROM anchor_block ab JOIN document_block b"
        " ON b.conversion_id = ab.conversion_id AND b.block_id = ab.block_id WHERE ab.anchor_id = a.id"
        " ORDER BY b.seq) FROM anchor a JOIN document d ON d.id = a.document_id"
        " WHERE a.document_id = %(id)s AND (a.node_id IS NOT NULL OR a.statement_id IS NOT NULL)"
        " AND <seen> ORDER BY a.id"
    ),
    **{
        kind: (
            "SELECT d.id, sector.notation FROM <table> r JOIN document d ON d.id = r.document_id"
            " JOIN vocab_concept sector ON sector.iri = d.sector_iri WHERE r.id = %(<kind>)s"
            " AND <seen>"
        ).replace("<table>", table).replace("<kind>", kind)
        for kind, table in {
            "node": "node", "statement": "statement", "specification": "specification",
            "assessment": "assessment", "placement": "placement", "rule": "frame_part",
        }.items()
    },
}  # fmt: skip


@pytest.mark.parametrize("name", list(_BEFORE))
def test_the_old_image_reads_beside_the_new_tables(
    sync: psycopg.Connection, made: dict[str, Any], name: str
) -> None:
    ids = {key: value for key, value in made.items() if isinstance(value, uuid.UUID)}
    more = ids | {"id": made["document"], "source": None, "work": None, "limit": 100}

    def read(reader: Reader) -> list[tuple[Any, ...]]:
        query = _BEFORE[name].replace("<seen>", _SEEN_BEFORE)
        return sync.execute(query, more | {"me": reader.account_id, "all": reader.sees_all}).fetchall()

    before = [read(reader) for reader in (owner(made), an_editor())]
    publish(sync, made["document"])

    assert [read(reader) for reader in (owner(made), an_editor())] == before
    assert all(before)
    assert read(stranger()) == []  # who reads by the publication alone finds nothing there
