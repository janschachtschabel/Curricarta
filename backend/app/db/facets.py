"""What each curriculum of a document is counted by on the map (plan M4 A1; table specification_facet): its
subject, grades, stages and school forms, by the rules of app/domain/facets.py of what the store holds of it.

``reckoned`` tells them as they are now, of a draft as its freeze would write them: a fact set by hand stays,
every other is told anew. ``write_facets`` stores just that, with the state of the rules; ``set_facets`` sets
facts by hand, or gives them back to the rules. A row's ``revision`` counts its changes: written as it was, it
stays. Both write under the tree's lock, which the caller holds. Neither notes the document as edited: these
are no part of it, and X5 checks nothing of them.

The words of a specification are read here whatever the rights of its entry: what is told of them is a value
of our own lists, no quotation (plan M4, V5).

Of the second layer a value counts once it is confirmed: the grade levels at the specification and at its
confirmed applicability contexts, a span with both its ends that says "during" or nothing; one that is an end
("until grade 10") leaves the grades open, whatever the words and the register say. Where the editors set
contexts, what X1 read of the applicability stands back, as in the Kern graph (app/exports/kern_scope.py). The
register speaks of a document as a whole: it is asked where the document stands for one specification alone,
of all the seed's entries at the address or with the file of the document's own.

What is reckoned of a frozen document and what is stored of it, which the map counts, may differ: after a new
seed, a confirmed value or new rules, until its row is written again.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Final, Literal
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.db.countries import countries_of
from app.db.editing import CV, StaleRevision
from app.domain.facets import NONE, Facets, Hand, Known, RegisterRow, facets_of
from app.domain.grades import FIRST, LAST, Grades
from app.domain.map_rules import MAP_RULES

_BINDS: Final = {
    "confirmed": CV + "rev_confirmed",
    "grade_level": CV + "time_gradeLevel",
    "during": CV + "trel_during",
}
_SPECIFICATIONS = f"""
SELECT s.document_id, s.id, s.title, s.field_text, s.applicability, d.sector_iri,
    ({countries_of("d", "w")})[1] AS region,
    EXISTS (SELECT FROM applicability_context c WHERE c.specification_id = s.id) AS has_contexts,
    array(SELECT c.sector_iri FROM applicability_context c WHERE c.specification_id = s.id
        AND c.review_status_iri = %(confirmed)s AND c.sector_iri IS NOT NULL) AS sectors,
    array(SELECT c.institution_text FROM applicability_context c WHERE c.specification_id = s.id
        AND c.review_status_iri = %(confirmed)s AND c.institution_text IS NOT NULL) AS institutions,
    (SELECT coalesce(jsonb_agg(jsonb_build_array(t.span_from, t.span_to,
            coalesce(t.time_relation_iri, %(during)s) = %(during)s)), '[]')
        FROM time_span t LEFT JOIN applicability_context c ON c.id = t.applicability_context_id
        WHERE t.document_id = s.document_id AND coalesce(t.specification_id, c.specification_id) = s.id
            AND t.review_status_iri = %(confirmed)s AND t.time_kind_iri = %(grade_level)s
            AND (c.id IS NULL OR c.review_status_iri = %(confirmed)s)) AS spans,
    f.revision, f.subject_key, f.grade_from, f.grade_to, f.stages, f.school_forms,
    f.subject_basis, f.grades_basis, f.stages_basis, f.forms_basis
FROM specification s JOIN document d ON d.id = s.document_id LEFT JOIN work w ON w.id = d.work_id
    LEFT JOIN specification_facet f ON f.specification_id = s.id
WHERE s.document_id = ANY(%(documents)s) ORDER BY s.document_id, s.key
"""  # noqa: S608 - fixed parts
_REGISTER = """
SELECT d.id AS document_id, e.subject_key, e.grade_from, e.grade_to, e.school_form
FROM document d JOIN source own ON own.id = d.source_id JOIN source_seed told ON told.source_id = own.id
    JOIN source o ON o.id = own.id OR o.url = own.url OR o.file_id = own.file_id
    JOIN source_seed e ON e.source_id = o.id
