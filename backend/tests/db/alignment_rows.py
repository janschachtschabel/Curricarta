"""Rows the tests of the alignments share (migration alignment): the relations they point at, beside the
vocabulary of tests.db.concept_rows, and an alignment of a concept to an invented Wikidata item."""

import uuid
from typing import Any

import psycopg

from tests.db.concept_rows import seed_concept_vocabulary
from tests.db.l1 import CV, add_entity, seed_vocabulary

RELATIONS: dict[str, list[tuple[str, list[str], list[str]]]] = {
    CV + "AlignmentRelations": [(CV + "rel_exactMatch", [], []), (CV + "rel_closeMatch", [], [])]
}
ITEM = "http://www.wikidata.org/entity/Q900000001"


def seed_alignment_vocabulary(connection: psycopg.Connection) -> None:
    seed_concept_vocabulary(connection)
    seed_vocabulary(connection, RELATIONS)


def add_alignment(connection: psycopg.Connection, source: uuid.UUID, **columns: Any) -> uuid.UUID:
    """The model's proposal that ``source`` is close to the item, with ``columns`` beside."""
    made = add_entity(connection, "alignment")
    values = {
        "source_id": source,
        "system": "wikidata",
        "target_iri": ITEM,
        "target_label": "Erfundene Folge",
        "target_version": "2026-12-01",
        "relation_scheme": CV + "AlignmentRelations",
        "relation_iri": CV + "rel_closeMatch",
        "origin_scheme": CV + "Origins",
        "origin_iri": CV + "orig_model",
        "method_scheme": CV + "Methods",
        "method_iri": CV + "meth_llmChoice",
        "review_status_scheme": CV + "ReviewStatuses",
        "review_status_iri": CV + "rev_proposed",
        "confidence": 0.5,
        "source_hash": "a" * 64,
    } | columns
    names = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    connection.execute(
        f"INSERT INTO alignment (id, {names}) VALUES (%s, {marks})",  # noqa: S608 - the tests' own names
        (made, *values.values()),
    )
    return made
