"""What taking nodes or statements away does to the rows that name them and stay (migrations rule_link,
assessment, placement), counted before they go, under the tree's lock: a placement at a node goes with it
(cur:inNode) and the node it placed counts its revision one up - the token of a set of its placements -; a
rule's link and an assessment's target go, and that rule or assessment counts its revision one up and is
proposed again, as an edit of it would leave it (app/db/rules.py, app/db/assessments.py) - a rejected one
stays rejected, as nobody brings it back. So a view read before is stale, not one with a row or a target gone.
The assessments at a node go with it, their parts included. The rules are written in no order of theirs:
beside python -m app.db.name_frozen, which writes those of open draft copies without the tree's lock, one of
the two may be ended as a deadlock, with nothing changed, and is to be asked again. Called by
app/db/node_drop.py ``drop_node`` and app/db/statement_editing.py ``drop_or_reject_statement``."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

import psycopg

CV = "https://w3id.org/wlo/curriculum/vocab#"
_PLACED_AT = """
UPDATE node SET revision = revision + 1 WHERE id IN (
    SELECT p.node_id FROM placement p WHERE p.document_id = %(document)s AND p.in_node_id = ANY(%(nodes)s)
        AND NOT p.node_id = ANY(%(nodes)s)
)
"""
# the assessments that go, the links and the targets of those that stay; the rules and assessments that lose
# one written in the same statement. An editor linked them: where each came from stays an editor's.
_CUT = """
WITH RECURSIVE going (id) AS (
    SELECT id FROM assessment WHERE document_id = %(document)s AND node_id = ANY(%(nodes)s)
    UNION ALL SELECT a.id FROM assessment a JOIN going g
        ON a.document_id = %(document)s AND a.parent_assessment_id = g.id
), link (rule) AS (
    SELECT frame_part_id FROM rule_link WHERE document_id = %(document)s AND node_id = ANY(%(nodes)s)
    UNION ALL
    SELECT frame_part_id FROM rule_link
    WHERE document_id = %(document)s AND statement_id = ANY(%(statements)s)
), target (assessment) AS (
    SELECT t.assessment_id FROM assessment_target t
    WHERE t.document_id = %(document)s
        AND (t.node_id = ANY(%(nodes)s) OR t.statement_id = ANY(%(statements)s))
        AND NOT EXISTS (SELECT FROM going g WHERE g.id = t.assessment_id)
), rule AS (
    UPDATE frame_part SET revision = revision + 1, updated_at = now(),
        review_status_iri = CASE WHEN review_status_iri = %(rejected)s THEN review_status_iri
                                 ELSE %(proposed)s END
    WHERE id IN (SELECT rule FROM link)
), assessed AS (
    UPDATE assessment SET revision = revision + 1, updated_at = now(),
        review_status_iri = CASE WHEN review_status_iri = %(rejected)s THEN review_status_iri
                                 ELSE %(proposed)s END
    WHERE id IN (SELECT assessment FROM target)
)
SELECT (SELECT count(*) FROM going), (SELECT count(*) FROM link) + (SELECT count(*) FROM target)
"""


@dataclass(frozen=True)
class Cut:
    assessments: int  # those that go with the nodes, their parts included
    links: int  # rules' links and assessments' targets that go from what stays


async def count_cut(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    *,
    nodes: Sequence[UUID] = (),
    statements: Sequence[UUID] = (),
) -> Cut:
    """Count on, and propose again, what names one of the document's ``nodes`` or ``statements`` and stays, as
    the module says; what goes beside them."""
    params = {
        "document": document_id, "nodes": list(nodes), "statements": list(statements),
        "rejected": CV + "rev_rejected", "proposed": CV + "rev_proposed",
    }  # fmt: skip
    await connection.execute(_PLACED_AT, params)
    cursor = await connection.execute(_CUT, params)
    found = await cursor.fetchone()
    assert found is not None  # noqa: S101 - two counts
    return Cut(assessments=int(found[0]), links=int(found[1]))
