"""Who reads a document, who edits it, how much of its wording a reader is told, and which of its rows (plan
M4v A1, A2): each rule in one place, for every query of the first layer.

``DOCUMENT_EDITABLE`` is its owner's and the editors' (Redaktion, Admin): for each query that finds what is
to be changed, or what is work in progress. ``DOCUMENT_READABLE`` is every account's beside them once the
document is published (table publication): for what is read alone. Which of the two a query asks is to be seen
by its name; where it is in doubt, it is the first. ``CONTENT_EDITABLE`` is who edits it and may read its
entry's content besides (``content_open``): they alone are told all of it. An owner whose entry was closed to
them reads a published document as any other account does.

What others are told is decided in the query, so that what they are not told is not even fetched: a wording
where ``WORDING`` is full, a row where it is shown. Each content row (node, statement, rule, assessment,
placement, value) is shown until it is rejected (``content_shown``), with its status; none under a rejected
node, nor what refers to one that is not shown. Each row of the interpretation is shown once it is confirmed
(``interpretation_shown``). A query of a document's rows begins ``WITH RECURSIVE`` ``SHOWN`` and asks

    FROM ... CROSS JOIN asked a LEFT JOIN shown w ON w.id = <row> WHERE (a.edits OR w.id IS NOT NULL)
    SELECT CASE WHEN a.whole THEN <wording> END

- joined, not ``a.edits OR <row> IN (SELECT id FROM shown)``: what the planner takes the recursion to find
is too much for it to hash, and it would go through all of it at each row (20,000 statements: 28 s for 0.1).

All are parts of a query that names the document ``d`` or binds it as ``document``, and binds
``Reader.binds()`` (app/db/source_queries.py).
"""

from typing import Final, Literal

# how much of a wording: all of it, to be quoted from, or that there is one
Level = Literal["full", "quote", "hidden"]
_REVIEW: Final = "https://w3id.org/wlo/curriculum/vocab#rev_"
DOCUMENT_EDITABLE = "(d.owner_id = %(me)s OR %(all)s)"
# IN, not EXISTS: the planner puts an EXISTS in a list at one look-up a document, dear enough for JIT
DOCUMENT_READABLE = f"({DOCUMENT_EDITABLE} OR d.id IN (SELECT p.document_id FROM publication p))"  # noqa: S608 - fixed parts


def content_of_no_account(alias: str) -> str:
    """Whether the content of the register entry ``alias``, its file and its conversion, is told to who has no
    part in it: only of one of no account, where THIRD_PARTY_MARKDOWN lets them in (``opened``), and only
    while its rights and THIRD_PARTY_VERBATIM (``verbatim``) allow its wording to be told whole - the file is
    all of it. Never NULL."""
    return (
        f"({alias}.owner_id IS NULL AND %(opened)s"
        f" AND wording_level({alias}.rights_status, %(verbatim)s) = 'full')"
    )


def content_open(alias: str) -> str:
    """Whether the reader may read the content of the register entry ``alias``: its owner, the editors, and
    who is told it without a part in it (``content_of_no_account``). Never NULL."""
    return f"(coalesce({alias}.owner_id = %(me)s, false) OR %(all)s OR {content_of_no_account(alias)})"


CONTENT_EDITABLE = f"""({DOCUMENT_EDITABLE}
    AND EXISTS (SELECT FROM source e WHERE e.id = d.source_id AND {content_open("e")}))"""
# the level the reader is told the wording at: whole to who may edit it, else as the rights of its entry allow
# now - the entry's, not the document's copy of them, which nothing changes after it was made
WORDING = f"""(CASE WHEN {CONTENT_EDITABLE} THEN 'full' ELSE (
    SELECT wording_level(r.rights_status, %(verbatim)s) FROM source r WHERE r.id = d.source_id) END)"""  # noqa: S608 - fixed parts


def content_shown(alias: str) -> str:
    """Whether others are shown the content row ``alias`` by its own review status: not once it is
    rejected."""
    return f"{alias}.review_status_iri <> '{_REVIEW}rejected'"


def interpretation_shown(alias: str) -> str:
    """Whether others are shown the interpretation's row ``alias`` by its own review status: once
    confirmed."""
    return f"{alias}.review_status_iri = '{_REVIEW}confirmed'"


