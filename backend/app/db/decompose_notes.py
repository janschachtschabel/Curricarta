"""What a run of N1 notes in its result as it goes (plan M3b E2, E5), so that a run that failed,
was cancelled or died with its worker tells it too - no other row does, and V16 allows no finding:

- ``answered``, whether any answer came in form;
- ``empty``, the statements found to name no action (read by app/db/decompositions.py);
- ``cut``, those whose answer was cut at the cap though they were asked alone, with the cap;
- ``unformed``, those whose answer never took the form though they were asked alone;
- ``too_long``, those the model's window did not hold, which were not asked: noted for the status alone, as
  the next run looks at each again.

A statement noted as cut is held back - not due - while its wording is the same and the cap no higher than
it was then; one noted as unformed while its wording, the model and the question's version are the same. As
an empty answer, a note holds in every revision of the document.

The choice of concepts notes entries, not statements: a text is asked once for all that says it, titles
too, so an entry is told by the hash of its label's key (``held_entries``). Its ``empty`` ones name no
concept; or only ones the editors ``rejected``, by their ids, and then the entry is held no longer than each
of them is - in another revision, the concept of the same name there.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.db.anchors import CV
from app.db.runs import stage_iri

Part = Literal["decompose", "link"]  # of N1, as a run's result names it

# Added to what is there in one statement: batches written side by side lose none of each other's
_NOTE = """
UPDATE extraction_run SET result = result || jsonb_build_object(
    'answered', (result -> 'answered')::boolean OR %(answered)s,
    'empty', (result -> 'empty') || %(empty)s, 'cut', (result -> 'cut') || %(cut)s,
    'unformed', (result -> 'unformed') || %(unformed)s, 'too_long', (result -> 'too_long') || %(too_long)s
) WHERE id = %(run)s AND outcome IS NULL
"""
_HELD = """
WITH told (id, iri, text_hash) AS MATERIALIZED (
    SELECT t.id, t.iri, held.item ->> 'text_hash'
    FROM extraction_run r CROSS JOIN LATERAL (
            SELECT item FROM jsonb_path_query(r.result, '$.cut[*]') AS item
            WHERE (item ->> 'cap')::int >= %(cap)s
            UNION ALL
            SELECT item FROM jsonb_path_query(r.result, '$.unformed[*]') AS item
            WHERE r.model = %(model)s AND r.prompt_version = %(prompt)s
        ) AS held
        JOIN statement t ON t.document_id = r.document_id AND t.id::text = held.item ->> 'statement'
    WHERE r.stage_iri = %(stage)s AND r.result ->> 'part' = %(part)s AND r.document_id IN (
        SELECT %(document)s UNION
        SELECT o.id FROM document o JOIN document own ON own.iri = o.iri WHERE own.id = %(document)s
    )
)
SELECT s.id FROM told JOIN statement s ON s.document_id = %(document)s AND s.text_hash = told.text_hash
    AND (s.id = told.id OR s.iri = told.iri)
"""
# By the text alone, so an entry is asked again once it reads otherwise. A proposal is its document's: a
# revision's editors decide on its own of the name (app/db/concept_copy.py), confirmed ones are everyone's
_HELD_ENTRIES = """
SELECT DISTINCT held.item ->> 'entry'
FROM extraction_run r CROSS JOIN LATERAL (
    SELECT item FROM jsonb_path_query(r.result, '$.cut[*]') AS item WHERE (item ->> 'cap')::int >= %(cap)s
    UNION ALL
    SELECT jsonb_path_query(r.result, '$.unformed[*]')
    UNION ALL
    SELECT jsonb_path_query(r.result, '$.empty[*]')
) AS held
WHERE r.stage_iri = %(stage)s AND r.result ->> 'part' = %(part)s
    AND r.model = %(model)s AND r.prompt_version = %(prompt)s AND r.document_id IN (
        SELECT %(document)s UNION
        SELECT o.id FROM document o JOIN document own ON own.iri = o.iri WHERE own.id = %(document)s
    )
    AND NOT EXISTS (
        SELECT FROM jsonb_array_elements_text(held.item -> 'rejected') AS told (id)
        WHERE NOT EXISTS (
            SELECT FROM concept noted JOIN concept c ON c.id = noted.id
                    AND (c.home_document_id IS NULL OR c.home_document_id = %(document)s)
                OR noted.home_document_id <> %(document)s AND c.home_document_id = %(document)s
                    AND c.concept_class = noted.concept_class AND c.language = noted.language
                    AND c.label_key = noted.label_key AND c.qualifier = noted.qualifier
            WHERE noted.id = told.id::uuid AND c.review_status_iri = %(rejected)s
        )
    )
