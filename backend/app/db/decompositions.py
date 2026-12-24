"""What the statements of a document ask for, one action each (plan M3b B2; migration interpretation;
cur:Decomposition): which statements are due to be decomposed (``due_statements``), and a statement's
decompositions written in place of those a run before made (``replace_decompositions``). Read back with their
links in app/db/interpretations.py.

What a person decided on stays: a decomposition reviewed or written by one, or one with such a link. Then
nothing of the statement is replaced, and it is not due either, though its wording changed since - its answer
would be paid for and thrown away with every run. It is told as stale, and due once the decisions are taken
back (review status proposed).

A statement the model found nothing to decompose in has no row to say so: its run tells it, in its result
``{"part": "decompose", "empty": [<empty_answer>, ...]}``, whatever its outcome.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, LiteralString
from uuid import UUID

import psycopg
from psycopg.rows import class_row, dict_row

from app.db.anchors import CV, new_entity
from app.db.decompose_notes import Asker, held_back
from app.db.nodes import lock_tree
from app.db.runs import stage_iri
from app.domain.interpretation import DECOMPOSED_KINDS, Check
from app.domain.text import storable

TEXT_LIMIT: Final = 20_000  # signs of a text quoted, as the migration's checks have it: a statement's own
MODEL, HUMAN = CV + "orig_model", CV + "orig_human"
PROPOSED, REJECTED = CV + "rev_proposed", CV + "rev_rejected"

# A link l a person decided on: set by hand, confirmed or rejected
LINK_DECIDED: Final[LiteralString] = "(l.origin_iri = %(human)s OR l.review_status_iri <> %(proposed)s)"
# A decomposition d a person decided on, itself or a link of it
_DECIDED: LiteralString = f"""
(d.origin_iri = %(human)s OR d.review_status_iri <> %(proposed)s OR EXISTS (
    SELECT FROM concept_link l WHERE l.decomposition_id = d.id AND {LINK_DECIDED}
))
"""
# A statement s a person decided on something of: a decomposition or a link, its own or a decomposition's
STATEMENT_DECIDED: Final[LiteralString] = f"""(
    EXISTS (SELECT FROM decomposition d WHERE d.statement_id = s.id AND {_DECIDED})
    OR EXISTS (SELECT FROM concept_link l WHERE l.statement_id = s.id AND {LINK_DECIDED})
)"""  # noqa: S608 - fixed parts
# A statement s to decompose, k its kind
_TO_DECOMPOSE = "k.notation = ANY(%(kinds)s) AND s.review_status_iri <> %(rejected)s"
_STANDING = f"""
SELECT EXISTS (SELECT FROM decomposition d WHERE d.statement_id = s.id AND {_DECIDED})
FROM statement s JOIN vocab_concept k ON k.iri = s.statement_kind_iri
WHERE s.id = %(statement)s AND s.document_id = %(document)s AND s.text_hash = %(hash)s AND {_TO_DECOMPOSE}
"""  # noqa: S608 - fixed parts
_INSERT = """
INSERT INTO decomposition (id, document_id, statement_id, position, text_hash, action_text, operator_iri,
    object_text, condition_text, quality_criterion, development_qualifier, autonomy_scheme, autonomy_iri,
    knowledge_type_scheme, knowledge_type_iri, competence_dimension_iri, checks, origin_scheme, origin_iri,
    review_status_scheme, review_status_iri, confidence, run_id)
VALUES (%(id)s, %(document)s, %(statement)s, %(position)s, %(hash)s, %(action)s, %(operator)s, %(object)s,
    %(condition)s, %(quality)s, %(development)s,
    CASE WHEN %(autonomy)s::text IS NOT NULL THEN %(autonomies)s END, %(autonomy)s,
    CASE WHEN %(knowledge)s::text IS NOT NULL THEN %(knowledge_types)s END, %(knowledge)s, %(dimension)s,
    %(checks)s, %(origins)s, %(origin)s, %(statuses)s, %(proposed)s, %(confidence)s, %(run)s)
