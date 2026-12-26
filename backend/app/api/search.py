"""The search in the wording of curricula (plan M4 A5; app/db/wording_search.py), for every account: which
sections of the published curricula, and of the caller's own, hold all words of a term.

Where the rights of an entry do not let its wording be told, the titles of its sections alone are searched,
and a word that stands beneath is as one that stands nowhere. The answer tells in how many documents the
wording was searched, in how many the titles alone, and how many were not searched.

The term is what a person types: it comes in the body, so that no address and no access log holds it, and it
is in no log line, no error, no audit entry; what is counted for the limit is that the account searched. An
error of the database is told by its kind alone, since its message may quote what it was asked.
"""

from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.api.deps import require_account
from app.api.document_access import reader
from app.api.documents import Notation
from app.api.errors import AUTH_RESPONSES, ErrorBody, Refusal
from app.api.limits import within_limit
from app.api.source_register import MAX_OFFSET, SearchText
from app.core.auth import Principal
from app.db.search_bounds import SearchTooLong
from app.db.wording_search import (
    FoundDocument,
    OnlyStopWords,
    SearchFilters,
    SectionHit,
    State,
    search_wording,
)
from app.domain.grades import Stage
from app.domain.subjects import SUBJECT_KEYS

router = APIRouter(prefix="/api/v1", tags=["documents"], responses=AUTH_RESPONSES)
Account = Annotated[Principal, Depends(require_account)]
PER_MINUTE = 30  # searches of an account
MOST = 50  # documents of an answer


def _a_subject(key: str) -> str:
    if key not in SUBJECT_KEYS:
        raise ValueError("no subject of our list")
    return key


def _a_term(text: str) -> str:
    # after the signs that show nothing are gone (SearchText)
    if not (term := text.strip()):
        raise ValueError("nothing to search for")
    return term


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: Annotated[SearchText, AfterValidator(_a_term)]
    region: Notation | None = None  # DE-NW: a country of the document, or of its work where it names none
    sector: Notation | None = None  # a notation of cv:EducationSectors
    subject: Annotated[str, AfterValidator(_a_subject)] | None = None  # a key of our list of subjects
    stage: Stage | None = None  # with ``subject``: of the same curriculum
    mine: bool = False  # the caller's own alone
    limit: int = Field(default=20, ge=1, le=MOST)
    offset: int = Field(default=0, ge=0, le=MAX_OFFSET)


class TitlePieceOut(BaseModel):
    """A part of a section's title: text, never markup."""

    text: str
    hit: bool  # a word that was searched for


class ExcerptPieceOut(BaseModel):
    """A part of an excerpt of a section's wording: text, never markup."""

    text: str
    hit: bool


class SectionHitOut(BaseModel):
    node_id: UUID
    title: list[TitlePieceOut]  # empty where the document names none
    excerpt: list[ExcerptPieceOut]  # empty where the title alone holds the words, or is all that is told


class FoundDocumentOut(BaseModel):
    id: UUID
    title: str | None
    regions: list[str]
    sector: str | None
    issuer: str | None
    edition: str | None
    revision: int
    state: State  # "draft" and "frozen": the caller's own, which others do not see
    superseded: bool  # by a later edition that is published
    newer_revision: int | None  # of the caller's own: the last one published, where that is later than this
    wording_searched: bool  # false: the titles of its sections alone
    sections: int  # that hold every word
    first: list[SectionHitOut]  # three at most: those of which the title does, then as the document goes on


class SearchOut(BaseModel):
    documents: list[FoundDocumentOut]
    total_documents: int  # with a section found
    # what was searched, of all the caller may search and the filters leave
    searched_whole: int
    searched_titles: int
    not_searchable: int  # not yet: their words are written by the operators' command
    drafts_left_out: int  # of the caller's own: the ten changed last, up to an amount of text, are searched
    limit: int
    offset: int


@router.post(
    "/search",
    summary="Search the wording of the curricula the caller may read",
    responses={
        422: {
            "model": ErrorBody,
            "description": "validation_failed; only_stop_words: the term holds no word to search for",
        },
        429: {"model": ErrorBody, "description": f"too_many_searches: {PER_MINUTE} a minute"},
        503: {
            "model": ErrorBody,
            "description": "search_too_long: other words or a filter leave less to read; service_unavailable",
        },
    },
)
async def search(request: Request, who: Account, body: SearchIn) -> SearchOut:
    settings, filters = (
        request.app.state.settings,
        SearchFilters(
            sector=body.sector, region=body.region, subject=body.subject, stage=body.stage, mine=body.mine
        ),
    )
    assert who.account_id is not None  # noqa: S101 - require_account let no visitor in
    async with request.app.state.pool.connection() as connection:
        # counted and committed first: the search is a transaction that reads one moment
        await within_limit(connection, who.account_id, "search", PER_MINUTE, "too_many_searches")
        try:
            page = await search_wording(
                connection, reader(who, settings), body.q, filters, limit=body.limit, offset=body.offset
            )
        except OnlyStopWords:
            raise Refusal(422, "only_stop_words", "The term holds no word to search for.") from None
        except SearchTooLong:
            raise Refusal(503, "search_too_long", "The search took too long; ask for less.") from None
        except psycopg.OperationalError:
            raise  # the database is away: no word of a term in it
        except psycopg.Error as error:
            raise RuntimeError(f"the search failed: {type(error).__name__} {error.sqlstate}") from None
    return SearchOut(
        documents=[_document(found) for found in page.documents], total_documents=page.total,
        searched_whole=page.searched_whole, searched_titles=page.searched_titles,
        not_searchable=page.not_searchable, drafts_left_out=page.drafts_left_out,
        limit=body.limit, offset=body.offset,
    )  # fmt: skip


def _document(found: FoundDocument) -> FoundDocumentOut:
    return FoundDocumentOut(
        id=found.id, title=found.title, regions=found.regions, sector=found.sector, issuer=found.issuer,
        edition=found.edition, revision=found.revision, state=found.state, superseded=found.superseded,
        newer_revision=found.newer_revision,
        wording_searched=found.whole, sections=found.sections, first=[_section(hit) for hit in found.first],
    )  # fmt: skip


def _section(hit: SectionHit) -> SectionHitOut:
    return SectionHitOut(
        node_id=hit.node_id,
        title=[TitlePieceOut(text=piece.text, hit=piece.hit) for piece in hit.title or ()],
        excerpt=[ExcerptPieceOut(text=piece.text, hit=piece.hit) for piece in hit.excerpt or ()],
    )