WHERE d.id = ANY(%(documents)s)
"""
# what a row says beside the state of its rules: a change of it is a new revision
_SAYS = (
    "subject_key, grade_from, grade_to, stages, school_forms, subject_basis, grades_basis, stages_basis,"
    " forms_basis, disagrees"
)
_OLD, _NEW = (", ".join(f"{row}.{name.strip()}" for name in _SAYS.split(",")) for row in ("f", "excluded"))
_WRITE = f"""
INSERT INTO specification_facet AS f (specification_id, document_id, rule_version, {_SAYS})
VALUES (%(id)s, %(document)s, %(rules)s, %(subject)s, %(first)s, %(last)s, %(stages)s, %(forms)s,
    %(subject_basis)s, %(grades_basis)s, %(stages_basis)s, %(forms_basis)s, %(disagrees)s)
ON CONFLICT (specification_id) DO UPDATE SET rule_version = excluded.rule_version, ({_SAYS}) = ROW({_NEW}),
    revision = f.revision + CASE WHEN ({_OLD}) IS DISTINCT FROM ({_NEW}) THEN 1 ELSE 0 END
"""  # noqa: S608 - fixed parts

# the editors' list asks for the same of thousands of drafts every few seconds: what the rules tell follows
# from what they are asked alone. A list of more curricula than the cache has places, read in one order, would
# never meet one: over 4,096 of them short of a work, make it larger with them (1.2 s for 5,000 told anew)
_facets_of = lru_cache(maxsize=4096)(facets_of)


@dataclass(frozen=True)
class Facet:
    specification_id: UUID
    facets: Facets
    revision: int | None  # of its row; None without one
    hand: Hand  # what of it was set by hand
    known: Known  # what the rules read


async def reckoned(connection: psycopg.AsyncConnection, document_id: UUID) -> list[Facet]:
    """What each of the document's specifications is told to be now, by key."""
    return facets_told(await read_together(connection, [document_id]))[document_id]


@dataclass(frozen=True)
class Read:
    """What the rules are asked with, by the document: rows of the store, nothing reckoned yet."""

    specifications: dict[UUID, list[dict[str, Any]]]
    register: dict[UUID, list[RegisterRow]]


async def read_together(connection: psycopg.AsyncConnection, document_ids: Collection[UUID]) -> Read:
    """What ``facets_told`` reckons of: apart, so that no connection waits for the rules over many."""
    found: dict[UUID, list[dict[str, Any]]] = {document_id: [] for document_id in document_ids}
    register: dict[UUID, list[RegisterRow]] = {document_id: [] for document_id in document_ids}
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_SPECIFICATIONS, _BINDS | {"documents": list(found)})
        for row in await rows.fetchall():
            found[row["document_id"]].append(row)
        alone = [document_id for document_id, told in found.items() if len(told) == 1]
        if alone:
            await rows.execute(_REGISTER, {"documents": alone})
            for row in await rows.fetchall():
                register[row.pop("document_id")].append(RegisterRow(**row))
    return Read(found, register)


def facets_told(read: Read) -> dict[UUID, list[Facet]]:
    """``reckoned`` of each of the documents read."""
    return {
        document_id: [_facet(row, tuple(read.register[document_id])) for row in rows]
        for document_id, rows in read.specifications.items()
    }


async def counted_by(connection: psycopg.AsyncConnection, document_id: UUID) -> list[Facet]:
    """What the map counts each of a frozen document's specifications by: its row, which ``reckoned`` may tell
    otherwise by now; as reckoned where nobody wrote one."""
    async with connection.cursor(row_factory=dict_row) as cursor:
        await cursor.execute(
            f"SELECT specification_id, {_SAYS} FROM specification_facet WHERE document_id = %s",  # noqa: S608 - fixed parts
            (document_id,),
        )
        rows = {row["specification_id"]: _as_written(row) for row in await cursor.fetchall()}
    return [
        replace(facet, facets=rows.get(facet.specification_id, facet.facets))
        for facet in await reckoned(connection, document_id)
    ]


