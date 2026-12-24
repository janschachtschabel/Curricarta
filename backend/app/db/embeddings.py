"""The vectors the search for candidates compares (plan M3b B3; migration embedding): which texts are due
for a model's version (``due_texts``), their vectors written while the texts still stand
(``store_vectors``), and what no search compares any more taken away (``sweep_vectors``).

Embedded is what is linked to the concepts - the objects of decompositions, the titles of topics, the content
statements - and what is offered to it: the confirmed concepts and the document's own proposals, neither
rejected nor merged, each by its label and its alternative ones. A decomposition counts while its statement
reads as it did and is of a kind decomposed; what is of a rejected statement is no part of the curriculum,
while a rejected node stays in it (app/db/review.py).

A text the model knows nothing of has a row without a vector: it is done for that version.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import psycopg
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

from app.db.anchors import CV
from app.db.concepts import lock_concepts
from app.domain.interpretation import DECOMPOSED_KINDS

BATCH: Final = 1000
IDLE_DAYS: Final = 7  # longer than embedders of two versions run beside each other in an update
_LISTS: Final = {
    "rejected": CV + "rev_rejected",
    "kinds": list(DECOMPOSED_KINDS),
    "topics": [CV + "fn_unit", CV + "fn_subunit"],
    "content": CV + "kind_content",
}

# Every subject with its document and its text as it is now; the hash is of that text to the letter. A
# concept's alternative labels follow its own, a line each, in an order no server's locale changes
_SAID = """
SELECT subject_id, document_id, text, encode(sha256(convert_to(text, 'UTF8')), 'hex') AS text_hash FROM (
    SELECT d.id AS subject_id, d.document_id, d.object_text AS text
    FROM decomposition d JOIN statement s ON s.id = d.statement_id AND s.text_hash = d.text_hash
        JOIN vocab_concept k ON k.iri = s.statement_kind_iri
    WHERE d.object_text IS NOT NULL AND k.notation = ANY(%(kinds)s)
        AND d.review_status_iri <> %(rejected)s AND s.review_status_iri <> %(rejected)s
    UNION ALL
    SELECT id, document_id, original_title FROM node
    WHERE original_title IS NOT NULL AND function_iri = ANY(%(topics)s)
    UNION ALL
    SELECT id, document_id, verbatim FROM statement
    WHERE statement_kind_iri = %(content)s AND review_status_iri <> %(rejected)s
    UNION ALL
    SELECT c.id, c.home_document_id, concat_ws(chr(10), c.pref_label, other.labels)
    FROM concept c CROSS JOIN LATERAL (
        SELECT string_agg(l.label, chr(10) ORDER BY l.label COLLATE "C", l.language) AS labels
        FROM concept_label l WHERE l.concept_id = c.id AND l.role = 'alt'
    ) AS other
    WHERE c.review_status_iri <> %(rejected)s AND c.merged_into_id IS NULL
) AS subject
"""
# The hash kept is looked up by the row's key, text by text: as a join it took 10 s for 50,000 concepts while
# the planner knew nothing yet of a table being filled
_IS_DUE = f"""
FROM ({_SAID}) AS said
WHERE (said.document_id IS NULL OR said.document_id = %(document)s) AND said.text_hash IS DISTINCT FROM (
    SELECT e.text_hash FROM embedding e
    WHERE e.subject_id = said.subject_id AND e.model = %(model)s AND e.model_version = %(version)s
)
"""  # noqa: S608 - fixed parts
_DUE = f"""
SELECT said.subject_id, said.document_id, said.text, said.text_hash {_IS_DUE}
ORDER BY said.subject_id LIMIT %(limit)s
"""
_COUNT = f"SELECT count(*) {_IS_DUE}"
# Compiling the query took longer than running it: most of a round over 50,000 concepts
_NO_JIT = "SET LOCAL jit = off"
_STORE = f"""
INSERT INTO embedding (subject_id, document_id, model, model_version, dimensions, text_hash, vector)
SELECT said.subject_id, said.document_id, %(model)s, %(version)s, %(dimensions)s, said.text_hash,
    made.vector::halfvec
FROM ({_SAID}) AS said JOIN unnest(%(ids)s::uuid[], %(hashes)s::text[], %(vectors)s::text[])
    AS made (subject_id, text_hash, vector) USING (subject_id, text_hash)
WHERE said.subject_id = ANY(%(ids)s)
ON CONFLICT (subject_id, model, model_version) DO UPDATE SET dimensions = EXCLUDED.dimensions,
    text_hash = EXCLUDED.text_hash, vector = EXCLUDED.vector, made_at = EXCLUDED.made_at
WHERE embedding.text_hash <> EXCLUDED.text_hash
"""  # noqa: S608 - fixed parts
# The versions another one has taken the place of: the current one of their model has embedded since they last
# did, and that is some days ago
_SUPERSEDED = """
WITH written AS (
    SELECT model, model_version, max(made_at) AS last FROM embedding GROUP BY model, model_version
)
SELECT former.model, former.model_version
FROM written former JOIN written present
    ON present.model = former.model AND present.model_version = %(current)s::jsonb ->> former.model
