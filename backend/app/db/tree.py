"""A document's structure read back as a tree (plan M1 4.6, 9.2), by those who read its document, each told
what is theirs to know (app/db/access.py, ``SHOWN``: rows and wordings, asked in each query; how a row was
checked is told to who edits it alone): its nodes from its top, each with its statements and children in their
order, all in one snapshot - as the editor shows it, each node and statement with the fields of its
form and its anchors and values (app/db/value_rows.py), each node with its placements and their values
(app/db/placement_rows.py, plan M3a K) and the findings on it, its statements, its placements and the values
of all counted. Written by app/db/nodes.py."""

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.access import SHOWN
from app.db.findings import SEVERITIES
from app.db.placement_rows import placements_of
from app.db.source_queries import Reader
from app.db.value_rows import values_of
from app.domain.l1 import REVIEW_STATUSES, WORDING_FIELDS, Severity
from app.domain.l2 import HeldValues, Holder
from app.domain.placements import PlacementRow

# each query of a tree asks what its reader is told, all within one snapshot (read_tree)
_ASKED = f"WITH RECURSIVE {SHOWN} SELECT edits FROM asked"  # noqa: S608 - fixed parts
_NODES = f"""
WITH RECURSIVE {SHOWN}
SELECT n.id, n.parent_id, n.position, n.function_iri, n.node_type_iri, n.code, n.code_assigned,
    n.original_title, n.obligation_iri, n.origin_iri, n.review_status_iri, n.revision, n.iri
FROM node n CROSS JOIN asked a LEFT JOIN shown w ON w.id = n.id
WHERE n.document_id = %(document)s AND (a.edits OR w.id IS NOT NULL) ORDER BY n.position
"""  # noqa: S608 - fixed parts
_STATEMENTS = f"""
WITH RECURSIVE {SHOWN}
SELECT s.id, s.node_id, s.position, CASE WHEN a.whole THEN s.verbatim END AS verbatim,
    CASE WHEN a.whole THEN s.lead_in END AS lead_in, s.statement_kind_iri, s.subkind_iri, s.obligation_iri,
    CASE WHEN a.whole THEN s.details ELSE '{{}}' END AS details, s.origin_iri, s.review_status_iri,
    CASE WHEN a.whole THEN s.text_hash END AS text_hash, s.revision, s.iri, s.by_hand,
    array(
        SELECT t.addressee_iri FROM statement_addressee t WHERE t.statement_id = s.id ORDER BY 1
    ) AS addressees
FROM statement s CROSS JOIN asked a LEFT JOIN shown w ON w.id = s.id
WHERE s.document_id = %(document)s AND (a.edits OR w.id IS NOT NULL) ORDER BY s.position
"""  # noqa: S608 - fixed parts
# a node's and a statement's anchors, each with its blocks as the document orders them
_ANCHORS = f"""
WITH RECURSIVE {SHOWN}
SELECT f.id, f.node_id, f.statement_id, f.page_start, f.page_end, f.printed_page,
    CASE WHEN a.whole THEN f.quote END AS quote, f.match_kind_iri, f.match_score::float8 AS match_score,
    array(
        SELECT ab.block_id FROM anchor_block ab
        JOIN document_block b ON b.conversion_id = ab.conversion_id AND b.block_id = ab.block_id
        WHERE ab.anchor_id = f.id ORDER BY b.seq
    ) AS blocks
FROM anchor f CROSS JOIN asked a LEFT JOIN shown w ON w.id = coalesce(f.node_id, f.statement_id)
WHERE f.document_id = %(document)s AND (f.node_id IS NOT NULL OR f.statement_id IS NOT NULL)
    AND (a.edits OR w.id IS NOT NULL)
ORDER BY f.id
"""  # noqa: S608 - fixed parts
# the findings on a node, its statements, the anchors and the values of both - a workload's periods too
# (plan M3a F2) -, its placements and their values (plan M3a K), by node and severity: asked for who edits it
_FINDINGS = """
WITH owner (focus_id, node_id) AS (
    SELECT id, id FROM node WHERE document_id = %(document)s
    UNION ALL SELECT id, node_id FROM statement WHERE document_id = %(document)s
    UNION ALL SELECT a.id, coalesce(a.node_id, s.node_id) FROM anchor a
        LEFT JOIN statement s ON s.id = a.statement_id
        WHERE a.document_id = %(document)s AND (a.node_id IS NOT NULL OR a.statement_id IS NOT NULL)
    UNION ALL SELECT v.id, coalesce(v.node_id, s.node_id) FROM level_assignment v
        LEFT JOIN statement s ON s.id = v.statement_id
        WHERE v.document_id = %(document)s AND (v.node_id IS NOT NULL OR v.statement_id IS NOT NULL)
    UNION ALL SELECT id, node_id FROM workload WHERE document_id = %(document)s AND node_id IS NOT NULL
    UNION ALL SELECT t.id, coalesce(t.node_id, w.node_id) FROM time_span t
        LEFT JOIN workload w ON w.id = t.workload_id
        WHERE t.document_id = %(document)s AND coalesce(t.node_id, w.node_id) IS NOT NULL
    UNION ALL SELECT id, node_id FROM placement WHERE document_id = %(document)s
    UNION ALL SELECT w.id, p.node_id FROM workload w JOIN placement p ON p.id = w.placement_id
        WHERE w.document_id = %(document)s
    UNION ALL SELECT t.id, p.node_id FROM time_span t LEFT JOIN workload w ON w.id = t.workload_id
        JOIN placement p ON p.id = coalesce(t.placement_id, w.placement_id) WHERE t.document_id = %(document)s
)
SELECT o.node_id, f.severity, count(*)
FROM validation_finding f JOIN owner o ON o.focus_id = f.focus_id
WHERE f.document_id = %(document)s
GROUP BY o.node_id, f.severity
"""


