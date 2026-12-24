"""What the measure of the candidate search searches (plan M3b I1; app/db/measure_candidates.py): invented
concepts (app/db/measure_words.py) with their labels and vectors, the texts of one document with theirs, and
beside them the vectors and the proposals of other documents, which the search passes over only once an index
has led to them; written into a database of its own in one transaction (``fill``).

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
from app.db.measure_words import Label, Words
from app.domain.concepts import label_key
from app.embedding.base import EMBEDDERS

VECTORS_A_DOCUMENT: Final = 1000  # of another document, of each model
_NEEDED: Final = [
    CV + name for name in ("sec_school", "orig_human", "meth_manual", "rev_proposed", "rev_confirmed")
]
_TABLES: Final = ("entity", "concept", "concept_label", "embedding")
# A concept: its id, the document that proposes it - none of a confirmed one -, its label and its other name
_Named = tuple[uuid.UUID, uuid.UUID | None, Label, Label | None]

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
class Target:
    """A text of the document, and the concept it says."""

    sought: Sought
    concept_id: uuid.UUID


@dataclass(frozen=True)
class Filled:
    document_id: uuid.UUID
    asked: Mapping[str, Sequence[Target]]  # by app/db/measure_words.py KINDS


async def check_empty(connection: psycopg.AsyncConnection, name: str) -> None:
    """NotEmpty where the database is another than the one named, holds a document, a concept or an account -
    somebody's, or a former measure's -, or lacks the tables or the vocabulary."""
    cursor = await connection.execute("SELECT current_database()")
    if await cursor.fetchone() != (name,):
        raise NotEmpty("DATABASE_URL leads to another database than the one named")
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
    """Write it all - ``others`` vectors of each model for the texts of other documents -, then VACUUM
    ANALYZE: the planner knows the tables from then on, and an index is read without the table beside it."""
    chance = random.Random(seed)  # noqa: S311 - to be drawn alike again, not to be secret

    def ids(count: int) -> list[uuid.UUID]:
        return [uuid.UUID(int=chance.getrandbits(128), version=4) for _ in range(count)]

    own, *foreign = ids(1 + max(-(-others // VECTORS_A_DOCUMENT), len(words.proposals)))
    concepts, strange = ids(len(words.concepts)), ids(others)
    named: list[_Named] = [
        (id_, None, label, other)
        for id_, label, other in zip(concepts, words.concepts, words.others, strict=True)
    ]
    for home, proposed in zip(foreign, words.proposals, strict=False):
        named += [(id_, home, *names) for id_, names in zip(ids(len(proposed)), proposed, strict=True)]
    texts = [(id_, kind, each) for kind, asked in words.asked.items()
             for id_, each in zip(ids(len(asked)), asked, strict=True)]  # fmt: skip
    async with connection.transaction():
        await _documents(connection, ids, [own, *foreign])
        await _copy(connection, "entity (id, kind)", (
            *((id_, "concept") for id_, *_ in named),
            *((id_, "decomposition") for id_ in (*(id_ for id_, *_ in texts), *strange)),
        ))  # fmt: skip
        await _concepts(connection, named)
        await connection.execute(_KEPT_FOR_NOW)
        await _copy(connection, "word_vector (model, word, vector)", (
            (model, word, halfvec_literal([round(chance.gauss(), 4) for _ in range(known.dimensions)]))
            for model, known in EMBEDDERS.items() for word in range(len(words.words))
        ))  # fmt: skip
        await _copy(connection, "said (subject, home, text_hash, words)", (
            *((id_, home, _hash(label.text), list(label.words)) for id_, home, label, _ in named),
            *((id_, own, _hash(each.text.text), list(each.text.words)) for id_, _, each in texts),
            *((id_, foreign[place // VECTORS_A_DOCUMENT], _hash(str(place)),
               [chance.randrange(len(words.words)) for _ in range(3)]) for place, id_ in enumerate(strange)),
        ))  # fmt: skip
        await connection.execute("ANALYZE word_vector")
        for model, known in EMBEDDERS.items():
            values = {"model": model, "version": known.version, "dimensions": known.dimensions}
            await connection.execute(_EMBED, values)
    await connection.execute(f"VACUUM ANALYZE {', '.join(_TABLES)}")
    asked: dict[str, list[Target]] = {kind: [] for kind in words.asked}
    for id_, kind, each in texts:
        asked[kind].append(Target(Sought(id_, each.text.text), concepts[each.concept]))
    return Filled(own, asked)


async def _documents(connection: psycopg.AsyncConnection, ids: Any, documents: Sequence[uuid.UUID]) -> None:
    """The documents, all of one account's one file."""
    made: Mapping[str, Any] = dict(zip(("owner", "file", "source", "conversion"), ids(4), strict=True))
    await connection.execute(_SOURCE, made)
    await _copy(connection, "entity (id, kind)", ((each, "document") for each in documents))
    await connection.execute(
        _DOCUMENTS,
        {**made, "ids": list(documents), "sectors": CV + "EducationSectors", "sector": CV + "sec_school"},
    )


async def _concepts(connection: psycopg.AsyncConnection, named: Sequence[_Named]) -> None:
    """The concepts: confirmed ones, and the proposals of the documents that have them."""
    listed = (CV + "Origins", CV + "orig_human", CV + "Methods", CV + "meth_manual", CV + "ReviewStatuses")
    await _copy(connection, (
        "concept (id, concept_class, pref_label, label_key, home_document_id, iri, origin_scheme, origin_iri,"
        " method_scheme, method_iri, review_status_scheme, review_status_iri)"
    ), (
        (id_, "content", label.text, label_key(label.text), home,
         None if home else f"https://example.org/concept/{id_}", *listed,
         CV + ("rev_proposed" if home else "rev_confirmed"))
        for id_, home, label, _ in named
    ))  # fmt: skip
    await _copy(connection, "concept_label (concept_id, label, label_key, role)", (
        (id_, other.text, label_key(other.text), "alt") for id_, _, _, other in named if other is not None
    ))  # fmt: skip


async def _copy(
    connection: psycopg.AsyncConnection, columns: str, rows: Iterable[Sequence[object]]
) -> None:  # fmt: skip
    async with connection.cursor() as cursor, cursor.copy(f"COPY {columns} FROM STDIN") as copying:
        for row in rows:
            await copying.write_row(row)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
