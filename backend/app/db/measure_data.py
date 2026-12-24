"""What the measure of the candidate search searches (plan M3b I1; app/db/measure_candidates.py): invented
concepts (app/db/measure_words.py) with their labels and vectors, the texts of one document with theirs, and
the vectors of other documents beside them, written into a database of its own in one transaction (``fill``).

A vector is the mean of its words' vectors, as the small models reckon a text: what shares words lies near.
The words' vectors are drawn of the seed, so two runs of one seed search the same.
"""

import hashlib
import random
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import psycopg

from app.db.anchors import CV
from app.db.candidates import Sought
from app.db.embeddings import halfvec_literal
from app.db.measure_words import Words
from app.domain.concepts import label_key
from app.embedding.base import EMBEDDERS

VECTORS_A_DOCUMENT: Final = 1000  # of another document, of each model
_NEEDED: Final = [CV + name for name in ("sec_school", "orig_human", "meth_manual", "rev_confirmed")]
_TABLES: Final = ("entity", "concept", "concept_label", "embedding")

_SOURCE = """
WITH owner AS (
    INSERT INTO account (id, name) VALUES (%(owner)s, 'measure') RETURNING id
), file AS (
    INSERT INTO source_file (id, sha256, size_bytes, storage_key)
    VALUES (%(file)s, sha256('measure'), 1, 'sources/measure') RETURNING id
), named AS (
    INSERT INTO entity (id, kind) VALUES (%(source)s, 'source'), (%(conversion)s, 'conversion')
), source AS (
    INSERT INTO source (id, owner_id, provenance, register_status, file_id, file_name, mime)
    SELECT %(source)s, owner.id, 'upload', 'acquired', file.id, 'measure.pdf', 'application/pdf'
    FROM owner, file
)
INSERT INTO conversion (id, source_file_id, engine, engine_version, status, pages, printed_pages, markdown,
    finished_at)
SELECT %(conversion)s, file.id, 'pdfplumber', '1', 'done', 0, '[]', '', now() FROM file
"""
_DOCUMENTS = """
INSERT INTO document (id, source_id, conversion_id, owner_id, draft_iri, sector_scheme, sector_iri)
SELECT id, %(source)s, %(conversion)s, %(owner)s, 'urn:uuid:' || id, %(sectors)s, %(sector)s
FROM unnest(%(ids)s::uuid[]) AS id
"""
_KEPT_FOR_NOW = """
CREATE TEMP TABLE word_vector (model text, word integer, vector halfvec, PRIMARY KEY (model, word))
    ON COMMIT DROP;
CREATE TEMP TABLE said (subject uuid, home uuid, text_hash text, words integer[]) ON COMMIT DROP
"""
_EMBED = """
INSERT INTO embedding (subject_id, document_id, model, model_version, dimensions, text_hash, vector)
SELECT s.subject, s.home, %(model)s, %(version)s, %(dimensions)s, s.text_hash, (
    SELECT avg(w.vector) FROM word_vector w WHERE w.model = %(model)s AND w.word = ANY(s.words)
) FROM said s
"""


class NotEmpty(Exception):
    """The database is not one made for the measure."""


@dataclass(frozen=True)
class Filled:
    document_id: uuid.UUID
    sought: Sequence[Sought]
    concepts: Sequence[uuid.UUID]  # of the words' concepts, in their order


async def check_empty(connection: psycopg.AsyncConnection) -> None:
    """NotEmpty where the database holds a document, a concept or an account - somebody's, or a former
    measure's -, or lacks the tables or the vocabulary."""
    cursor = await connection.execute("SELECT to_regclass('embedding') IS NOT NULL")
    if await cursor.fetchone() != (True,):
        raise NotEmpty("the database has not all tables: run python -m app.db.migrate on it")
    for table in ("document", "concept", "account"):
        cursor = await connection.execute(f"SELECT EXISTS (SELECT FROM {table})")  # noqa: S608 - named here
        if await cursor.fetchone() == (True,):
            raise NotEmpty(f"the database holds rows of {table}: the measure wants a new one of its own")
    cursor = await connection.execute("SELECT count(*) FROM vocab_concept WHERE iri = ANY(%s)", (_NEEDED,))
    if await cursor.fetchone() != (len(_NEEDED),):
        raise NotEmpty("the database has no vocabulary: run python -m app.vocab.load on it")