"""
_ANSWERED = """
SELECT EXISTS (
    SELECT FROM extraction_run WHERE document_id = %(document)s AND stage_iri = %(stage)s
        AND result ->> 'part' = %(part)s AND (result -> 'answered')::boolean
        AND model = %(model)s AND prompt_version = %(prompt)s
)
"""


@dataclass(frozen=True)
class Asker:
    """What a run would ask with: the model's name, the question's version, the cap on an answer."""

    model: str
    prompt_version: str
    cap: int


async def begin_notes(connection: psycopg.AsyncConnection, run_id: UUID, *, part: Part = "decompose") -> None:
    """Of a run just started: nothing noted yet."""
    lists: dict[str, Any] = {"empty": [], "cut": [], "unformed": [], "too_long": []}
    nothing = {"part": part, "answered": False} | lists
    await connection.execute("UPDATE extraction_run SET result = %s WHERE id = %s", (Jsonb(nothing), run_id))


async def note(
    connection: psycopg.AsyncConnection,
    run_id: UUID,
    *,
    answered: bool = False,
    empty: Sequence[dict[str, Any]] = (),
    cut: Sequence[dict[str, Any]] = (),
    unformed: Sequence[dict[str, Any]] = (),
    too_long: Sequence[dict[str, Any]] = (),
) -> None:
    """Add these to the notes of a run not ended, in the caller's transaction."""
    lists = {"empty": empty, "cut": cut, "unformed": unformed, "too_long": too_long}
    given = {name: Jsonb(list(items)) for name, items in lists.items()}
    await connection.execute(_NOTE, {"run": run_id, "answered": answered} | given)


async def held_back(
    connection: psycopg.AsyncConnection, document_id: UUID, asker: Asker, *, part: Part = "decompose"
) -> set[UUID]:
    """The document's statements that ``asker`` would ask in vain, by the notes of the runs before."""
    return {found for (found,) in await _rows(connection, _HELD, document_id, asker, part)}


async def held_entries(connection: psycopg.AsyncConnection, document_id: UUID, asker: Asker) -> set[str]:
    """The entries of the choice of concepts that ``asker`` was answered in vain or for good, by the hashes
    the runs before noted: not one whose rejected concept is open again."""
    return {found for (found,) in await _rows(connection, _HELD_ENTRIES, document_id, asker, "link")}


async def was_answered(
    connection: psycopg.AsyncConnection, document_id: UUID, asker: Asker, *, part: Part = "decompose"
) -> bool:
    """Whether a run on the document, one going on too, had an answer in form to the same question by the
    same model."""
    [(found,)] = await _rows(connection, _ANSWERED, document_id, asker, part)
    return bool(found)


async def _rows(
    connection: psycopg.AsyncConnection, query: str, document_id: UUID, asker: Asker, part: Part
) -> list[tuple[Any, ...]]:
    given = {"model": asker.model, "prompt": asker.prompt_version, "cap": asker.cap}
    cursor = await connection.execute(
        query,
        given
        | {"document": document_id, "part": part, "stage": stage_iri("N1"), "rejected": CV + "rev_rejected"},
    )
    return await cursor.fetchall()
