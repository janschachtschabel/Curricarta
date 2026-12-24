"""The search for the concepts a text may speak of (plan M3b E3): by its words and parts of words, and by the
vectors of a small model, the two ranked together, then by those of a larger one (``candidates_for``); and the
editors' search, by words alone (``search_concepts``).

Found are the confirmed concepts and the proposals of the document that asks, neither rejected nor merged:
another document's proposal would tell its words. Vectors are compared within one version of one model alone,
and exactly, without an index of vectors (plan M3b V5). What has no vector is found by its words. Ties go by
the id, so that one question has one answer. By a merged concept's names the one it was merged into is found,
once, at its best rank; a merged concept's vector leads to nothing.

A text's vector counts only where it is of the text as asked (``embedding.text_hash``): after an edit it would
find what the former wording spoke of. A concept's counts although the concept was renamed since, until it is
embedded again: it is still of that concept, and what is offered is the present label.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.candidate_words import BY_BEGINNING, BY_TEXT, OFFERED, SEEN, beginning, offered_to, words_of
from app.db.concepts import ConceptClass

Variant = Literal["text", "m2v", "text_m2v", "text_m2v_moz"]
RRF_K: Final = 60  # Reciprocal Rank Fusion: each channel gives a concept 1 / (RRF_K + its rank there)
SEARCHED_SIGNS: Final = 500  # of the words somebody searches: as many as a label has at most
# Which vectors the document may see, of those looked up by their subject
_SEEN_VECTOR = "e.vector IS NOT NULL AND (e.document_id IS NULL OR e.document_id = %(document)s)"


def _asked_with(model: str) -> str:
    """The vectors of the texts asked, in the model's version. Whether one is of its text is asked of each,
    not in the join: there the planner expects one at most, and goes through them all for every candidate."""
    return f"""asked_{model} AS MATERIALIZED (
    SELECT a.n, CASE WHEN e.text_hash = encode(sha256(convert_to(a.text, 'UTF8')), 'hex') THEN e.vector END
        AS vector
    FROM unnest(%(subjects)s::uuid[], %(texts)s::text[]) WITH ORDINALITY AS a (id, text, n)
        JOIN embedding e ON e.subject_id = a.id AND e.model = '{model}' AND e.model_version = %({model})s
    WHERE {_SEEN_VECTOR}
)"""  # noqa: S608 - fixed parts


# Every vector the document may see is compared, and the concepts are looked up in the order of the distance
# until there are enough: joined first, all concepts were read for each search, and all vectors carried along.
# The distance is reckoned of what the inner WHERE left alone: one between two versions may be an error. The
# confirmed ones and the document's own apart, as only the first are in the index that holds the vectors
_COMPARED = """SELECT e.subject_id, e.vector <=> a.vector AS distance FROM embedding e
            WHERE e.model = 'm2v' AND e.model_version = %(m2v)s AND e.vector IS NOT NULL AND"""
BY_M2V = f"""
{_asked_with("m2v")}, by_m2v AS (
    SELECT a.n, near.id, 'm2v' AS channel,
        row_number() OVER (PARTITION BY a.n ORDER BY near.distance, near.id) AS rank
    FROM asked_m2v a CROSS JOIN LATERAL (
        SELECT c.id, nearest.distance FROM (
            {_COMPARED} e.document_id IS NULL
            UNION ALL
            {_COMPARED} e.document_id = %(document)s
            ORDER BY distance, subject_id
        ) AS nearest CROSS JOIN LATERAL (
            SELECT c.id FROM concept c WHERE c.id = nearest.subject_id AND {OFFERED} OFFSET 0
        ) AS c
        ORDER BY nearest.distance, nearest.subject_id LIMIT %(pool)s
    ) AS near
    WHERE a.vector IS NOT NULL
)"""  # noqa: S608 - fixed parts
_POOLED = """
pooled AS (
    SELECT * FROM (
        SELECT n, id, score, ranks, row_number() OVER (PARTITION BY n ORDER BY score DESC, id) AS place
        FROM (
            SELECT n, id, sum(1.0::float8 / (%(k)s + rank)) AS score, jsonb_object_agg(channel, rank) AS ranks
            FROM ({channels}) AS channel GROUP BY n, id
        ) AS fused
    ) AS placed
    WHERE place <= %(pool)s
)"""
_AS_POOLED = "SELECT n, id, score, ranks FROM pooled WHERE place <= %(limit)s ORDER BY n, place"
# Those the larger model knows go first, by its distance; the others keep their order behind them
_BY_MOZ = f"""
{_asked_with("moz")}, measured AS (
    SELECT p.*, e.vector <=> a.vector AS distance
    FROM pooled p LEFT JOIN asked_moz a ON a.n = p.n
        LEFT JOIN embedding e ON e.subject_id = p.id AND e.model = 'moz' AND e.model_version = %(moz)s
            AND {_SEEN_VECTOR}
), anew AS (
    SELECT *, row_number() OVER (PARTITION BY n ORDER BY distance NULLS LAST, place) AS new_place
    FROM measured
)"""  # noqa: S608 - fixed parts
_AS_MEASURED = """
SELECT n, id, score,
    CASE WHEN distance IS NULL THEN ranks ELSE ranks || jsonb_build_object('moz', new_place) END AS ranks