"""
# The document's nodes: the titles from the top to each, its own the last, and its place in the tree's order
PLACE: Final = """place (id, path, positions) AS (
    SELECT id, array_remove(ARRAY[original_title], NULL), ARRAY[position]
    FROM node WHERE document_id = %(document)s AND parent_id IS NULL
    UNION ALL
    SELECT n.id, p.path || array_remove(ARRAY[n.original_title], NULL), p.positions || n.position
    FROM node n JOIN place p ON n.parent_id = p.id WHERE n.document_id = %(document)s
)"""
# A run r of the decomposition, of any revision of the document
_OF_RUNS = """
r.stage_iri = %(stage)s AND r.result ->> 'part' = 'decompose' AND r.document_id IN (
    SELECT %(document)s UNION
    SELECT o.id FROM document o JOIN document own ON own.iri = o.iri WHERE own.id = %(document)s
)
"""
# An answer that was empty counts for the wording it was given for, and in every revision of the document: a
# statement's IRI names the same in each. MATERIALIZED: the planner looks into the runs' results again for
# each statement otherwise
_EMPTY = f"""
empty (id, iri, text_hash) AS MATERIALIZED (
    SELECT t.id, t.iri, told ->> 'text_hash'
    FROM extraction_run r CROSS JOIN LATERAL jsonb_path_query(r.result, '$.empty[*]') AS told
        JOIN statement t ON t.document_id = r.document_id AND t.id::text = told ->> 'statement'
    WHERE {_OF_RUNS}
)
"""  # noqa: S608 - fixed parts
_OPEN = f"""
s.document_id = %(document)s AND {_TO_DECOMPOSE}
    AND NOT EXISTS (
        SELECT FROM decomposition d
        WHERE d.statement_id = s.id AND (d.text_hash = s.text_hash OR {_DECIDED})
    )
"""
# In the tree's order, each with the titles above it
_DUE = f"""
WITH RECURSIVE {PLACE}, {_EMPTY}
SELECT s.id AS statement_id, s.text_hash, s.verbatim, k.notation AS kind, p.path
FROM statement s JOIN vocab_concept k ON k.iri = s.statement_kind_iri JOIN place p ON p.id = s.node_id
WHERE {_OPEN}
    AND NOT EXISTS (
        SELECT FROM empty e WHERE e.text_hash = s.text_hash AND (e.id = s.id OR e.iri = s.iri)
    )
ORDER BY p.positions, s.position
"""  # noqa: S608 - fixed parts
# The statements due, and with how those that are held back: noted by any run as cut, else by the last one as
# too long for the model's window, else by any as unformed; one found empty is not due.
# Statements and notes are laid together and grouped by what both name - the statement, by its IRI in every
# revision or its id before it has one, and its wording -, not joined: where the planner thinks the document
# small, it compares each statement with each note, seconds of every look at the status
DUE: Final = f"""laid (said, text_hash, id, how) AS (
    SELECT coalesce(s.iri, s.id::text), s.text_hash, s.id, NULL
    FROM statement s JOIN vocab_concept k ON k.iri = s.statement_kind_iri WHERE {_OPEN}
    UNION ALL
    SELECT coalesce(t.iri, t.id::text), told.item ->> 'text_hash', NULL, told.how
    FROM extraction_run r CROSS JOIN LATERAL (
            SELECT 'empty', jsonb_path_query(r.result, '$.empty[*]') UNION ALL
            SELECT 'cut', jsonb_path_query(r.result, '$.cut[*]') UNION ALL
            SELECT 'unformed', jsonb_path_query(r.result, '$.unformed[*]')
        ) AS told (how, item)
        JOIN statement t ON t.document_id = r.document_id AND t.id = (told.item ->> 'statement')::uuid
    WHERE {_OF_RUNS}
    UNION ALL
    SELECT coalesce(t.iri, t.id::text), item ->> 'text_hash', NULL, 'too_long'
    FROM (
            SELECT result FROM extraction_run
            WHERE document_id = %(document)s AND stage_iri = %(stage)s AND result ->> 'part' = 'decompose'
            ORDER BY started_at DESC, id DESC LIMIT 1
        ) AS last CROSS JOIN LATERAL jsonb_path_query(last.result, '$.too_long[*]') AS item
        JOIN statement t ON t.document_id = %(document)s AND t.id = (item ->> 'statement')::uuid
), due (statement_id, how) AS (
    SELECT (array_agg(id) FILTER (WHERE id IS NOT NULL))[1], min(how) FROM laid
    GROUP BY said, text_hash HAVING count(id) > 0 AND count(*) FILTER (WHERE how = 'empty') = 0
)"""  # noqa: S608 - fixed parts
_COUNT_DUE = f"""
WITH {DUE}
SELECT count(*) FILTER (WHERE how IS NULL) AS due, count(*) FILTER (WHERE how = 'cut') AS cut,
    count(*) FILTER (WHERE how = 'unformed') AS unformed, count(*) FILTER (WHERE how = 'too_long') AS too_long
