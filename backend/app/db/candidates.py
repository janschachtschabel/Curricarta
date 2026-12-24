"""The search for the concepts a text may speak of (plan M3b E3): by its words and parts of words, and by the
vectors of a small model, the two ranked together, then by those of a larger one (``candidates_for``); and the
editors' search, by words alone (``search_concepts``).

Found are the confirmed concepts and the proposals of the document that asks, neither rejected nor merged:
another document's proposal would tell its words. Vectors are compared within one version of one model alone,
and exactly, without an index (plan M3b V5). What has no vector is found by its words. Ties go by the id, so
that one question has one answer.

A text's vector counts only where it is of the text as asked (``embedding.text_hash``): after an edit it would
find what the former wording spoke of. A concept's counts although the concept was renamed since, until it is
embedded again: it is still of that concept, and what is offered is the present label.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, get_args
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.anchors import CV
from app.db.concepts import ConceptClass

Variant = Literal["text", "m2v", "text_m2v", "text_m2v_e5"]
RRF_K: Final = 60  # Reciprocal Rank Fusion: each channel gives a concept 1 / (RRF_K + its rank there)
_WORD: Final = re.compile(r"[^\W_]+")
MOST_WORDS: Final = 100  # of a text compared by their likeness; its other words are searched as they are
# An ambiguous name too: whether its context holds is for whoever chooses among the candidates
_ROLES: Final = ["alt", "hidden", "ambiguous"]

# What may be seen: of the concept c, and of the vector e. The vectors' own filter leaves out other documents'
# many before the concepts are looked up, and is there for an index to take
_SEEN = """c.merged_into_id IS NULL AND c.review_status_iri <> %(rejected)s
    AND (c.home_document_id IS NULL OR c.home_document_id = %(document)s)"""
_SEEN_VECTOR = "e.vector IS NOT NULL AND (e.document_id IS NULL OR e.document_id = %(document)s)"
_OFFERED = f"c.concept_class = ANY(%(classes)s) AND {_SEEN}"

# Each concept by the label that fits best: by how much of it the text says - the share of its words, in any
# form, or its likeness to one word of the text, which finds a compound by its part -, then by how many words.
# Word by word, as a whole phrase is like none of its words, and each word once for all texts. The words are
# split before (``_words``): split here, the planner took them for a hundred times as many and read every
# label for each. The query is written of the text's lexemes, quoted: no sign of the text is an operator
_BY_TEXT = rf"""
asked AS MATERIALIZED (
    SELECT a.n, said.lexemes, said.query
    FROM unnest(%(texts)s::text[]) WITH ORDINALITY AS a (text, n) CROSS JOIN LATERAL (
        SELECT array_agg(lexeme) AS lexemes, string_agg(
            '''' || replace(replace(lexeme, '\', '\\'), '''', '''''') || '''', ' | '
        )::tsquery AS query
        FROM unnest(to_tsvector('german', a.text))
    ) AS said
), word AS MATERIALIZED (
    SELECT word, number FROM unnest(%(words)s::text[]) WITH ORDINALITY AS w (word, number)
    WHERE cardinality(ts_lexize('german_stem', word)) > 0  -- no stop word
), alike AS MATERIALIZED (
    SELECT w.number, c.id, similarity(c.pref_label, w.word) AS fit
    FROM word w JOIN concept c ON c.pref_label %% w.word
    WHERE {_OFFERED}
    UNION ALL
    SELECT w.number, c.id, similarity(l.label, w.word)
    FROM word w JOIN concept_label l ON l.label %% w.word JOIN concept c ON c.id = l.concept_id
    WHERE l.role = ANY(%(roles)s) AND {_OFFERED}
), sharing AS (
    SELECT a.n, c.id, c.pref_label AS label, a.lexemes
    FROM asked a JOIN concept c ON to_tsvector('german', c.pref_label) @@ a.query
    WHERE {_OFFERED}
    UNION ALL
    SELECT a.n, c.id, l.label, a.lexemes
    FROM asked a JOIN concept_label l ON to_tsvector('german', l.label) @@ a.query
        JOIN concept c ON c.id = l.concept_id
    WHERE l.role = ANY(%(roles)s) AND {_OFFERED}
), fitting AS (
    SELECT s.n, s.id, said.words::real / said.of_all AS fit, said.words
    FROM sharing s CROSS JOIN LATERAL (
        SELECT count(*) FILTER (WHERE lexeme = ANY(s.lexemes)) AS words, count(*) AS of_all
        FROM unnest(tsvector_to_array(to_tsvector('german', s.label))) AS lexeme
    ) AS said
    UNION ALL
    SELECT s.n, a.id, a.fit, 0
    FROM unnest(%(said_by)s::bigint[], %(said)s::bigint[]) AS s (n, number) JOIN alike a USING (number)
), by_text AS (
    SELECT n, id, 'text' AS channel, rank FROM (
        SELECT n, id, row_number() OVER (PARTITION BY n ORDER BY max(fit) DESC, max(words) DESC, id) AS rank
        FROM fitting GROUP BY n, id
    ) AS ranked
    WHERE rank <= %(pool)s
)"""  # noqa: S608 - fixed parts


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


# The vectors to compare are chosen first, once for all texts: a distance between two versions may be an error
_BY_M2V = f"""
{_asked_with("m2v")}, offered_m2v AS MATERIALIZED (
    SELECT c.id, e.vector
    FROM embedding e JOIN concept c ON c.id = e.subject_id
    WHERE e.model = 'm2v' AND e.model_version = %(m2v)s AND {_SEEN_VECTOR} AND {_OFFERED}
), by_m2v AS (
    SELECT a.n, near.id, 'm2v' AS channel,
        row_number() OVER (PARTITION BY a.n ORDER BY near.distance, near.id) AS rank
    FROM asked_m2v a CROSS JOIN LATERAL (
        SELECT o.id, o.vector <=> a.vector AS distance FROM offered_m2v o
        ORDER BY distance, o.id LIMIT %(pool)s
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
_BY_E5 = f"""
{_asked_with("e5")}, measured AS (
    SELECT p.*, e.vector <=> a.vector AS distance
    FROM pooled p LEFT JOIN asked_e5 a ON a.n = p.n
        LEFT JOIN embedding e ON e.subject_id = p.id AND e.model = 'e5' AND e.model_version = %(e5)s
            AND {_SEEN_VECTOR}
), anew AS (
    SELECT *, row_number() OVER (PARTITION BY n ORDER BY distance NULLS LAST, place) AS new_place
    FROM measured
)"""  # noqa: S608 - fixed parts
_AS_MEASURED = """
SELECT n, id, score,
    CASE WHEN distance IS NULL THEN ranks ELSE ranks || jsonb_build_object('e5', new_place) END AS ranks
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
SELECT s.id, s.concept_class, s.pref_label AS label, s.qualifier, s.home_document_id IS NULL AS confirmed, (
    SELECT c.pref_label FROM above a JOIN concept c ON c.id = a.reached
    WHERE a.id = s.id AND c.id <> s.id AND {_SEEN}
    ORDER BY c.pref_label COLLATE "C", c.id LIMIT 1
) AS broader
FROM concept s WHERE s.id = ANY(%(ids)s)
"""  # noqa: S608 - fixed parts
_BY_WORDS = f"WITH {_BY_TEXT} SELECT id FROM by_text ORDER BY rank"  # noqa: S608 - fixed parts
# Compiling a query of so many parts takes longer than running it
_NO_JIT = "SET LOCAL jit = off"


@dataclass(frozen=True)
class Sought:
    """A text to find concepts for, and the subject its vector is kept under (app/db/embeddings.py): the text
    to the letter as the subject has it, or it is searched by its words alone."""

    subject_id: UUID
    text: str


@dataclass(frozen=True)
class Candidate:
    """A concept offered: ``ranks`` are its places from 1 in the channels that found it (``text``, ``m2v``)
    and among those ``e5`` knows, ``score`` what the ranks of the two channels sum to, whatever e5 says. Only
    the ``qualifier`` tells homonyms apart; it is empty where there is none."""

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
    the same for any number of texts."""
    if not sought:
        return []
    asked_for = variant.split("_")
    channels = [name for name in asked_for if name == "text" or (name == "m2v" and name in versions)]
    if not channels:
        return [[] for _ in sought]
    parts = [{"text": _BY_TEXT, "m2v": _BY_M2V}[name] for name in channels]
    ranked = " UNION ALL ".join(f"SELECT * FROM by_{name}" for name in channels)  # noqa: S608 - fixed parts
    parts.append(_POOLED.format(channels=ranked))
    chosen = _AS_POOLED
    if "e5" in asked_for and "e5" in versions:
        parts.append(_BY_E5)
        chosen = _AS_MEASURED
    texts = [each.text for each in sought]
    values = _values(document_id, ["content"]) | dict(versions) | _words(texts) | {
        "subjects": [each.subject_id for each in sought],
        "k": RRF_K, "limit": limit, "pool": pool,
    }  # fmt: skip
    async with connection.transaction(), connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_NO_JIT)
        await rows.execute("WITH " + ",".join(parts) + chosen, values)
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
    connection: psycopg.AsyncConnection, words: str, *, document_id: UUID | None, limit: int = 20
) -> list[ConceptHit]:
    """The concepts of every class whose names share words, or parts of them, with ``words``, the best fitting
    first: the confirmed ones, and the document's own proposals where one is named - whether the caller may
    read it is for the caller to ask."""
    values = _values(document_id, list(get_args(ConceptClass))) | _words([words]) | {"pool": limit}
    async with connection.transaction(), connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_NO_JIT)
        await rows.execute(_BY_WORDS, values)
        found = [row["id"] for row in await rows.fetchall()]
        shown = await _shown(rows, document_id, found)
    return [
        ConceptHit(
            each, row["concept_class"], row["label"], row["qualifier"], row["broader"], row["confirmed"]
        )
        for each in found if (row := shown.get(each)) is not None
    ]  # fmt: skip


def _words(texts: Sequence[str]) -> dict[str, Any]:
    """The texts, their different words, and which text says which, both by their places from 1."""
    places: dict[str, int] = {}
    said: list[tuple[int, int]] = []
    for n, text in enumerate(texts, 1):
        for word in list(dict.fromkeys(_WORD.findall(text.lower())))[:MOST_WORDS]:
            said.append((n, places.setdefault(word, len(places) + 1)))
    return {
        "texts": list(texts), "words": list(places),
        "said_by": [n for n, _ in said], "said": [number for _, number in said],
    }  # fmt: skip


def _values(document_id: UUID | None, classes: list[str]) -> dict[str, Any]:
    return {
        "document": document_id, "classes": classes, "roles": _ROLES, "rejected": CV + "rev_rejected",
    }  # fmt: skip


async def _shown(
    rows: psycopg.AsyncCursor[dict[str, Any]], document_id: UUID | None, ids: Sequence[UUID] | set[UUID]
) -> dict[UUID, dict[str, Any]]:
    await rows.execute(_SHOWN, _values(document_id, []) | {"ids": list(ids)})
    return {row["id"]: row for row in await rows.fetchall()}
