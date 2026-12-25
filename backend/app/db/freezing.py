"""A document frozen (plan M1 9.6; Paket 9b H5, H6): it gets its IRIs and changes no more - the database's
triggers keep its rows as they are (migration freeze).

Under the tree's lock, in this order, each refused with its own reason and nothing changed: frozen already
(DocumentFrozen), beside its open job (JobOpen), its tree not all there (NotExtracted: X4 has not read every
package, and it is no draft copy), short of its work, the work's country or short title, its issuer or
edition, or one with nothing to name the IRI by (``incomplete``), no base to name it under (``no_iri_base``),
X5 not done on it (a draft copy runs none until its check job), owing it a check or an anchor X5 has not
checked (``check_owed``), checked again since the caller was shown it (``changed_since``: whoever changes a
document checks it again, and the run of X5 is another), violations among its findings the editors have not
accepted (``has_violations``). Then the work gets its IRI where it has none, the document its own - the work's
country, issuer, the work's short title, edition (app/domain/iris.py) - where it has none, its specifications,
variants, nodes and statements theirs, its rules theirs - numbered on past every number its revisions gave
(``document.serials``, and what they hold) - (app/domain/naming.py), its assessments and placements by the
document's counters (app/db/counted_names.py), and the map its rows of it (app/db/map_writing.py); an IRI
another work or document holds, committed before or while this one waited, refuses (``iri_taken``). The
document is frozen last: after that, the triggers refuse every change; the map's rows are none of its own. A
freeze shares the lock python -m app.db.name_frozen holds alone (``NAMING_LOCK``): what one revision names by
key, the other reads.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg import errors

from app.db.assessment_rows import name_assessments
from app.db.counted_names import given_under
from app.db.documents import DocumentError
from app.db.editing import CV, DocumentFrozen, JobOpen, NotExtracted
from app.db.map_writing import write_map
from app.db.nodes import lock_tree
from app.db.placement_rows import name_placements
from app.db.standing import standing_of
from app.domain.iris import document_iri, work_iri
from app.domain.naming import (
    GivenByKey,
    Named,
    NodeRow,
    RuleRow,
    SpecificationRow,
    StatementRow,
    VariantRow,
    name_rows,
)
from app.domain.standing import Standing, missing_of, state_of

_NODES = """
SELECT id, parent_id, position, code, code_assigned, iri, statement_serial FROM node WHERE document_id = %s
"""
_STATEMENTS = """
SELECT id, node_id, position, iri, review_status_iri = %s FROM statement WHERE document_id = %s
"""
# a node IRI a revision gave may come back under a node made anew: its statements count on past it
_SERVED = """
SELECT n.iri, max(n.statement_serial) FROM node n JOIN document d ON d.id = n.document_id
WHERE d.iri = %s AND n.iri IS NOT NULL GROUP BY n.iri
"""
_SPECIFICATIONS = "SELECT id, key, iri FROM specification WHERE document_id = %s"
_VARIANTS = """
SELECT v.id, v.specification_id, v.key, v.iri FROM variant v JOIN specification s ON s.id = v.specification_id
WHERE s.document_id = %s
"""
# what a key named in the revisions of the document, the latest revision's where two differ
_GIVEN_SPECIFICATIONS = """
SELECT DISTINCT ON (s.key) s.key, s.iri FROM specification s JOIN document d ON d.id = s.document_id
WHERE d.iri = %s AND s.iri IS NOT NULL ORDER BY s.key, d.revision DESC
"""
_GIVEN_VARIANTS = """
SELECT DISTINCT ON (s.key, v.key) s.key, v.key, v.iri FROM variant v
JOIN specification s ON s.id = v.specification_id JOIN document d ON d.id = s.document_id
WHERE d.iri = %s AND v.iri IS NOT NULL ORDER BY s.key, v.key, d.revision DESC
"""
# a document's rules in their order (plan M3a I), each with the IRI of the rule it corresponds to in the
# revision it copies or in a copy of it - the same place and time it was made, as a copy keeps them, whatever
# an editor changed of its values there: a rule made anew in the copy corresponds to none -; and the highest
# rule number given: by the document's counter and by the IRIs its revisions hold - a revision frozen before
# migration 0038 named its rules later
_RULES = """
SELECT f.id, f.iri, f.review_status_iri = %(rejected)s,
    (SELECT c.iri FROM frame_part c JOIN document cd ON cd.id = c.document_id
     WHERE (cd.id = d.copy_of OR cd.copy_of = d.id) AND c.part_kind = 'rules' AND c.iri IS NOT NULL
         AND c.position = f.position AND c.created_at = f.created_at
     ORDER BY cd.revision LIMIT 1)
