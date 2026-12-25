"""A document of the first layer read for its Kern RDF (plan M1 8.3; app/exports/kern_rdf.py): the document -
with the count of violations among its findings, those the editors accepted once it is frozen (plan M3a C1),
the version of the graph its last check ran under (``checked_graph``) and where it came from -, the work it
is a version of and the file it was read off (plan M3a A1), its specifications - with what X1 read of
their applicability (plan M3a H1) - and their variants, its nodes and statements, the anchors of nodes and
statements with their blocks - rows as the tables hold them, each with the IRI it is named by once frozen
(app/exports/kern_naming.py) - and the values of its
holders (app/db/value_rows.py, plan M3a F1), the specifications' applicability contexts and the
document's assessments (app/db/assessment_rows.py, plan M3a J) and the nodes' placements
(app/db/placement_rows.py, plan M3a K), read in one snapshot; its rules with their
anchors as the graph states them (plan M3a I, app/db/rule_rows.py). A rejected statement is not read, nor
are its anchors and values; a rejected value is left out - a workload with its periods, a context with its
values -, and a rejected node's values follow their own status.

The rows are those its ``reader`` is told (app/db/access.py): all of them for the service - X5's check - and
for who edits the document. For others (``KernRows.for_others``, plan M4v A3) they are what the pages show
them: no rejected row and nothing under a rejected node, and of the rows left no column that no page tells
others, which are null here - how the document was read (its violations and the graph they were counted in,
what X1 read of the applicability, layout, cells, sections, places in a block, what was checked absent), its
file, the address of an entry somebody owns, an edition superseded that is not published, and what the pages
have no field for. Where the reader is not told the wording whole nothing is read (``told_whole``)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.access import SHOWN, content_shown
from app.db.assessment_rows import assessments_of
from app.db.documents import DocumentError
from app.db.placement_rows import placements_of
from app.db.rule_rows import Rule, rules_of
from app.db.source_queries import Reader
from app.db.value_rows import values_of
from app.domain.assessments import AssessmentRow
from app.domain.l1 import WORDING_FIELDS
from app.domain.l2 import Context, HeldValues, Level, TimeSpan, Values, Workload
from app.domain.placements import PlacementRow
from app.vocab.lookup import REGIONS

Row = dict[str, Any]
_SNAPSHOTS = ("repeatable read", "serializable")  # the isolation levels whose queries share one snapshot
_REJECTED = "https://w3id.org/wlo/curriculum/vocab#rev_rejected"

# whether the reader edits the document and is told its wording whole; no row where they do not read it
_ASKED = f"WITH RECURSIVE {SHOWN} SELECT edits, whole FROM asked"  # noqa: S608 - fixed parts
_DOCUMENT = f"""
WITH RECURSIVE {SHOWN}
SELECT d.id, d.iri, d.revision, d.frozen_at, d.title, d.issuer, d.edition, d.document_type_iri, d.sector_iri,
    CASE WHEN a.edits THEN d.legal_form_iri END AS legal_form_iri,
    CASE WHEN a.edits THEN d.binding_iri END AS binding_iri,
    CASE WHEN a.edits THEN d.lifecycle_iri END AS lifecycle_iri,
    CASE WHEN a.edits THEN d.valid_from END AS valid_from,
    CASE WHEN a.edits THEN d.valid_until END AS valid_until, CASE WHEN a.edits THEN d.issued END AS issued,
    -- the entry's as they are now, not the document's copy, which nothing changes
    (SELECT s.rights_status FROM source s WHERE s.id = d.source_id) AS rights_status,
    (SELECT s.iri FROM document s WHERE s.id = d.supersedes_id  -- frozen: it has one
         AND (a.edits OR s.id IN (SELECT p.document_id FROM publication p))) AS supersedes_iri,
    -- where it came from: its register entry's address, an import's MEM plan, attribution and licence
    (SELECT s.url FROM source s WHERE s.id = d.source_id AND (a.edits OR s.owner_id IS NULL)) AS source_url,
    CASE WHEN a.edits THEN d.mem_iri END AS mem_iri,
    CASE WHEN a.edits THEN d.mem_attribution END AS mem_attribution,
    CASE WHEN a.edits THEN d.mem_licence END AS mem_licence,
    -- the violations among its findings: those the editors accepted, once it is frozen (app/db/freezing.py)
    CASE WHEN a.edits THEN (
        SELECT count(*) FROM validation_finding f WHERE f.document_id = d.id AND f.severity = 'violation'
    ) END AS violations,
    -- the version of the graph its last check (X5) ran under (migration 0036): none where it recorded none
    CASE WHEN a.edits THEN (
        SELECT r.graph_version FROM extraction_run r
        WHERE r.document_id = d.id AND r.stage_iri = 'https://w3id.org/wlo/curriculum/vocab#stage_X5'
            AND r.outcome = 'done'
        ORDER BY r.started_at DESC LIMIT 1
    ) END AS checked_graph,
    ARRAY(SELECT iri FROM (
              SELECT DISTINCT ON (region) c.iri FROM unnest(d.regions) AS region JOIN vocab_concept c
                  ON c.scheme_iri = %(regions)s AND c.notation = region
              ORDER BY region, c.retired_in DESC NULLS FIRST  -- the active concept, else the last retired
          ) AS found ORDER BY iri) AS region_iris