FROM due
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class NewDecomposition:
    """One action a statement asks for, its texts as the statement says them and the values of lists by their
    IRIs: proposed, by the model unless ``origin`` says otherwise. ValueError for a text the table does not
    keep: a blank one, one over ``TEXT_LIMIT``, one with a NUL."""

    action_text: str
    object_text: str | None
    operator_iri: str | None = None
    condition_text: str | None = None
    quality_criterion: str | None = None
    development_qualifier: str | None = None
    autonomy: str | None = None
    knowledge_type: str | None = None
    competence_dimension: str | None = None
    checks: tuple[Check, ...] = ()
    confidence: Decimal | None = None
    origin: str = MODEL

    def __post_init__(self) -> None:
        for text in (
            self.action_text, self.object_text, self.condition_text, self.quality_criterion,
            self.development_qualifier,
        ):  # fmt: skip
            quoted(text)


@dataclass(frozen=True)
class DueStatement:
    """A statement to decompose: its wording and that wording's hash, the notation of its kind, and the
    titles of the nodes it lies under, from the top."""

    statement_id: UUID
    text_hash: str
    verbatim: str
    kind: str
    path: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", tuple(self.path))  # read as a list


def quoted(text: str | None) -> None:
    """ValueError where the interpretation's tables do not keep ``text`` as words of the document."""
    storable(text)
    if text is not None and not (text.strip() and len(text) <= TEXT_LIMIT):
        raise ValueError(f"a text quoted has 1 to {TEXT_LIMIT} signs and is not blank")


def empty_answer(statement_id: UUID, text_hash: str) -> dict[str, str]:
    """What a run's result says of a statement the model found nothing to decompose in, read by its hash."""
    return {"statement": str(statement_id), "text_hash": text_hash}


async def due_statements(
    connection: psycopg.AsyncConnection, document_id: UUID, asker: Asker | None = None
) -> list[DueStatement]:
    """The document's statements to decompose, in its order: of the kinds decomposed, not rejected, with no
    decomposition of their wording as it is, none a person decided on, and no empty answer to it; without
    those ``asker`` would ask in vain, where one is given (app/db/decompose_notes.py)."""
    async with connection.cursor(row_factory=class_row(DueStatement)) as rows:
        await rows.execute(_DUE, asking(document_id) | {"stage": stage_iri("N1")})
        due = await rows.fetchall()
    held = set() if asker is None or not due else await held_back(connection, document_id, asker)
    return [statement for statement in due if statement.statement_id not in held]


async def count_due(connection: psycopg.AsyncConnection, document_id: UUID) -> dict[str, int]:
    """How many statements are ``due``, and apart from them how many would be but for what a run, any of them,
    noted of their wording as it is, ``cut`` or ``unformed``, or the last of them, ``too_long``. Without
    knowing who asks: another model, another question or a higher cap takes some of these up again
    (``due_statements`` with an ``Asker``)."""
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_COUNT_DUE, asking(document_id) | {"stage": stage_iri("N1")})
        found = await rows.fetchone()
    assert found is not None  # noqa: S101 - one row of counts
    return found


async def replace_decompositions(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    run_id: UUID,
    statement_id: UUID,
    text_hash: str,
    made: Sequence[NewDecomposition],
) -> int | None:
    """``made`` in this order in place of what runs before made of the statement, whose links go with it; how
    many were written. 0 where a person decided on what stands, and it stays. None where the document has no
    such statement any more, or it is none to decompose as it was read: its wording is not the one of
    ``text_hash``, its kind changed, it was rejected. Under the tree's lock, as a statement's changes are."""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        asked = asking(document_id) | {"statement": statement_id, "hash": text_hash}
        cursor = await connection.execute(_STANDING, asked)
        found = await cursor.fetchone()
        if found is None:
            return None
        if found[0]:
            return 0
        await connection.execute("DELETE FROM decomposition WHERE statement_id = %s", (statement_id,))
        for position, new in enumerate(made, 1):
            values = {
                "id": await new_entity(connection, "decomposition"), "position": position, "run": run_id,
                "action": new.action_text, "operator": new.operator_iri, "object": new.object_text,
                "condition": new.condition_text, "quality": new.quality_criterion,
                "development": new.development_qualifier, "autonomy": new.autonomy,
                "autonomies": CV + "Autonomies", "knowledge": new.knowledge_type,
                "knowledge_types": CV + "KnowledgeTypes", "dimension": new.competence_dimension,
                "checks": list(new.checks), "origins": CV + "Origins", "origin": new.origin,
                "statuses": CV + "ReviewStatuses", "confidence": new.confidence,
            }  # fmt: skip
            await connection.execute(_INSERT, asked | values)
        return len(made)


def asking(document_id: UUID) -> dict[str, object]:
    """What the queries here name of the vocabulary, for one document."""
    return {
        "document": document_id,
        "kinds": list(DECOMPOSED_KINDS),
        "human": HUMAN,
        "proposed": PROPOSED,
        "rejected": REJECTED,
    }