FROM anew WHERE new_place <= %(limit)s ORDER BY n, new_place
"""
# How the concepts are shown: with a broader one, followed to what it was merged into - of several the first
# by its label, in an order no server's locale changes
_SHOWN = f"""
WITH RECURSIVE above (id, reached) AS (
    SELECT concept_id, broader_id FROM concept_broader WHERE concept_id = ANY(%(ids)s)
    UNION
    SELECT a.id, c.merged_into_id FROM above a JOIN concept c ON c.id = a.reached
    WHERE c.merged_into_id IS NOT NULL
)
SELECT s.id, s.concept_class, s.pref_label AS label, s.language, s.qualifier,
    s.home_document_id IS NULL AS confirmed, (
    SELECT c.pref_label FROM above a JOIN concept c ON c.id = a.reached
    WHERE a.id = s.id AND c.id <> s.id AND {SEEN}
    ORDER BY c.pref_label COLLATE "C", c.id LIMIT 1
) AS broader
FROM concept s WHERE s.id = ANY(%(ids)s)
"""  # noqa: S608 - fixed parts
_BY_WORDS = f"WITH RECURSIVE {BY_TEXT} SELECT id FROM by_text ORDER BY rank"  # noqa: S608 - fixed parts
# Compiling a query of so many parts takes longer than running it
_NO_JIT = "SET LOCAL jit = off"
# Never prepared: after some uses the server keeps one plan for any number of texts and words, and one text
# took five times as long by it. Planning takes some 4 ms
_PREPARED = False


@dataclass(frozen=True)
class Sought:
    """A text to find concepts for, and the subject its vector is kept under (app/db/embeddings.py): the text
    to the letter as the subject has it, or it is searched by its words alone."""

    subject_id: UUID
    text: str


@dataclass(frozen=True)
class Candidate:
    """A concept offered: ``ranks`` are its places from 1 in the channels that found it (``text``, ``m2v``)
    and among those ``moz`` knows, ``score`` what the ranks of the two channels sum to, whatever moz says.
    Only the ``qualifier`` tells homonyms apart; it is empty where there is none."""

    concept_id: UUID
    label: str
    broader: str | None
    ranks: Mapping[str, int]
    score: float
    qualifier: str = ""


@dataclass(frozen=True)
class ConceptHit:
    """A concept of any class found by its words: a proposal of the document where it is not ``confirmed``."""

    concept_id: UUID
    concept_class: ConceptClass
    label: str
    language: str
    qualifier: str
    broader: str | None
    confirmed: bool


async def concept_candidates(
    connection: psycopg.AsyncConnection, sought: Sought, *, document_id: UUID, versions: Mapping[str, str],
    variant: Variant, limit: int = 40, pool: int = 200,
) -> list[Candidate]:  # fmt: skip
    """``candidates_for`` one text."""
    asked: dict[str, Any] = {"document_id": document_id, "versions": versions, "variant": variant}
    return (await candidates_for(connection, [sought], **asked, limit=limit, pool=pool))[0]


async def candidates_for(
    connection: psycopg.AsyncConnection, sought: Sequence[Sought], *, document_id: UUID,
    versions: Mapping[str, str], variant: Variant, limit: int = 40, pool: int = 200,
) -> list[list[Candidate]]:  # fmt: skip
    """The content concepts each text of ``sought`` may speak of, the likeliest first, in the texts' order:
    the first ``limit`` of the ``pool`` the variant's channels find. ``versions`` names the version of each
    model to compare (app/embedding/base.py); a model it leaves out is left out here. The number of queries is
    the same for any number of texts. In a transaction of the caller's jit stays off to its end."""
    if not sought:
        return []
    asked_for = variant.split("_")
    channels = [name for name in asked_for if name == "text" or (name == "m2v" and name in versions)]
    if not channels:
        return [[] for _ in sought]
    parts = [{"text": BY_TEXT, "m2v": BY_M2V}[name] for name in channels]
    ranked = " UNION ALL ".join(f"SELECT * FROM by_{name}" for name in channels)  # noqa: S608 - fixed parts
    parts.append(_POOLED.format(channels=ranked))
    chosen = _AS_POOLED
    if "moz" in asked_for and "moz" in versions:
        parts.append(_BY_MOZ)
        chosen = _AS_MEASURED
    texts = [each.text for each in sought]
    values = offered_to(document_id, ["content"]) | dict(versions) | words_of(texts) | {
        "subjects": [each.subject_id for each in sought], "texts": texts,
        "k": RRF_K, "limit": limit, "pool": pool,
    }  # fmt: skip
    async with connection.transaction(), connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_NO_JIT)
        await rows.execute("WITH RECURSIVE " + ",".join(parts) + chosen, values, prepare=_PREPARED)
        found = await rows.fetchall()
        shown = await _shown(rows, document_id, {row["id"] for row in found})
    candidates: list[list[Candidate]] = [[] for _ in sought]
    for row in found:
        if (concept := shown.get(row["id"])) is not None:  # taken away between the two queries
            candidates[row["n"] - 1].append(Candidate(
                row["id"], concept["label"], concept["broader"], row["ranks"], row["score"],
                concept["qualifier"],
            ))  # fmt: skip
    return candidates