FROM document d CROSS JOIN asked a WHERE d.id = %(document)s
"""  # noqa: S608 - fixed parts
_WORK = """
SELECT w.id, w.iri, w.title FROM work w JOIN document d ON d.work_id = w.id WHERE d.id = %(document)s
"""
# the file the document's conversion read, by its checksum; told to who edits the document
_FILE = f"""
WITH RECURSIVE {SHOWN}
SELECT f.id, encode(f.sha256, 'hex') AS sha256 FROM document d JOIN conversion c ON c.id = d.conversion_id
JOIN source_file f ON f.id = c.source_file_id CROSS JOIN asked a WHERE d.id = %(document)s AND a.edits
"""  # noqa: S608 - fixed parts
_SPECIFICATIONS = f"""
WITH RECURSIVE {SHOWN}
SELECT s.id, s.iri, s.spec_kind, s.title, s.field_text,
    CASE WHEN a.edits THEN s.applicability ELSE '{{}}' END AS applicability,
    -- whether the editors set contexts at all, rejected ones too: X1's reading stands no more (kern_scope)
    EXISTS (SELECT FROM applicability_context c WHERE c.specification_id = s.id) AS has_contexts
FROM specification s CROSS JOIN asked a WHERE s.document_id = %(document)s ORDER BY s.key
"""  # noqa: S608 - fixed parts
_VARIANTS = """
SELECT v.id, v.iri, v.specification_id, v.label, v.variant_kind_iri FROM variant v
JOIN specification s ON s.id = v.specification_id WHERE s.document_id = %(document)s ORDER BY v.key
"""
# A node lacks what every unit of it checked absent: one part of a node vouches for no other part
_NODES = f"""
WITH RECURSIVE {SHOWN}
SELECT n.id, n.iri, n.parent_id, n.position, n.function_iri, n.node_type_iri, n.code, n.code_assigned,
    n.original_title, n.title_language, n.obligation_iri,
    CASE WHEN a.edits THEN n.scope_share_iri END AS scope_share_iri,
    CASE WHEN a.edits THEN n.extraction_depth_iri END AS extraction_depth_iri,
    CASE WHEN a.edits THEN n.applies_to ELSE '{{}}' END AS applies_to, n.origin_iri, n.review_status_iri,
    CASE WHEN a.edits THEN ARRAY(
          SELECT point FROM extraction_unit u CROSS JOIN LATERAL unnest(u.checked_absent) AS point
          WHERE u.node_id = n.id GROUP BY point
          HAVING count(DISTINCT u.unit_key) = (SELECT count(*) FROM extraction_unit w WHERE w.node_id = n.id)
          ORDER BY point) ELSE '{{}}' END AS checked_absent
