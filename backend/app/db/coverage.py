"""What curricula are held here, counted by country and subject (plan M4 A4): of what is on the map (view
mapped_document) alone, so the same for every account.

A cell and the list behind it ask one condition, ``cell``: the table (``holdings``) counts what it lets
through, the page of documents (app/db/document_page.py) lists it. A document stands in the cell of each of
its countries and of each subject its curricula are for, and is counted once in a line and in all. Sector,
stage and school form are asked of one and the same curriculum. Subjects are told by the line of the map they
belong to (``group_of``), one without any under ``none``; a stage or a school form asked as ``none`` is that
nobody knows of any. An edition another took the place of is counted apart, and among the others where
``superseded`` asks for it.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Final

import psycopg
from psycopg.rows import dict_row

from app.db.map_rules import not_counted, older_rules
from app.domain.facets import NONE
from app.domain.grades import SCHOOL_SECTOR
from app.domain.subjects import SUBJECTS, group_of
from app.sources.register import EDUCATION_SECTORS

LINES: Final = tuple(dict.fromkeys(group_of(subject.key) for subject in SUBJECTS))  # the subjects told apart


@dataclass(frozen=True)
class Cell:
    """What a cell is asked by; None for what is not asked."""

    sector: str | None = None  # a notation, "school"
    region: str | None = None  # "DE-NW": of the document, else of its work
    subject: str | None = None  # one of LINES, or NONE
    stage: str | None = None  # of app/domain/grades.py, or NONE
    school_form: str | None = None  # of app/domain/school_forms.py, or NONE
    superseded: bool = False  # with the editions another took the place of

    def binds(self) -> dict[str, Any]:
        return {
            "cell_sector": self.sector, "cell_region": self.region, "cell_subject": self.subject,
            "cell_stage": self.stage, "cell_form": self.school_form, "cell_superseded": self.superseded,
            "sectors": EDUCATION_SECTORS, "subject_keys": [subject.key for subject in SUBJECTS],
            "subject_lines": [group_of(subject.key) for subject in SUBJECTS],
        }  # fmt: skip


# each place a document of the map has: its countries by its curricula, but for those the filters leave out
_PLACED = f"""
SELECT m.id, m.superseded, place.region, coalesce(line.subject, f.subject_key, '{NONE}') AS subject
FROM mapped_document m CROSS JOIN LATERAL unnest(m.regions) place (region)
    LEFT JOIN specification s ON s.document_id = m.id
    LEFT JOIN specification_facet f ON f.specification_id = s.id
    LEFT JOIN unnest(%(subject_keys)s::text[], %(subject_lines)s::text[]) line (key, subject)
        ON line.key = f.subject_key
WHERE (%(cell_sector)s::text IS NULL OR m.sector_iri IN (
        SELECT c.iri FROM vocab_concept c WHERE c.scheme_iri = %(sectors)s AND c.notation = %(cell_sector)s))
    AND (%(cell_stage)s::text IS NULL OR %(cell_stage)s = ANY (f.stages)
        OR %(cell_stage)s = '{NONE}' AND coalesce(cardinality(f.stages), 0) = 0)
    AND (%(cell_form)s::text IS NULL OR %(cell_form)s = ANY (f.school_forms)
        OR %(cell_form)s = '{NONE}' AND coalesce(cardinality(f.school_forms), 0) = 0)
"""  # noqa: S608 - fixed parts
_COUNTS = "(%(cell_superseded)s::boolean OR NOT placed.superseded)"  # whether one counts as held


def cell(document: str) -> str:
    """Whether the document of the id ``document`` counts in the cell ``Cell.binds`` says."""
    return f"""{document} IN (SELECT placed.id FROM ({_PLACED}) placed WHERE {_COUNTS}
        AND (%(cell_region)s::text IS NULL OR placed.region = %(cell_region)s)
        AND (%(cell_subject)s::text IS NULL OR placed.subject = %(cell_subject)s))"""  # noqa: S608 - fixed parts


# a line's own count has no country, that of the whole table no subject either
_HOLDINGS = f"""
WITH placed AS (SELECT id, superseded, region, CASE WHEN %(by_subject)s THEN subject END AS subject
    FROM ({_PLACED}) every)
SELECT subject, region, grouping(region) = 1 AS of_a_line, grouping(subject) = 1 AS of_all,
    count(DISTINCT id) FILTER (WHERE {_COUNTS}) AS here,
    count(DISTINCT id) FILTER (WHERE superseded) AS older
FROM placed GROUP BY GROUPING SETS ((subject, region), (subject), ())
"""  # noqa: S608 - fixed parts
# of the documents the cell ``open_…`` lets through, how many the one asked for does not: none of their
# curricula fits
_LEFT_OUT = f"""SELECT count(*) FROM mapped_document held
WHERE {cell("held.id").replace("%(cell_", "%(open_")}
    AND NOT {cell("held.id")}"""  # noqa: S608 - fixed parts


@dataclass(frozen=True)
class Count:
    here: int
    older: int


@dataclass(frozen=True)
class Holdings:
    """What the table counts; a cell or a line not named holds nothing."""

    cells: dict[tuple[str | None, str], Count]  # by subject and country; the subject None but of school
    lines: dict[str | None, Count]
    total: Count
    # that the filter leaves out though a curriculum of theirs fits but for its stage, or its school form,
    # which nobody knows; None where none is asked for
    without_stage: int | None
    without_school_form: int | None
    not_counted: int  # of the sector: something of them was never written
    older_rules: int
    as_of: datetime


async def holdings(connection: psycopg.AsyncConnection, asked: Cell, sector_iri: str) -> Holdings:
    """The table of the sector, by country and, of school, by subject. Asked in the caller's transaction,
    which is of one moment."""
    cells: dict[tuple[str | None, str], Count] = {}
    lines: dict[str | None, Count] = {}
    total = Count(0, 0)
    async with connection.cursor(row_factory=dict_row) as rows:
        await rows.execute(_HOLDINGS, asked.binds() | {"by_subject": sector_iri == SCHOOL_SECTOR})
        for row in await rows.fetchall():
            count = Count(row["here"], row["older"])
            if row["of_all"]:
                total = count
            elif row["of_a_line"]:
                lines[row["subject"]] = count
            else:
                cells[row["subject"], row["region"]] = count
        await rows.execute(
            f"SELECT now() AS as_of, count(*) FILTER (WHERE {not_counted('m')}) AS not_counted,"  # noqa: S608 - fixed parts
            f" count(*) FILTER (WHERE {older_rules('m')}) AS older_rules"
            " FROM mapped_document m WHERE m.sector_iri = %(sector)s",
            {"sector": sector_iri},
        )
        rules = await rows.fetchone()
    assert rules is not None  # noqa: S101 - a count is a row
    return Holdings(
        cells, lines, total,
        None if asked.stage is None else await _left_out(connection, asked, replace(asked, stage=NONE)),
        None
        if asked.school_form is None
        else await _left_out(connection, asked, replace(asked, school_form=NONE)),
        **rules,
    )  # fmt: skip


async def _left_out(connection: psycopg.AsyncConnection, asked: Cell, unknown: Cell) -> int:
    opened = {name.replace("cell_", "open_"): value for name, value in unknown.binds().items()}
    found = await (await connection.execute(_LEFT_OUT, asked.binds() | opened)).fetchone()
    return int(found[0]) if found else 0
