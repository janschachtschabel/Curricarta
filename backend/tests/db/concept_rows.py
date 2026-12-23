"""Rows the tests of the concepts share (migration concept): the vocabulary they point at, beside that of
tests.db.l1, and a concept - a document's proposal, or a confirmed one without a document."""

import uuid
from typing import Any

import psycopg

from tests.db.l1 import CUR, CV, add_entity, seed_vocabulary

OP = "https://w3id.org/wlo/curriculum/operator/"
CONCEPT_VOCABULARY: dict[str, list[tuple[str, list[str], list[str]]]] = {
    CV + "Methods": [
        (CV + "meth_llmChoice", [], []),
        (CV + "meth_pattern", [], []),
        (CV + "meth_manual", [], []),
    ],
    CV + "ContentGranularities": [(CV + "gran_topic", [], []), (CV + "gran_concept", [], [])],
    OP + "Lemmas": [
        (OP + "anwenden", [CUR + "OperatorLemma"], []),
        (OP + "beschreiben", [CUR + "OperatorLemma"], []),
    ],
}


def seed_concept_vocabulary(connection: psycopg.Connection) -> None:
    """The concepts of tests.db.l1 and those a concept's columns point at."""
    seed_vocabulary(connection)
    seed_vocabulary(connection, CONCEPT_VOCABULARY)


def add_concept(
    connection: psycopg.Connection, home: uuid.UUID | None, label: str = "Stromstärke", **columns: Any
) -> uuid.UUID:
    """A content concept the model proposed in the document ``home`` - a confirmed one, with its IRI, where
    that is None -, with ``columns`` beside."""
    made = add_entity(connection, "concept")
    values = {
        "concept_class": "content",
        "pref_label": label,
        "label_key": label.casefold(),
        "origin_scheme": CV + "Origins",
        "origin_iri": CV + "orig_model",
        "method_scheme": CV + "Methods",
        "method_iri": CV + "meth_llmChoice",
        "review_status_scheme": CV + "ReviewStatuses",
        "review_status_iri": CV + ("rev_proposed" if home else "rev_confirmed"),
        "home_document_id": home,
        "iri": None if home else f"https://example.org/concept/{made}",
    } | columns
    names = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    connection.execute(
        f"INSERT INTO concept (id, {names}) VALUES (%s, {marks})",  # noqa: S608 - the tests' own names
        (made, *values.values()),
    )
    return made


def add_competency(
    connection: psycopg.Connection, home: uuid.UUID | None, content: uuid.UUID, **columns: Any
) -> uuid.UUID:
    """A competency concept: to apply what ``content`` is."""
    parts = {"concept_class": "competency", "operator_iri": OP + "anwenden", "content_concept_id": content}
    return add_concept(connection, home, "Stromstärke anwenden", **(parts | columns))


def confirm(connection: psycopg.Connection, concept: uuid.UUID) -> None:
    """The proposal made general, as the editors' confirmation makes it."""
    connection.execute(
        "UPDATE concept SET review_status_iri = %s, iri = %s, home_document_id = NULL,"
        " revision = revision + 1 WHERE id = %s",
        (CV + "rev_confirmed", f"https://example.org/concept/{concept}", concept),
    )


def merge(
    connection: psycopg.Connection, source: uuid.UUID, target: uuid.UUID | None, by: uuid.UUID | None = None
) -> None:
    """``source`` merged into ``target`` by the operation ``by``, or taken apart again where both are None."""
    connection.execute(
        "UPDATE concept SET merged_into_id = %s, merge_id = %s WHERE id = %s", (target, by, source)
    )
