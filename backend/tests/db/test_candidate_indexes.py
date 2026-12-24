"""What keeps the search for candidates quick where others' proposals are many (app/db/candidate_words.py;
migration concept): its indexes hold the names every document may find by alone, kept so through each change
of a concept, and its queries are led by them - by which index, not in what time."""

import json
import threading
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from app.db.candidate_words import BY_BEGINNING, BY_TEXT, beginning, offered_to, words_of
from app.db.candidates import BY_MOZ
from app.db.migrate import migrate
from tests.db.concept_rows import add_concept, confirm, merge, seed_concept_vocabulary
from tests.db.l1 import CV, add_conversion, add_document

pytestmark = pytest.mark.pg

CONCEPTS = 6000  # of them a third confirmed: enough that reading them all is the longer way
_MANY = """
WITH made AS (
    INSERT INTO entity (id, kind) SELECT gen_random_uuid(), 'concept' FROM generate_series(1, %(many)s)
    RETURNING id
), concept AS (
    INSERT INTO concept (id, concept_class, pref_label, label_key, home_document_id, iri, origin_scheme,
        origin_iri, method_scheme, method_iri, review_status_scheme, review_status_iri)
    SELECT id, 'content', md5(id::text), md5(id::text), CASE WHEN place %% 3 > 0 THEN %(home)s::uuid END,
        CASE WHEN place %% 3 = 0 THEN 'https://example.org/concept/' || id END, %(cv)s || 'Origins',
        %(cv)s || 'orig_model', %(cv)s || 'Methods', %(cv)s || 'meth_llmChoice', %(cv)s || 'ReviewStatuses',
        %(cv)s || CASE WHEN place %% 3 = 0 THEN 'rev_confirmed' ELSE 'rev_proposed' END
    FROM (SELECT id, row_number() OVER () AS place FROM made) AS placed
    RETURNING id
)
SELECT id FROM concept
"""


@pytest.fixture
def connection(database_url: str) -> Iterator[psycopg.Connection]:
    migrate(database_url)
    with psycopg.connect(database_url, autocommit=True) as opened:
        seed_concept_vocabulary(opened)
        yield opened


@pytest.fixture
def document(connection: psycopg.Connection) -> uuid.UUID:
    return add_document(connection, add_conversion(connection))


def name(connection: psycopg.Connection, concept: uuid.UUID, label: str = "Strom") -> None:
    connection.execute(
        "INSERT INTO concept_label (concept_id, label, label_key, role) VALUES (%s, %s, %s, 'alt')",
        (concept, label, label.casefold()),
    )


def widely(connection: psycopg.Connection, concept: uuid.UUID) -> list[bool]:
    rows = connection.execute(
        "SELECT widely FROM concept_label WHERE concept_id = %s ORDER BY label", (concept,)
    )
    return [each for (each,) in rows]