async def fill(connection: psycopg.AsyncConnection, words: Words, others: int, seed: int) -> Filled:
    """Write it all - ``others`` vectors of each model for other documents -, then VACUUM ANALYZE: the
    indexes of words keep what is new in a list they read through until then."""
    chance = random.Random(seed)  # noqa: S311 - to be drawn alike again, not to be secret

    def ids(count: int) -> list[uuid.UUID]:
        return [uuid.UUID(int=chance.getrandbits(128), version=4) for _ in range(count)]

    concepts, subjects = ids(len(words.concepts)), ids(len(words.asked))
    documents, strange = ids(1 + -(-others // VECTORS_A_DOCUMENT)), ids(others)
    async with connection.transaction():
        await _documents(connection, ids, documents)
        await _copy(connection, "entity (id, kind)", (
            *((each, "concept") for each in concepts),
            *((each, "decomposition") for each in (*subjects, *strange)),
        ))  # fmt: skip
        await _concepts(connection, words, concepts)
        await connection.execute(_KEPT_FOR_NOW)
        await _copy(connection, "word_vector (model, word, vector)", (
            (model, word, halfvec_literal([round(chance.gauss(), 4) for _ in range(known.dimensions)]))
            for model, known in EMBEDDERS.items() for word in range(len(words.words))
        ))  # fmt: skip
        texts = [each.text for each in words.asked]
        await _copy(connection, "said (subject, home, text_hash, words)", (
            *((id_, None, _hash(label.text), list(label.words))
              for id_, label in zip(concepts, words.concepts, strict=True)),
            *((id_, documents[0], _hash(text.text), list(text.words))
              for id_, text in zip(subjects, texts, strict=True)),
            *((id_, documents[1 + place // VECTORS_A_DOCUMENT], _hash(str(place)),
               [chance.randrange(len(words.words)) for _ in range(3)]) for place, id_ in enumerate(strange)),
        ))  # fmt: skip
        await connection.execute("ANALYZE word_vector")
        for model, known in EMBEDDERS.items():
            values = {"model": model, "version": known.version, "dimensions": known.dimensions}
            await connection.execute(_EMBED, values)
    await connection.execute(f"VACUUM ANALYZE {', '.join(_TABLES)}")
    sought = [Sought(id_, text.text) for id_, text in zip(subjects, texts, strict=True)]
    return Filled(documents[0], sought, concepts)


async def _documents(connection: psycopg.AsyncConnection, ids: Any, documents: Sequence[uuid.UUID]) -> None:
    """The documents, all of one account's one file."""
    made: Mapping[str, Any] = dict(zip(("owner", "file", "source", "conversion"), ids(4), strict=True))
    await connection.execute(_SOURCE, made)
    await _copy(connection, "entity (id, kind)", ((each, "document") for each in documents))
    await connection.execute(
        _DOCUMENTS,
        {**made, "ids": list(documents), "sectors": CV + "EducationSectors", "sector": CV + "sec_school"},
    )


async def _concepts(connection: psycopg.AsyncConnection, words: Words, ids: Sequence[uuid.UUID]) -> None:
    listed = (CV + "Origins", CV + "orig_human", CV + "Methods", CV + "meth_manual", CV + "ReviewStatuses",
              CV + "rev_confirmed")  # fmt: skip
    await _copy(
        connection,
        "concept (id, concept_class, pref_label, label_key, iri, origin_scheme, origin_iri, method_scheme,"
        " method_iri, review_status_scheme, review_status_iri)",
        (
            (id_, "content", label.text, label_key(label.text), f"https://example.org/concept/{id_}", *listed)
            for id_, label in zip(ids, words.concepts, strict=True)
        ),
    )
    await _copy(
        connection,
        "concept_label (concept_id, label, label_key, role)",
        (
            (id_, other.text, label_key(other.text), "alt")
            for id_, other in zip(ids, words.others, strict=True)
            if other is not None
        ),
    )


async def _copy(
    connection: psycopg.AsyncConnection, columns: str, rows: Iterable[Sequence[object]]
) -> None:  # fmt: skip
    async with connection.cursor() as cursor, cursor.copy(f"COPY {columns} FROM STDIN") as copying:
        for row in rows:
            await copying.write_row(row)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