@dataclass(frozen=True)
class TreeAnchor:
    """Where in the source a node's title or a statement stands: its pages, the page the document
    prints, the passage found, how it was matched, and its blocks in the document's order."""

    id: UUID
    page_start: int | None
    page_end: int | None
    printed_page: str | None
    quote: str | None
    match_kind_iri: str | None
    match_score: float | None
    blocks: tuple[str, ...]


@dataclass(frozen=True)
class TreeStatement:
    id: UUID
    position: int
    verbatim: str | None  # none where the reader is not told it, as its wording parts and its hash
    lead_in: str | None
    statement_kind_iri: str
    subkind_iri: str | None
    obligation_iri: str | None
    wording: Mapping[str, str]  # its wording parts (WORDING_FIELDS) it has, from its details
    origin_iri: str
    review_status_iri: str
    text_hash: str | None
    revision: int
    iri: str | None  # once its document was frozen
    by_hand: bool  # an editor's own from the first: taking it away deletes it, a run's is rejected
    addressees: tuple[str, ...]
    anchors: tuple[TreeAnchor, ...]
    values: HeldValues  # its levels


@dataclass(frozen=True)
class TreeNode:
    id: UUID
    position: int
    function_iri: str
    node_type_iri: str | None
    code: str | None
    code_assigned: bool
    original_title: str | None
    obligation_iri: str | None
    origin_iri: str
    review_status_iri: str
    revision: int
    iri: str | None  # once its document was frozen
    anchors: tuple[TreeAnchor, ...]
    values: HeldValues  # its levels, time spans and workloads
    placements: tuple[PlacementRow, ...]  # in their order (plan M3a K)
    # on the node, its anchors, its statements and their anchors, its placements - not its children's; none
    # told to who only reads the document
    findings: dict[Severity, int] | None
    statements: tuple[TreeStatement, ...]
    children: tuple["TreeNode", ...]