def scans(plan: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """Each way a table is read: how, and by which index or what table."""
    if "Scan" in plan["Node Type"] and (read := plan.get("Index Name") or plan.get("Relation Name")):
        yield plan["Node Type"], read
    for part in plan.get("Plans", []):
        yield from scans(part)


def led_by(connection: psycopg.Connection, query: str, values: dict[str, Any]) -> set[tuple[str, str]]:
    with psycopg.ClientCursor(connection) as cursor:
        cursor.execute(f"EXPLAIN (FORMAT JSON) {query}".encode(), values)
        (((explained,),),) = cursor.fetchall()
    return set(scans(explained["Plan"]))


def test_a_word_is_led_past_other_documents_proposals(
    connection: psycopg.Connection, document: uuid.UUID
) -> None:
    connection.execute(_MANY, {"many": CONCEPTS, "home": document, "cv": CV})
    connection.execute(
        "INSERT INTO concept_label (concept_id, label, label_key, role)"
        " SELECT id, reverse(pref_label), reverse(label_key), 'alt' FROM concept"
    )
    connection.execute("VACUUM ANALYZE entity, concept, concept_label")
    text = "Reihenwiderstand und Gewichtskraft von Primzahlen an einem Beispiel mit Nebensätzen"
    asked = offered_to(uuid.uuid4(), ["content"]) | words_of([text]) | {"pool": 200}

    by_text = led_by(connection, f"WITH RECURSIVE {BY_TEXT} SELECT * FROM by_text", asked)  # noqa: S608 - fixed parts
    begun = led_by(connection, BY_BEGINNING, asked | {"typed": beginning("Reihenwid")})

    trigrams = {
        ("Bitmap Index Scan", "concept_pref_label_trigrams"), ("Bitmap Index Scan", "concept_label_trigrams")
    }  # fmt: skip
    words = {
        ("Bitmap Index Scan", "concept_pref_label_words"), ("Bitmap Index Scan", "concept_label_words")
    }  # fmt: skip
    assert trigrams | words <= by_text and trigrams <= begun, json.dumps(sorted(by_text | begun))
    assert not [read for how, read in by_text | begun if how == "Seq Scan" and read.startswith("concept")]


def test_a_vector_is_led_past_other_documents_vectors(
    connection: psycopg.Connection, document: uuid.UUID
) -> None:
    connection.execute(_MANY, {"many": CONCEPTS, "home": document, "cv": CV})
    # Most vectors are of other documents' texts, as where many are interpreted: where the confirmed concepts
    # have a large share of them, the planner reads the whole table, which is then no longer way
    connection.execute(
        "WITH text AS ("
        " INSERT INTO entity (id, kind) SELECT gen_random_uuid(), 'decomposition' FROM generate_series(1, %s)"
        " RETURNING id"
        "), subject (id, home) AS ("
        " SELECT id, home_document_id FROM concept UNION ALL SELECT id, %s FROM text"
        ") INSERT INTO embedding"
        " (subject_id, document_id, model, model_version, dimensions, text_hash, vector)"
        " SELECT id, home, 'moz', '1', 256, repeat('0', 64), array_fill(1, ARRAY[256])::vector::halfvec"
        " FROM subject",
        (CONCEPTS, document),
    )
    connection.execute("VACUUM ANALYZE entity, concept, embedding")
    asked = offered_to(uuid.uuid4(), ["content"]) | {
        "subjects": [uuid.uuid4()], "texts": ["Strom"], "version": "1", "pool": 200,
    }  # fmt: skip

    read = led_by(connection, f"WITH {BY_MOZ} SELECT * FROM by_moz", asked)  # noqa: S608 - fixed parts

    # the vectors themselves are read from the index
    assert {("Index Only Scan", "embedding_of_everyone"), ("Index Scan", "concept_pkey")} <= read
    assert not {("Seq Scan", "embedding"), ("Seq Scan", "concept")} & read


def test_no_index_of_words_keeps_what_is_new_in_a_list_every_search_reads(
    connection: psycopg.Connection,
) -> None:
    rows = connection.execute(
        "SELECT c.relname, coalesce('fastupdate=off' = ANY(c.reloptions), false) FROM pg_index i"
        " JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_am m ON m.oid = c.relam"
        " WHERE m.amname = 'gin' AND i.indrelid IN ('concept'::regclass, 'concept_label'::regclass)"
    ).fetchall()

    assert len(rows) == 4 and all(off for _, off in rows), rows


def test_a_name_is_everyone_s_as_its_concept_is(connection: psycopg.Connection, document: uuid.UUID) -> None:
    proposed, target = add_concept(connection, document, "U"), add_concept(connection, None, "Spannung")
    for concept in (proposed, target):
        name(connection, concept)
    assert (widely(connection, proposed), widely(connection, target)) == ([False], [True])

    merge(connection, proposed, target, uuid.uuid4())
    name(connection, proposed, "Volt")
    assert widely(connection, proposed) == [True, True]

    merge(connection, proposed, None)
    assert widely(connection, proposed) == [False, False]

    confirm(connection, proposed)
    assert widely(connection, proposed) == [True, True]


def test_a_name_given_while_its_concept_is_confirmed_is_everyone_s(
    database_url: str, connection: psycopg.Connection, document: uuid.UUID
) -> None:
    concept = add_concept(connection, document)
    naming = threading.Thread(target=lambda: _named_beside(database_url, concept))
    with psycopg.connect(database_url) as confirming:
        confirm(confirming, concept)
        naming.start()
        _until_one_waits(connection)
    naming.join(30)

    assert widely(connection, concept) == [True]


def _named_beside(url: str, concept: uuid.UUID) -> None:
    with psycopg.connect(url, autocommit=True) as beside:
        name(beside, concept)


def _until_one_waits(connection: psycopg.Connection) -> None:
    waiting = (
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    for _ in range(1000):
        if connection.execute(waiting).fetchone() != (0,):
            return
        connection.execute("SELECT pg_sleep(0.01)")
    raise AssertionError("the name was given without a wait")