def row_shown(alias: str, node: str = "node_id") -> str:
    """Whether others are shown the content row ``alias`` of a query over many documents, as ``SHOWN`` tells
    of one: a statement, or a node with ``node`` its own "id". Not once it, the node ``node`` names or one
    above that is rejected; the way up is gone only in a document that has a rejected node at all, which few
    have (index node_rejected). Whether they read the document is not asked here.

    A query that asks it of thousands of rows sets ``jit`` off for its transaction: the planner takes the way
    up to be dear, and compiling costs more than all of it (40,000 statements: 0.3 s for 0.07)."""
    return f"""({content_shown(alias)} AND (
    NOT EXISTS (SELECT FROM node any_rejected WHERE any_rejected.document_id = {alias}.document_id
        AND NOT {content_shown("any_rejected")})
    OR NOT EXISTS (
        WITH RECURSIVE way_up (parent_id, rejected) AS (
            SELECT own_node.parent_id, NOT {content_shown("own_node")}
            FROM node own_node WHERE own_node.id = {alias}.{node}
            UNION ALL
            SELECT node_above.parent_id, NOT {content_shown("node_above")}
            FROM way_up JOIN node node_above ON node_above.id = way_up.parent_id WHERE NOT way_up.rejected
        ) SELECT FROM way_up WHERE way_up.rejected
    )))"""  # noqa: S608 - fixed parts


# the nodes others are shown, from the top, with their depth from 1: under a rejected node none
SHOWN_NODES = f"""shown_node (id, depth) AS (
    SELECT n.id, 1 FROM node n
    WHERE n.document_id = %(document)s AND n.parent_id IS NULL AND {content_shown("n")}
    UNION ALL
    SELECT n.id, up.depth + 1 FROM shown_node up JOIN node n ON n.parent_id = up.id
    WHERE n.document_id = %(document)s AND {content_shown("n")}
)"""  # noqa: S608 - fixed parts
# ``asked``: no row where the reader does not read the document, else whether they edit it and are told its
# wording whole; ``shown``: the content rows others are shown, of every kind that others hang on or refer to -
# an id is one row's alone (table entity); the DISTINCT takes nothing away, it tells the planner so, which
# else expects ten rows for each and compiles the query (JIT) for a second. None where the reader edits the
# document: they are told every row, and none is reckoned (the condition stands before all of it) - so a query
# asks ``a.edits OR`` first
SHOWN = f"""asked (edits, whole) AS MATERIALIZED (
    SELECT {CONTENT_EDITABLE}, {WORDING} = 'full' FROM document d
    WHERE d.id = %(document)s AND {DOCUMENT_READABLE}
), {SHOWN_NODES}, shown_specification (id) AS (
    SELECT s.id FROM specification s WHERE s.document_id = %(document)s
), shown_assessment (id) AS (
    SELECT t.id FROM assessment t WHERE t.document_id = %(document)s AND {content_shown("t")}
        AND (t.specification_id IS NOT NULL OR t.node_id IN (SELECT id FROM shown_node))
    UNION ALL
    SELECT t.id FROM shown_assessment up JOIN assessment t ON t.parent_assessment_id = up.id
    WHERE t.document_id = %(document)s AND {content_shown("t")}
), shown_placement (id) AS (
    SELECT p.id FROM placement p WHERE p.document_id = %(document)s AND {content_shown("p")}
        AND p.node_id IN (SELECT id FROM shown_node)
        AND (p.in_node_id IS NULL OR p.in_node_id IN (SELECT id FROM shown_node))
), shown (id) AS (
    SELECT DISTINCT id FROM (SELECT id FROM shown_node UNION ALL SELECT id FROM shown_specification
    UNION ALL SELECT id FROM shown_assessment UNION ALL SELECT id FROM shown_placement
    UNION ALL SELECT v.id FROM variant v JOIN shown_specification s ON s.id = v.specification_id
    UNION ALL SELECT s.id FROM statement s JOIN shown_node n ON n.id = s.node_id
        WHERE s.document_id = %(document)s AND {content_shown("s")}
    UNION ALL SELECT f.id FROM frame_part f
        WHERE f.document_id = %(document)s AND f.part_kind = 'rules' AND {content_shown("f")}
    UNION ALL SELECT c.id FROM applicability_context c
        WHERE c.document_id = %(document)s AND {content_shown("c")}
    UNION ALL SELECT w.id FROM workload w WHERE w.document_id = %(document)s AND {content_shown("w")}
        AND coalesce(w.node_id, w.specification_id, w.placement_id) IN (
            SELECT id FROM shown_node UNION ALL SELECT id FROM shown_specification
            UNION ALL SELECT id FROM shown_placement
        )
    ) AS every (id) WHERE (SELECT NOT edits FROM asked)
)"""  # noqa: S608 - fixed parts