async def read_tree(
    connection: psycopg.AsyncConnection, reader: Reader, document_id: UUID
) -> tuple[TreeNode, ...] | None:
    """The document's nodes from its top, each with its statements and children in their order;
    None where ``reader`` does not read the document. Read in one snapshot, in a read-only
    transaction of its own; within the caller's, as that one reads (each query anew under read
    committed)."""
    if connection.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        return await _read_tree(connection, reader, document_id)
    async with connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return await _read_tree(connection, reader, document_id)


def walk(tree: Sequence[TreeNode]) -> Iterator[TreeNode]:
    """Each node of the tree, level by level."""
    level = list(tree)
    while level:
        yield from level
        level = [child for node in level for child in node.children]


def review_counts(tree: Sequence[TreeNode]) -> tuple[dict[str, int], dict[str, int]]:
    """The tree's nodes and its statements counted by review status - each status, none left out."""
    nodes, statements = dict.fromkeys(REVIEW_STATUSES, 0), dict.fromkeys(REVIEW_STATUSES, 0)
    for node in walk(tree):
        nodes[node.review_status_iri] += 1
        for said in node.statements:
            statements[said.review_status_iri] += 1
    return nodes, statements


async def _read_tree(
    connection: psycopg.AsyncConnection, reader: Reader, document_id: UUID
) -> tuple[TreeNode, ...] | None:
    params = reader.binds() | {"document": document_id}
    cursor = await connection.execute(_ASKED, params)
    if (asked := await cursor.fetchone()) is None:
        return None
    [edits] = asked
    async with connection.cursor(row_factory=dict_row) as rows:
        read = []
        for query in (_NODES, _STATEMENTS, _ANCHORS):
            await rows.execute(query, params)
            read.append(await rows.fetchall())
    nodes, statements, anchors = read
    found: defaultdict[UUID, dict[Severity, int]] = defaultdict(lambda: dict.fromkeys(SEVERITIES, 0))
    if edits:
        cursor = await connection.execute(_FINDINGS, params)
        for node_id, severity, count in await cursor.fetchall():
            found[node_id][severity] = count
    held = await values_of(connection, document_id, reader)
    placed: defaultdict[UUID, list[PlacementRow]] = defaultdict(list)
    for placement in await placements_of(connection, document_id, reader, values=held):
        placed[placement.node_id].append(placement)
    anchored: defaultdict[UUID, list[TreeAnchor]] = defaultdict(list)  # by the node or statement
    for row in anchors:
        node_id, statement_id = row.pop("node_id"), row.pop("statement_id")
        anchored[node_id or statement_id].append(TreeAnchor(**{**row, "blocks": tuple(row["blocks"])}))
    said: defaultdict[UUID, list[TreeStatement]] = defaultdict(list)
    for row in statements:
        node_id, details, addressees = row.pop("node_id"), row.pop("details"), row.pop("addressees")
        said[node_id].append(
            TreeStatement(
                **row,
                wording={name: details[name] for name in WORDING_FIELDS if name in details},
                addressees=tuple(addressees),
                anchors=tuple(anchored[row["id"]]),
                values=held.get(Holder("statement", row["id"]), HeldValues()),
            )
        )
    under: defaultdict[UUID | None, list[dict[str, Any]]] = defaultdict(list)
    for row in nodes:
        under[row["parent_id"]].append(row)

    def built(row: dict[str, Any]) -> TreeNode:
        fields = {name: value for name, value in row.items() if name != "parent_id"}
        return TreeNode(
            **fields,
            anchors=tuple(anchored[row["id"]]),
            values=held.get(Holder("node", row["id"]), HeldValues()),
            placements=tuple(placed[row["id"]]),
            findings=found[row["id"]] if edits else None,
            statements=tuple(said[row["id"]]),
            children=tuple(built(child) for child in under[row["id"]]),
        )

    return tuple(built(row) for row in under[None])
