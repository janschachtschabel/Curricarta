"""A work package written anew by X6 (plan M1 8b, Festlegung F4): in one transaction under the attempt's
lease, the tree's lock first (who changes a tree takes it first, plan M1 Paket 4) - then which of the
package's statements stand is read, and nothing changes them meanwhile.

The statements the model wrote and nobody has touched since (origin model, proposed, first revision) go with
their anchors; those the editors hold - changed, confirmed, rejected, written by hand, given values (a set
or a review of a statement's levels counts its revision, app/db/values.py, app/db/review.py), linked by a
rule, assessed by an assessment, or with a decomposition or a link to a concept a person decided on, which
count none (``UNTOUCHED``, app/pipeline/x6_units.py) - stay, and a statement of the new answer with the
wording of one of them is left out (konzept: a rejected statement is kept so that it is not proposed again),
as often as it is held. The new statements come after every position the package used, so none takes the
place a held statement points to; a statement points to content by that content's new position - by the held
one's where its wording is held and not rejected -, and to none the answer lost. A held statement that
pointed to content now written anew follows it, its revision as it was; a target with no successor is taken
from it, which a finding on it tells (``x6.target_lost``). The findings of reading the package's earlier
answers make way for this reading's, and the mark names the repair and counts it (app/db/units.py).

An answer that brings no statement to write for a package the model wrote statements to - none, none
read, or only the wordings that stay, which it was told not to bring - lost them rather than found none
(it was asked for all of them): nothing of it is written (``EmptyAnswer``).
"""

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.db.decompositions import HUMAN
from app.db.documents import Document
from app.db.findings import Finding, add_findings, drop_unit_findings
from app.db.nodes import append_statements, drop_statements, lock_tree, node_stands
from app.db.units import remark_unit
from app.domain.wording import text_hash
from app.jobs.outcome import PermanentError
from app.jobs.queue import Job, hold_lease
from app.pipeline.x4_read import UnitReading
from app.pipeline.x4_unit import PART, pointing
from app.pipeline.x6_units import UNTOUCHED, RepairUnit

_CV = "https://w3id.org/wlo/curriculum/vocab#"
_OF_PACKAGE = f"""
SELECT s.id, s.position, s.text_hash, {UNTOUCHED}, s.review_status_iri = %(rejected)s, s.statement_kind_iri
FROM statement s
WHERE s.document_id = %(document)s AND s.node_id = %(node)s AND s.position BETWEEN %(low)s AND %(high)s
ORDER BY s.position
"""  # noqa: S608 - fixed parts
_POINTING = """
SELECT id, details -> 'targetsContent' FROM statement
WHERE document_id = %s AND node_id = %s AND details ? 'targetsContent' ORDER BY position
"""
_POINT = """
UPDATE statement SET details = CASE WHEN %(targets)s::jsonb = '[]' THEN details - 'targetsContent'
    ELSE jsonb_set(details, '{targetsContent}', %(targets)s) END
WHERE id = %(id)s
"""
_LAST_POSITION = 2**31 - 1  # of a node X4 made for a package alone: all its positions are the package's


class EmptyAnswer(Exception):
    """The answer held no statement of a package that has statements nobody touched."""


@dataclass(frozen=True)
class Rewritten:
    statements: int  # the new ones written
    dropped: int  # the answer's left out: the editors hold their wording already
    targets_lost: int = 0  # taken from statements held: the content they pointed to did not come again