WHERE former.last < present.last AND former.last < now() - make_interval(days => %(days)s)
"""
# A row another session holds is passed by, for the next sweep: a worker of another version writes it, or it
# goes with its document
_SWEEP = """
WITH chosen AS (
    SELECT subject_id, model, model_version FROM embedding e
    WHERE (e.model, e.model_version) IN (SELECT * FROM unnest(%(models)s::text[], %(versions)s::text[]))
    OR NOT (
        EXISTS (SELECT FROM decomposition WHERE id = e.subject_id)
        OR EXISTS (SELECT FROM node WHERE id = e.subject_id)
        OR EXISTS (SELECT FROM statement WHERE id = e.subject_id)
        OR EXISTS (SELECT FROM concept WHERE id = e.subject_id)
    )
    LIMIT %(batch)s FOR UPDATE SKIP LOCKED
)
DELETE FROM embedding e USING chosen c
WHERE (e.subject_id, e.model, e.model_version) = (c.subject_id, c.model, c.model_version)
"""


@dataclass(frozen=True)
class DueText:
    """A text to embed, with what says it and its hash; ``document_id`` is None for a confirmed concept."""

    subject_id: UUID
    document_id: UUID | None
    text: str
    text_hash: str


async def due_texts(
    connection: psycopg.AsyncConnection, model: str, version: str, *, document_id: UUID | None, limit: int
) -> list[DueText]:
    """The first ``limit`` texts of the document and of the concepts offered to it that this version of the
    model has not embedded as they read now, always in one order; the confirmed concepts' alone where
    ``document_id`` is None. None left: done."""
    values = {"model": model, "version": version, "document": document_id, "limit": limit}
    async with connection.transaction(), connection.cursor(row_factory=class_row(DueText)) as rows:
        await rows.execute(_NO_JIT)
        await rows.execute(_DUE, _LISTS | values)
        return await rows.fetchall()


async def due_count(
    connection: psycopg.AsyncConnection, model: str, version: str, *, document_id: UUID | None
) -> int:
    """How many texts ``due_texts`` has to give, whatever its limit."""
    values = {"model": model, "version": version, "document": document_id}
    async with connection.transaction(), connection.cursor() as rows:
        await rows.execute(_NO_JIT)
        await rows.execute(_COUNT, _LISTS | values)
        found = await rows.fetchone()
    return 0 if found is None else int(found[0])


async def store_vectors(
    connection: psycopg.AsyncConnection,
    model: str,
    version: str,
    dimensions: int,
    rows: Sequence[tuple[DueText, Sequence[float] | None]],
) -> int:
    """Keep the vectors of ``rows``, None for a text the model knows nothing of; how many were written. Left
    out is one whose subject is gone, rejected, merged or reads otherwise by now - it is due again if it still
    counts -, and one another worker stored meanwhile. CheckViolation where a vector has not ``dimensions``
    or is all zeros.
    Under the concepts' lock, so that no vector is kept for the document of a proposal just confirmed, or for
    one being taken away, nor an older text's in place of a newer one's."""
    if not rows:
        return 0
    values = {
        "model": model, "version": version, "dimensions": dimensions,
        "ids": [due.subject_id for due, _ in rows], "hashes": [due.text_hash for due, _ in rows],
        "vectors": [None if vector is None else halfvec_literal(vector) for _, vector in rows],
    }  # fmt: skip
    async with connection.transaction():
        await lock_concepts(connection)
        cursor = await connection.execute(_STORE, _LISTS | values)
        return cursor.rowcount


async def sweep_vectors(
    connection: psycopg.AsyncConnection, current: Mapping[str, str], *, batch: int = BATCH
) -> int:
    """Delete the vectors of versions a model's in ``current`` (its name to its version) has taken the place
    of, and those whose subject is gone, a batch a transaction; how many went.

    No table says which embedders run, so what they wrote does: a version stays while it wrote a vector in the
    last ``IDLE_DAYS`` days, and until the current one has written after it. So nothing goes that an embedder
    of the version before still works with, nor before one of the current version runs; and a caller of an
    older image, to whom the newer version is the strange one, takes nothing of it. The versions of a model
    not named in ``current`` stay: the caller does not know which is current."""
    async with connection.transaction():
        cursor = await connection.execute(_SUPERSEDED, {"current": Jsonb(dict(current)), "days": IDLE_DAYS})
        superseded = await cursor.fetchall()
    chosen = {"models": [row[0] for row in superseded], "versions": [row[1] for row in superseded]}
    swept = 0
    while True:
        async with connection.transaction():
            cursor = await connection.execute(_SWEEP, chosen | {"batch": batch})
        swept += cursor.rowcount
        if cursor.rowcount < batch:
            return swept


def halfvec_literal(vector: Sequence[float]) -> str:
    """``vector`` as the database reads one (``%s::halfvec``)."""
    return "[" + ",".join(repr(float(number)) for number in vector) + "]"