async def search_concepts(
    connection: psycopg.AsyncConnection, words: str, *, document_id: UUID | None, limit: int = 20,
    concept_class: ConceptClass | None = None, former: bool = False,
) -> list[ConceptHit]:  # fmt: skip
    """The concepts of ``concept_class``, of every class where none is named, whose names have a word that
    begins as ``words`` do, as somebody types them, then those that share words, or parts of them, with
    ``words``, the best fitting first: the confirmed ones, and the document's own proposals where one is named
    - whether the caller may read it is for the caller to ask. By names that may be a private document's, the
    ones a concept had before and those of proposals merged away, it finds only with ``former``, for the
    editors, or where they are of the document named. What is past ``SEARCHED_SIGNS`` signs of
    ``words`` is dropped."""
    words = words[:SEARCHED_SIGNS]
    classes = get_args(ConceptClass) if concept_class is None else [concept_class]
    values = offered_to(document_id, classes, former=former) | words_of([words]) | {"pool": limit}
    async with connection.transaction(), connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_NO_JIT)
        found: list[UUID] = []
        if (typed := beginning(words)) is not None:
            await rows.execute(BY_BEGINNING, values | {"typed": typed}, prepare=_PREPARED)
            found = [row["id"] for row in await rows.fetchall()]
        if len(found) < limit:
            await rows.execute(_BY_WORDS, values, prepare=_PREPARED)
            found = list(dict.fromkeys([*found, *(row["id"] for row in await rows.fetchall())]))[:limit]
        shown = await _shown(rows, document_id, found)
    return [
        ConceptHit(
            each, row["concept_class"], row["label"], row["language"], row["qualifier"], row["broader"],
            row["confirmed"],
        )
        for each in found if (row := shown.get(each)) is not None
    ]  # fmt: skip


async def _shown(
    rows: psycopg.AsyncCursor[dict[str, Any]], document_id: UUID | None, ids: Sequence[UUID] | set[UUID]
) -> dict[UUID, dict[str, Any]]:
    await rows.execute(_SHOWN, offered_to(document_id, []) | {"ids": list(ids)})
    return {row["id"]: row for row in await rows.fetchall()}
