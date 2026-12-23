"""Rows the tests of the interpretation share (migration interpretation): the vocabulary they point at, beside
that of tests.db.concept_rows, a decomposition of a statement and a link to a concept."""

import uuid
from typing import Any

import psycopg

from app.domain.wording import text_hash
from tests.db.concept_rows import seed_concept_vocabulary
from tests.db.l1 import CUR, CV, add_entity, seed_vocabulary

FKF = "https://w3id.org/wlo/curriculum/profile/vocational#"
VOCABULARY: dict[str, list[tuple[str, list[str], list[str]]]] = {
    CV + "Autonomies": [(CV + "aut_guided", [], [])],
    CV + "KnowledgeTypes": [(CV + "kt_factual", [], [])],
    FKF + "FKFModel": [(FKF + "fkf-kenntnisse", [CUR + "CompetenceDimension"], [])],
}


def seed_interpretation_vocabulary(connection: psycopg.Connection) -> None:
    seed_concept_vocabulary(connection)
    seed_vocabulary(connection, VOCABULARY)


def add_decomposition(
    connection: psycopg.Connection, document: uuid.UUID, statement: uuid.UUID, **columns: Any
) -> uuid.UUID:
    """The model's proposal of what the statement of tests.db.l1 asks: to plan the work."""
    return _add(
        connection,
        "decomposition",
        {
            "document_id": document,
            "statement_id": statement,
            "position": 1,
            "text_hash": text_hash("Die Lernenden planen ihre Arbeit."),
            "action_text": "planen",
            "object_text": "ihre Arbeit",
            "origin_scheme": CV + "Origins",
            "origin_iri": CV + "orig_model",
            "review_status_scheme": CV + "ReviewStatuses",
            "review_status_iri": CV + "rev_proposed",
        }
        | columns,
    )


def add_link(
    connection: psycopg.Connection,
    document: uuid.UUID,
    holder: str,
    holder_id: uuid.UUID | None,
    concept: uuid.UUID,
    **columns: Any,
) -> uuid.UUID:
    """What the row ``holder_id`` in the column ``holder`` mentions, by the model's choice."""
    return _add(
        connection,
        "concept_link",
        {
            "document_id": document,
            holder: holder_id,
            "relation": "mentions",
            "concept_id": concept,
            "text_hash": text_hash("Die Lernenden planen ihre Arbeit."),
            "origin_scheme": CV + "Origins",
            "origin_iri": CV + "orig_model",
            "method_scheme": CV + "Methods",
            "method_iri": CV + "meth_llmChoice",
            "review_status_scheme": CV + "ReviewStatuses",
            "review_status_iri": CV + "rev_proposed",
        }
        | columns,
    )


def _add(connection: psycopg.Connection, table: str, values: dict[str, Any]) -> uuid.UUID:
    made = add_entity(connection, table)
    names, marks = ", ".join(values), ", ".join(["%s"] * len(values))
    connection.execute(
        f"INSERT INTO {table} (id, {names}) VALUES (%s, {marks})",  # noqa: S608 - the tests' own names
        (made, *values.values()),
    )
    return made