async def rewrite_unit(
    connection: psycopg.AsyncConnection,
    job: Job,
    document: Document,
    unit: RepairUnit,
    read: UnitReading,
    *,
    run_id: UUID,
) -> Rewritten:
    """Write the package anew as read; LeaseLost, EmptyAnswer, PermanentError ``node_gone`` where an editor
    took its node away while it waited for the tree (Paket 9 G6), or the database's error, and then
    nothing of it."""
    if unit.node_id is None:
        raise LookupError(f"package {unit.package.key} stands at no node")
    async with connection.transaction():
        await hold_lease(connection, job)
        await lock_tree(connection, document.id)
        if not await node_stands(connection, document.id, unit.node_id):  # an editor took it away
            raise PermanentError("node_gone", f"the node of the package {unit.package.key} is gone")
        high = unit.first + PART - 1 if unit.package.node_id is not None else _LAST_POSITION
        cursor = await connection.execute(
            _OF_PACKAGE,
            {
                "document": document.id, "node": unit.node_id, "low": unit.first, "high": high,
                "model": _CV + "orig_model", "proposed": _CV + "rev_proposed",
                "rejected": _CV + "rev_rejected", "human": HUMAN,
            },
        )  # fmt: skip
        found = await cursor.fetchall()  # mine: the model's, nobody's since
        untouched = [row_id for row_id, _, _, mine, _, _ in found if mine]
        held = Counter(hashed for _, _, hashed, mine, _, _ in found if not mine)
        hashes = [text_hash(item.draft.verbatim) for item in read.statements]
        kept = []  # of the answer: a wording held is left out as often as it is held
        for index, hashed in enumerate(hashes):
            if held[hashed]:
                held[hashed] -= 1
            else:
                kept.append(index)
        if untouched and not kept:
            raise EmptyAnswer(unit.package.key)
        standing: dict[str, int] = {}  # a held wording not rejected, at its first position
        for _, position, hashed, mine, rejected, _ in found:
            if not (mine or rejected):
                standing.setdefault(hashed, position)
        await drop_statements(connection, document.id, untouched)
        start = max((position for _, position, *_ in found), default=unit.first - 1) + 1
        place = {index: standing[hashed] for index, hashed in enumerate(hashes) if hashed in standing} | {
            index: start + at for at, index in enumerate(kept)
        }
        drafts = [
            pointing(
                read.statements[index].draft,
                [place[at] for at in read.statements[index].targets if at in place],
            )
            for index in kept
        ]
        await append_statements(
            connection, document.id, unit.node_id, drafts, first_position=start, run_id=run_id
        )
        # where each wording stands of each kind: written anew first, else held
        places: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
        for index in kept:
            places[hashes[index], read.statements[index].draft.kind].append(place[index])
        for _, position, hashed, mine, rejected, kind in found:
            if not (mine or rejected):
                places[hashed, kind].append(position)
        moved: dict[int, int | None] = {}  # by its position, where what was dropped stands now
        for _, position, hashed, mine, _, kind in found:
            if mine:
                now = places[hashed, kind]
                moved[position] = (now.pop(0) if len(now) > 1 else now[0]) if now else None
        lost = await _follow(connection, document.id, unit.node_id, moved)
        await drop_unit_findings(connection, document.id, unit.package.key, ("X4", "X6"))
        await add_findings(connection, document.id, run_id, [*read.findings, *lost])
        await remark_unit(
            connection,
            document.id,
            unit.package.key,
            run_id=run_id,
            statements=len(found) - len(untouched) + len(drafts),
            checked_absent=read.checked_absent,
        )
    targets_lost = sum(finding.details["lost"] for finding in lost)
    return Rewritten(len(drafts), len(read.statements) - len(kept), targets_lost)


async def _follow(
    connection: psycopg.AsyncConnection, document_id: UUID, node_id: UUID, moved: Mapping[int, int | None]
) -> list[Finding]:
    """Point the node's statements to where the content ``moved`` stands now - those that stayed: the new ones
    point past every position there was - and take out what stands nowhere, told by the findings. No revision
    counts: nobody changed the statement. A target that led nowhere before stays as it is."""
    cursor = await connection.execute(_POINTING, (document_id, node_id))
    lost = []
    for statement_id, targets in await cursor.fetchall():
        if moved.keys().isdisjoint(targets):
            continue
        now = [moved.get(target, target) for target in targets]
        left = list(dict.fromkeys(target for target in now if target is not None))
        await connection.execute(_POINT, {"id": statement_id, "targets": Jsonb(left)})
        if gone := now.count(None):
            message = "content the statement points to did not come again with the repair"
            details = {
                "lost": gone
            }  # no unit: the note outlasts the package's next repair, and asks for none
            lost.append(Finding("x6.target_lost", "info", statement_id, message, "targetsContent", details))
    return lost