def _as_written(row: Mapping[str, Any]) -> Facets:
    return Facets(
        subject=row["subject_key"],
        grades=None if row["grade_from"] is None else (row["grade_from"], row["grade_to"]),
        stages=tuple(row["stages"]), school_forms=tuple(row["school_forms"]),
        subject_basis=row["subject_basis"], grades_basis=row["grades_basis"],
        stages_basis=row["stages_basis"], forms_basis=row["forms_basis"], disagrees=tuple(row["disagrees"]),
    )  # fmt: skip


async def write_facets(connection: psycopg.AsyncConnection, document_id: UUID) -> None:
    """Store what ``reckoned`` tells."""
    for facet in await reckoned(connection, document_id):
        await _write(connection, document_id, facet)


async def set_facets(
    connection: psycopg.AsyncConnection,
    document_id: UUID,
    specification_id: UUID,
    revision: int | None,
    given: Mapping[str, Any],
) -> tuple[Facet, bool] | None:
    """Set the facts ``given`` - ``Hand``'s: None gives one back to the rules, ``NONE`` says there is none -
    of the document's specification, read at ``revision`` (None: without a row): the facet after, and whether
    that changed what is set by hand; None where the document has no such specification. StaleRevision where
    the row stands at another, and then nothing is changed."""
    facet = await _one(connection, document_id, specification_id)
    if facet is None:
        return None
    if facet.revision != revision:
        raise StaleRevision(facet.revision or 0)
    hand = replace(facet.hand, **given)
    if hand == facet.hand:
        return facet, False
    await _write(connection, document_id, replace(facet, facets=facets_of(facet.known, hand)))
    after = await _one(connection, document_id, specification_id)
    assert after is not None  # noqa: S101 - its row was written now
    return after, True


async def _one(
    connection: psycopg.AsyncConnection, document_id: UUID, specification_id: UUID
) -> Facet | None:
    found = await reckoned(connection, document_id)
    return next((facet for facet in found if facet.specification_id == specification_id), None)


async def _write(connection: psycopg.AsyncConnection, document_id: UUID, facet: Facet) -> None:
    told = facet.facets
    first, last = told.grades or (None, None)
    await connection.execute(
        _WRITE,
        {
            "id": facet.specification_id, "document": document_id, "rules": MAP_RULES,
            "subject": told.subject, "first": first, "last": last, "stages": list(told.stages),
            "forms": list(told.school_forms), "subject_basis": told.subject_basis,
            "grades_basis": told.grades_basis, "stages_basis": told.stages_basis,
            "forms_basis": told.forms_basis, "disagrees": list(told.disagrees),
        },
    )  # fmt: skip


def _facet(row: Mapping[str, Any], register: tuple[RegisterRow, ...]) -> Facet:
    spans = _spans(row["spans"])
    read: Mapping[str, Any] = {} if row["has_contexts"] else row["applicability"]
    known = Known(
        sector=row["sector_iri"], region=row["region"], field_text=row["field_text"], title=row["title"],
        time_text=read.get("timeText"), institution_text=read.get("institutionText"),
        read_sector=read.get("sector"), sectors=tuple(row["sectors"]), grade_spans=spans or (),
        open_grades=spans is None, institutions=tuple(row["institutions"]), register=register,
    )  # fmt: skip
    hand = Hand(
        subject=(row["subject_key"] or NONE) if row["subject_basis"] == "human" else None,
        grades=_grades_by_hand(row) if row["grades_basis"] == "human" else None,
        stages=tuple(row["stages"]) if row["stages_basis"] == "human" else None,
        school_forms=tuple(row["school_forms"]) if row["forms_basis"] == "human" else None,
    )
    return Facet(row["id"], _facets_of(known, hand), row["revision"], hand, known)


def _grades_by_hand(row: Mapping[str, Any]) -> Grades | Literal["none"]:
    return NONE if row["grade_from"] is None else (row["grade_from"], row["grade_to"])


def _spans(confirmed: list[list[Any]]) -> tuple[Grades, ...] | None:
    """The confirmed grade levels as spans; None where one of them is no span of grades."""
    spans = []
    for first, last, during in confirmed:
        if not during or first is None or last is None or not (first == int(first) and last == int(last)):
            return None
        if not FIRST <= first <= last <= LAST:
            return None
        spans.append((int(first), int(last)))
    return tuple(spans)
