"""What curricula are held here, by country and, of school, by subject (plan M4 A4): a table every account
reads alike (app/db/coverage.py), and the register's entries behind its word "known"
(app/db/register_known.py).

What stands behind a cell's number is ``GET /api/v1/documents/page?mapped=true`` with the cell's country and
subject and the table's filters: the same condition, so as many. An empty cell says that nothing lies here,
never that there is no such curriculum; ``register`` says that one is known, without a number, since an entry
is an address and no curriculum.
"""

import asyncio
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Query, Request
from pydantic import AfterValidator, BaseModel, Field

from app.api.deps import require_account
from app.api.documents import Notation
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.source_register import MAX_OFFSET
from app.core.auth import Principal
from app.db.coverage import LINES, Cell, Count, holdings
from app.db.register_known import Address, fits, known_addresses, known_cells, read_register
from app.domain.facets import NONE
from app.domain.grades import SCHOOL_SECTOR, STAGES
from app.domain.school_forms import SCHOOL_FORMS
from app.sources.register import EDUCATION_SECTORS, RegisterStatus
from app.vocab.lookup import by_notation

router = APIRouter(prefix="/api/v1", tags=["map"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]


def _of(offered: tuple[str, ...]) -> AfterValidator:
    """A key of our list, or "none"."""

    def known(value: str) -> str:
        if value not in (*offered, NONE):
            raise ValueError("a key of no list of ours")
        return value

    return AfterValidator(known)


SchoolStage = Annotated[str, _of(STAGES), Query(description='of facets.stages; "none": not known of any')]
SchoolForm = Annotated[
    str, _of(SCHOOL_FORMS), Query(description='of facets.school_forms; "none": not known of any')
]
SubjectLine = Annotated[
    str, _of(LINES), Query(description='a line of the table; "none": those without a subject')
]
UNKNOWN: dict[int | str, dict[str, object]] = {
    422: {"model": ErrorBody, "description": "unknown_sector; validation_failed: a key of no list of ours"}
}


class CoverageCell(BaseModel):
    region: str
    here: int  # how many curricula the list behind it shows
    older: int  # editions another took the place of; in ``here`` with ``superseded``
    # whether the register names one, no number
    registered: Literal["known", "none"] = Field(serialization_alias="register")


class CoverageLine(BaseModel):
    subject: str | None  # one for all its spellings and parts; "none": without one; null but of school
    here: int  # one of two countries once
    older: int
    cells: list[CoverageCell]  # one of no country named holds nothing, and the register knows of none


class CoverageOut(BaseModel):
    sector: str
    as_of: datetime
    total: int  # one of two lines once
    older: int
    lines: list[CoverageLine]  # one not named holds nothing, and the register knows of none
    without_subject: int | None  # one of whose curricula has none; null but of school
    # those the filter leaves out since nobody knows it of them, 0 where it asks for these; null where none
    # is set
    without_stage: int | None
    without_school_form: int | None
    not_counted: int  # of the sector, whatever the filters: something of them was never written
    older_rules: int  # those counted by the rules of an image before


class KnownPlan(BaseModel):
    """An address of the register: several entries of it are one."""

    id: UUID  # its entry
    title: str
    country: str
    url: str | None
    register_status: RegisterStatus
    subjects: list[str]  # the lines it stands in


class RegisterPage(BaseModel):
    entries: list[KnownPlan]
    total: int
    limit: int
    offset: int


@router.get(
    "/coverage", summary="How many curricula are held here, by country and subject", responses=UNKNOWN
)
async def read_coverage(
    request: Request,
    who: Account,
    sector: Annotated[Notation, Query(description="a notation of cv:EducationSectors")] = "school",
    stage: SchoolStage | None = None,
    school_form: SchoolForm | None = None,
    superseded: Annotated[
        bool, Query(description="count the editions another took the place of among the others")
    ] = False,
) -> CoverageOut:
    asked = Cell(sector=sector, stage=stage, school_form=school_form, superseded=superseded)
    async with request.app.state.pool.connection() as connection, connection.transaction():
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")  # one moment
        sector_iri = await _sector(connection, sector)
        held = await holdings(connection, asked, sector_iri)
        entries = await read_register(connection, sector_iri)
    # beside the loop, and with no connection held: the first time the rules read every title
    known = await asyncio.to_thread(lambda: known_cells(asked, known_addresses(entries)))
    nothing = Count(0, 0)
    lines = []
    for subject in (None, *LINES, NONE):
        regions = sorted({region for line, region in (*held.cells, *known) if line == subject})
        if regions:
            whole = held.lines.get(subject, nothing)
            cells = [_cell(region, held.cells.get((subject, region), nothing), (subject, region) in known)
                     for region in regions]  # fmt: skip
            lines.append(CoverageLine(subject=subject, here=whole.here, older=whole.older, cells=cells))
    return CoverageOut(
        sector=sector, as_of=held.as_of, total=held.total.here, older=held.total.older, lines=lines,
        without_subject=held.lines.get(NONE, nothing).here if sector_iri == SCHOOL_SECTOR else None,
        without_stage=held.without_stage, without_school_form=held.without_school_form,
        not_counted=held.not_counted, older_rules=held.older_rules,
    )  # fmt: skip


@router.get(
    "/coverage/register",
    summary="The addresses behind a cell's word that the register knows a curriculum, each once",
    responses=UNKNOWN,
)
async def read_what_the_register_knows(
    request: Request,
    who: Account,
    sector: Annotated[Notation, Query(description="a notation of cv:EducationSectors")] = "school",
    region: Annotated[Notation | None, Query(description="DE-NW")] = None,
    subject: SubjectLine | None = None,
    stage: SchoolStage | None = None,
    school_form: SchoolForm | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> RegisterPage:
    asked = Cell(region=region, subject=subject, stage=stage, school_form=school_form)
    async with request.app.state.pool.connection() as connection:
        entries = await read_register(connection, await _sector(connection, sector))
    found = await asyncio.to_thread(
        lambda: [address for address in known_addresses(entries) if fits(asked, address)]
    )
    page = [_plan(address) for address in found[offset : offset + limit]]
    return RegisterPage(entries=page, total=len(found), limit=limit, offset=offset)


async def _sector(connection: psycopg.AsyncConnection, notation: str) -> str:
    if (found := await by_notation(connection, EDUCATION_SECTORS, notation)) is None:
        raise Refusal(422, "unknown_sector", "No such education sector.")
    return found.iri


def _cell(region: str, count: Count, known: bool) -> CoverageCell:
    return CoverageCell(
        region=region, here=count.here, older=count.older, registered="known" if known else "none"
    )


def _plan(address: Address) -> KnownPlan:
    subjects = sorted({fact.subject for fact in address.facts if fact.subject not in (None, NONE)})
    return KnownPlan(
        id=address.id, title=address.title, country=address.country, url=address.url,
        register_status=address.register_status, subjects=subjects,
    )  # fmt: skip