FROM node n CROSS JOIN asked a LEFT JOIN shown w ON w.id = n.id
WHERE n.document_id = %(document)s AND (a.edits OR w.id IS NOT NULL)
ORDER BY n.parent_id NULLS FIRST, n.position
"""  # noqa: S608 - fixed parts
# the details others are told are the wording parts the pages have a field for
_STATEMENTS = f"""
WITH RECURSIVE {SHOWN}
SELECT s.id, s.iri, s.node_id, s.position, s.verbatim, s.language, s.lead_in, s.statement_kind_iri,
    s.subkind_iri, s.obligation_iri, s.origin_iri, s.review_status_iri, s.text_hash,
    CASE WHEN a.edits THEN s.details ELSE (
        SELECT coalesce(jsonb_object_agg(p.key, p.value), '{{}}') FROM jsonb_each(s.details) p
        WHERE p.key = ANY(%(parts)s)
    ) END AS details, CASE WHEN a.edits THEN s.layout_markers ELSE '{{}}' END AS layout_markers,
    ARRAY(SELECT t.addressee_iri FROM statement_addressee t WHERE t.statement_id = s.id
          ORDER BY t.addressee_iri) AS addressees
FROM statement s CROSS JOIN asked a LEFT JOIN shown w ON w.id = s.id
WHERE s.document_id = %(document)s AND {content_shown("s")} AND (a.edits OR w.id IS NOT NULL)
ORDER BY s.node_id, s.position
"""  # noqa: S608 - fixed parts
# of a rule's anchor the pages tell others its pages and blocks alone
_ANCHORS = f"""
WITH RECURSIVE {SHOWN}
SELECT q.id, q.node_id, q.statement_id, q.frame_part_id, q.page_start, q.page_end,
    CASE WHEN a.edits OR q.frame_part_id IS NULL THEN q.printed_page END AS printed_page,
    CASE WHEN a.edits OR q.frame_part_id IS NULL THEN q.quote END AS quote,
    CASE WHEN a.edits OR q.frame_part_id IS NULL THEN q.match_kind_iri END AS match_kind_iri,
    CASE WHEN a.edits OR q.frame_part_id IS NULL THEN q.match_score END AS match_score,
    CASE WHEN a.edits THEN q.char_start END AS char_start, CASE WHEN a.edits THEN q.char_end END AS char_end,
    CASE WHEN a.edits THEN q.table_cell END AS table_cell,
    CASE WHEN a.edits THEN q.section_path END AS section_path,
    ARRAY(SELECT ab.block_id FROM anchor_block ab WHERE ab.anchor_id = q.id) AS blocks
FROM anchor q CROSS JOIN asked a
    LEFT JOIN shown w ON w.id = coalesce(q.node_id, q.statement_id, q.frame_part_id)
WHERE q.document_id = %(document)s AND (a.edits OR w.id IS NOT NULL)
    AND (q.node_id IS NOT NULL OR q.statement_id IS NOT NULL
        OR EXISTS (SELECT FROM frame_part f WHERE f.id = q.frame_part_id AND f.part_kind = 'rules'
                   AND {content_shown("f")}))
    AND NOT EXISTS (SELECT FROM statement s WHERE s.id = q.statement_id AND NOT {content_shown("s")})
ORDER BY q.id
"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class KernRows:
    document: Row
    specifications: list[Row]
    variants: list[Row]
    nodes: list[Row]
    statements: list[Row]
    anchors: list[Row]  # of nodes, statements and rules
    work: Row | None  # the work it is a version of, where the editors set one
    file: Row | None  # the file it was read off; told to who edits the document
    values: Values = field(default_factory=dict)  # of its holders read, rejected ones left out
    rules: list[Rule] = field(default_factory=list)  # rejected ones left out (plan M3a I)
    assessments: list[AssessmentRow] = field(default_factory=list)  # each part after its parent (plan M3a J)
    placements: list[PlacementRow] = field(default_factory=list)  # by node, in its order (plan M3a K)
    for_others: bool = False  # what others are told of it, not what who edits it is


async def read_document(connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader) -> KernRows:
    """The document's rows for its Kern RDF as ``reader`` is told them, in one snapshot (``in_one_snapshot``).
    DocumentError where there is none they are told whole."""
    return await in_one_snapshot(connection, lambda reading: _read(reading, document_id, reader))