FROM frame_part f JOIN document d ON d.id = f.document_id
WHERE f.document_id = %(document)s AND f.part_kind = 'rules'
ORDER BY f.position
"""
_RULE_SERIAL = """
SELECT greatest(
    (SELECT (serials ->> 'rule')::integer FROM document WHERE id = %(document)s),
    (SELECT max(substring(f.iri FROM '/rule-([0-9]+)$')::integer) FROM frame_part f
     JOIN document d ON d.id = f.document_id WHERE d.iri = %(iri)s),
    0)
"""


NAMING_LOCK = 0x6B6B_612D_6E61_6D65  # "curricarta-name": shared by each freeze, held alone by name_frozen

FreezeCode = Literal[
    "incomplete", "no_iri_base", "check_owed", "changed_since", "has_violations", "iri_taken"
]


class FreezeRefused(Exception):
    """The document is not frozen: ``code`` says why, ``details`` what of it."""

    def __init__(self, code: FreezeCode, message: str, details: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code: FreezeCode = code
        self.details = dict(details or {})


@dataclass(frozen=True)
class Frozen:
    iri: str  # the document's
    revision: int
    nodes: int  # named now
    statements: int
    specifications: int
    variants: int
    violations: int  # the editors accepted


async def freeze(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    base: str | None,
    *,
    accept_violations: bool,
    checked_run: UUID | None = None,
) -> Frozen:
    """Freeze the document under ``base`` (IRI_BASE) as above; DocumentError for none. ``checked_run``: the
    last check the caller was shown; None where they name none."""
    async with connection.transaction():
        await lock_tree(connection, document_id)
        await connection.execute("SELECT pg_advisory_xact_lock_shared(%s)", (NAMING_LOCK,))
        standing = await standing_of(connection, document_id)
        if standing is None:
            raise DocumentError(f"no document {document_id}")
        base = _held(standing, document_id, base, accept_violations=accept_violations, shown=checked_run)
        # what an IRI is made of is there: the document lacks nothing
        region, short_title = str(standing.region), str(standing.short_title)
        if standing.work_iri is None:
            work = work_iri(base, region, short_title)
            await _give(connection, "UPDATE work SET iri = %s WHERE id = %s", work, standing.work_id)
        iri = standing.iri
        if iri is None:
            iri = document_iri(base, region, str(standing.issuer), short_title, str(standing.edition))
        named = await name_document(connection, document_id, iri)
        await write_names(connection, named)
        for name, serial in named.document_serials.items():
            await connection.execute(
                "UPDATE document SET serials = jsonb_set(serials, %s, to_jsonb(%s::integer)) WHERE id = %s",
                ([name], serial, document_id),
            )
        await name_assessments(connection, document_id, iri)  # <document>/assessment-<n> (plan M3a J)
        await name_placements(connection, document_id, iri)  # <document>/placement-<n> (plan M3a K)
        frozen_now = "UPDATE document SET iri = %s, frozen_at = now(), updated_at = now() WHERE id = %s"
        await _give(connection, frozen_now, iri, document_id)
        await write_map(connection, document_id)
        counts = (len(named.nodes), len(named.statements), len(named.specifications), len(named.variants))
        return Frozen(iri, standing.revision, *counts, standing.violations)


def _held(
    standing: Standing, document_id: UUID, base: str | None, *, accept_violations: bool, shown: UUID | None
) -> str:
    """The base to name the document under, or the exception of what holds its freeze up. A missing base goes
    before a check that is owed: no check would lead to a freeze. Another check than the one ``shown`` goes
    before what that one found: nobody has accepted it."""
    state = state_of(standing)
    match state:
        case "frozen":
            raise DocumentFrozen(f"the document {document_id} is frozen")
        case "checking":
            assert standing.job is not None  # noqa: S101 - as the state says
            raise JobOpen(standing.job)
        case "unread":
            raise NotExtracted(f"X4 has not read every package of the document {document_id}")
        case "gaps":
            missing = list(missing_of(standing))
            raise FreezeRefused("incomplete", f"the document lacks {missing}", {"missing": missing})
    if base is None:
        raise FreezeRefused("no_iri_base", "the service names no IRI base (IRI_BASE)")
    details: dict[str, Any]
    if shown is not None and standing.checked_run != shown:
        details = {"checked_run": None if standing.checked_run is None else str(standing.checked_run)}
        raise FreezeRefused("changed_since", "it was checked again since it was shown", details)
    if state == "check_owed":
        details = {"unchecked": standing.unchecked}
        raise FreezeRefused("check_owed", "X5 owes the document a check", details)
    if state == "violations" and not accept_violations:
        details = {"violations": standing.violations}
        raise FreezeRefused("has_violations", "violations not accepted", details)
    return base


async def _give(connection: psycopg.AsyncConnection, query: str, iri: str, row: UUID | None) -> None:
    """Give the row ``iri`` by ``query``; an IRI another work or document holds - committed before, or
    while this one waited for the unique key - refuses, and the refusal takes back all the freeze wrote."""
    try:
        await connection.execute(query, (iri, row))
    except errors.UniqueViolation as taken:
        raise FreezeRefused("iri_taken", f"the IRI {iri} is another's", {"iri": iri}) from taken


async def name_document(connection: psycopg.AsyncConnection, document_id: UUID, iri: str) -> Named:
    """The IRIs the document's rows lack under its IRI ``iri``, past what its revisions gave; none written."""
    cursor = await connection.execute(_NODES, (document_id,))
    nodes = [NodeRow(*found) for found in await cursor.fetchall()]
    cursor = await connection.execute(_STATEMENTS, (CV + "rev_rejected", document_id))
    statements = [StatementRow(*found) for found in await cursor.fetchall()]
    cursor = await connection.execute(_SPECIFICATIONS, (document_id,))
    specifications = [SpecificationRow(*found) for found in await cursor.fetchall()]
    cursor = await connection.execute(_VARIANTS, (document_id,))
    variants = [VariantRow(*found) for found in await cursor.fetchall()]
    cursor = await connection.execute(_SERVED, (iri,))
    served: dict[str, int] = dict(await cursor.fetchall())
    cursor = await connection.execute(_GIVEN_SPECIFICATIONS, (iri,))
    given_specifications: dict[str, str] = dict(await cursor.fetchall())
    cursor = await connection.execute(_GIVEN_VARIANTS, (iri,))
    given_variants = {(specification, key): given for specification, key, given in await cursor.fetchall()}
    cursor = await connection.execute(_RULES, {"rejected": CV + "rev_rejected", "document": document_id})
    rules = [RuleRow(*found) for found in await cursor.fetchall()]
    cursor = await connection.execute(_RULE_SERIAL, {"document": document_id, "iri": iri})
    rule_serial = int((await cursor.fetchone() or (0,))[0])
    under = await given_under(connection, document_id, iri)
    return name_rows(
        iri, nodes, statements, served, specifications=specifications, variants=variants,
        given=GivenByKey(given_specifications, given_variants), rules=rules, rule_serial=rule_serial,
        under=under,
    )  # fmt: skip


async def write_names(connection: psycopg.AsyncConnection, named: Named) -> None:
    """Give the rows the IRIs ``named`` holds, and the nodes the statement numbers they grew to."""
    async with connection.cursor() as writing:
        for query, given in (
            ("UPDATE specification SET iri = %s WHERE id = %s", named.specifications),
            ("UPDATE variant SET iri = %s WHERE id = %s", named.variants),
            ("UPDATE node SET iri = %s WHERE id = %s", named.nodes),
            ("UPDATE node SET statement_serial = %s WHERE id = %s", named.serials),
            ("UPDATE statement SET iri = %s WHERE id = %s", named.statements),
            ("UPDATE frame_part SET iri = %s WHERE id = %s", named.rules),
        ):
            await writing.executemany(query, [(value, row) for row, value in given.items()])