async def told_whole(connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader) -> bool:
    """Whether ``reader`` edits the document, so its files hold all of it for them. DocumentError where they
    do not read it, or are not told its wording whole: then no file is made for them."""
    cursor = await connection.execute(_ASKED, reader.binds() | {"document": document_id})
    if (asked := await cursor.fetchone()) is None:
        raise DocumentError(f"no document {document_id}")
    edits, whole = asked
    if not whole:
        raise DocumentError(f"the wording of the document {document_id} is not the reader's to be told")
    return bool(edits)


async def in_one_snapshot[T](
    connection: psycopg.AsyncConnection, read: Callable[[psycopg.AsyncConnection], Awaitable[T]]
) -> T:
    """``read`` in one snapshot: in a read-only transaction of its own, or within the caller's where that
    one keeps a snapshot (repeatable read, serializable) - RuntimeError where it does not, as a pool's
    connection after its first query."""
    if connection.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        cursor = await connection.execute("SELECT current_setting('transaction_isolation')")
        isolation = await cursor.fetchone()
        if isolation is None or isolation[0] not in _SNAPSHOTS:
            raise RuntimeError("the rows are read in one snapshot: in repeatable read, or idle")
        return await read(connection)
    async with connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return await read(connection)


async def _read(connection: psycopg.AsyncConnection, document_id: UUID, reader: Reader) -> KernRows:
    edits = await told_whole(connection, document_id, reader)
    params = reader.binds() | {"document": document_id, "regions": REGIONS, "parts": list(WORDING_FIELDS)}
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_DOCUMENT, params)
        document = await rows.fetchone()
        if document is None:
            raise DocumentError(f"no document {document_id}")
        read = []
        for query in (_SPECIFICATIONS, _VARIANTS, _NODES, _STATEMENTS, _ANCHORS):
            await rows.execute(query, params)
            read.append(await rows.fetchall())
        await rows.execute(_WORK, params)
        work = await rows.fetchone()
        await rows.execute(_FILE, params)
        file = await rows.fetchone()
    values = await values_of(connection, document_id, reader)  # within this snapshot
    rules = await rules_of(connection, document_id, reader, stated=True)
    # the values read once
    assessments = await assessments_of(connection, document_id, reader, values=values)
    placements = await placements_of(connection, document_id, reader, values=values)
    if file is None and edits:  # a document is of a conversion, a conversion of a file: both columns NOT NULL
        raise DocumentError(f"no file of document {document_id}")
    specifications, variants, nodes, statements, anchors = read
    kept = _kept(values, {row["id"] for row in statements})
    return KernRows(
        document,
        specifications,
        variants,
        nodes,
        statements,
        anchors,
        work,
        file,
        kept,
        rules,
        assessments,
        placements,
        for_others=not edits,
    )


def stated_assessments(rows: KernRows) -> list[AssessmentRow]:
    """The assessments the graph states: a rejected one is left out with its parts - each part comes after its
    parent -, as a rejected value is (plan M3a L)."""
    left_out: set[UUID] = set()
    stated = []
    for assessment in rows.assessments:
        if assessment.stated.review_status == _REJECTED or assessment.parent_id in left_out:
            left_out.add(assessment.id)
        else:
            stated.append(assessment)
    return stated


def stated_placements(rows: KernRows) -> list[PlacementRow]:
    """The placements the graph states: a rejected one is left out."""
    return [row for row in rows.placements if row.stated.review_status != _REJECTED]


def _kept(values: Values, statements: set[UUID]) -> Values:
    """The values the graph states: those of the holders read - a rejected statement's go with it -, each
    but a rejected one, a workload's periods and a context's values but the rejected ones."""

    def kept[T: (Level, TimeSpan, Workload, Context)](items: tuple[T, ...]) -> tuple[T, ...]:
        return tuple(item for item in items if item.stated.review_status != _REJECTED)

    return {
        holder: HeldValues(
            kept(held.levels),
            kept(held.time_spans),
            tuple(replace(workload, periods=kept(workload.periods)) for workload in kept(held.workloads)),
            tuple(
                replace(context, levels=kept(context.levels), time_spans=kept(context.time_spans))
                for context in kept(held.contexts)
            ),
        )
        for holder, held in values.items()
        if holder.kind != "statement" or holder.id in statements
    }
