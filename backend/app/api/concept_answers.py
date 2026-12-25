"""How the API tells a concept, and its answers to what is refused of concepts and of a document's
interpretation (plan M3b F2; app/api/concepts.py, concept_decisions.py, interpretation_rows.py).

A concept is named by its label with its qualifier, which alone tells homonyms apart, and by how it stands:
``proposed`` or ``rejected`` in its document, ``confirmed`` for everybody, ``merged`` into another. Each
refusal has a code; its details name rows by their id and never by their words.
"""

from collections.abc import Collection, Mapping
from typing import Any
from uuid import UUID

import psycopg
from pydantic import BaseModel, Field

from app.api.edit_answers import refusal_of
from app.api.errors import ErrorBody, Refusal
from app.api.source_content import EDITORS
from app.core.auth import Principal
from app.db.concept_by_hand import LabelTaken
from app.db.concept_editing import BroaderRing, BroaderUnfit
from app.db.concept_merging import MergeBuiltUpon, MergeRing, MergeUnfit, NotMerged
from app.db.concept_review import ContentNotConfirmed, NoIriBase, NotOneGroup
from app.db.concept_standing import (
    ConceptDecided,
    ConceptExists,
    NoConcept,
    StaleConcept,
    Standing,
    State,
    standing,
)
from app.db.concepts import ConceptClass
from app.db.interpretation_review import HolderUnfit, LinkUnfit, NoLink, StaleInterpretation
from app.vocab.form_values import FieldError

# What a change of a concept, of a link or of a review may meet
REFUSED = (
    BroaderRing, BroaderUnfit, ConceptDecided, ConceptExists, ContentNotConfirmed, FieldError, HolderUnfit,
    LabelTaken, LinkUnfit, MergeBuiltUpon, MergeRing, MergeUnfit, NoConcept, NoIriBase, NoLink, NotMerged,
    NotOneGroup, StaleConcept, StaleInterpretation,
)  # fmt: skip
Responses = dict[int | str, dict[str, Any]]
STALE = "stale_revision (details.stale: each row that stands otherwise, its revision now, null once gone)"
DECIDED = "concept_decided (details.concept_id, details.state: how it stands already)"
NOT_EDITOR: Responses = {403: {"model": ErrorBody, "description": "not_editor: the editors alone decide"}}
NO_CONCEPT: Responses = {
    404: {"model": ErrorBody, "description": "no_concept: none, or a proposal the caller may not read"}
}


class ConceptBrief(BaseModel):
    """A concept as another row names it."""

    id: UUID
    concept_class: ConceptClass
    label: str
    language: str  # the label's
    qualifier: str  # tells homonyms apart; empty where there is none
    state: State


class SeenRow(BaseModel, extra="forbid"):
    """A row to change, at the revision it was read at."""

    id: UUID
    revision: int = Field(ge=1)


class RevisionOut(BaseModel):
    id: UUID
    revision: int  # after the change; a row that stood so already keeps its own


def one_revision_each[Row: SeenRow](rows: list[Row]) -> list[Row]:
    """The validator of rows to change: one named twice is named as it was seen once."""
    if len({(row.id, row.revision) for row in rows}) > len({row.id for row in rows}):
        raise ValueError("a row is named at two revisions")
    return rows


def brief(row: Standing) -> ConceptBrief:
    return ConceptBrief(
        id=row.id,
        concept_class=row.concept_class,
        label=row.label,
        language=row.language,
        qualifier=row.qualifier,
        state=row.state,
    )


async def briefs(connection: psycopg.AsyncConnection, ids: Collection[UUID]) -> dict[UUID, ConceptBrief]:
    return {each: brief(row) for each, row in (await standing(connection, ids)).items()}


async def refusal(
    connection: psycopg.AsyncConnection,
    who: Principal,
    error: Exception,
    kinds: Mapping[UUID, str] | None = None,
) -> Refusal:
    """The answer to a change refused by ``error``, one of REFUSED; ``kinds`` of the rows a review
    named, by their ids."""
    kinds = kinds or {}
    match error:
        case NoConcept():
            return no_concept()
        case NoLink():
            return Refusal(404, "no_link", "The link to replace is not there (any more).")
        case StaleConcept():
            return stale_rows({error.concept_id: error.current}, {}, "concept")
        case StaleInterpretation():
            return stale_rows(error.current, kinds, "concept_link")
        case ConceptDecided():
            details: dict[str, Any] = {"concept_id": str(error.concept_id), "state": error.state}
            return Refusal(409, "concept_decided", "The concept was decided on already.", details=details)
        case ConceptExists():
            return _exists(error)
        case ContentNotConfirmed():
            details = {"concept_id": str(error.concept_id)}
            return Refusal(
                409, "content_not_confirmed", "The competency's content goes first.", details=details
            )
        case NoIriBase():
            return Refusal(409, "no_iri_base", "The service names no IRI base for a concept (IRI_BASE).")
        case NotOneGroup():
            return Refusal(409, "not_one_group", "The proposals are of several concepts.")
        case MergeRing():
            return Refusal(409, "merge_ring", "The concept would be merged into itself.")
        case MergeUnfit():
            details = {"reason": error.reason}
            return Refusal(409, "merge_unfit", "The two concepts do not merge.", details=details)
        case NotMerged():
            return Refusal(409, "not_merged", "The concept is merged into none.")
        case MergeBuiltUpon():
            details = {"concepts": [str(each) for each in error.concepts]}
            return Refusal(409, "merge_built_upon", "Later merges rest on this one.", details=details)
        case BroaderRing():
            return Refusal(409, "broader_ring", "The concept would be broader than itself.")
        case BroaderUnfit():
            return Refusal(409, "broader_unfit", "A proposal lies under no other document's.")
        case HolderUnfit():
            return Refusal(409, "holder_unfit", "What the link is to be of is gone, rejected or outdated.")
        case LabelTaken():
            details = {"concepts": [str(each) for each in error.concepts]}
            return Refusal(409, "label_taken", "The label does not name one concept alone.", details=details)
        case LinkUnfit():
            details = {"reason": error.reason}
            return Refusal(409, "link_unfit", "The concept is not linked there.", details=details)
        case _:  # a field's
            return await refusal_of(connection, who, None, error)


def editors_only(who: Principal) -> None:
    if not who.roles & EDITORS:
        raise Refusal(403, "not_editor", "Only the editors decide on concepts.")


def no_concept() -> Refusal:
    return Refusal(404, "no_concept", "No such concept.")


def _exists(error: ConceptExists) -> Refusal:
    details = {"concept_id": str(error.concept_id)}
    match error.how:
        case "name":
            return Refusal(409, "concept_exists", "There is a concept of that name already.", details=details)
        case "competency":
            return Refusal(409, "competency_exists", "There is that competency already.", details=details)
        case "proposal":
            return Refusal(409, "proposal_exists", "The document has that proposal already.", details=details)
        case "merged":
            return Refusal(409, "name_taken", "Another concept is called so by now.", details=details)


def stale_rows(current: Mapping[UUID, int | None], kinds: Mapping[UUID, str], kind: str) -> Refusal:
    """The answer to a change of rows on revisions they stand no more at; ``kind`` of those not in
    ``kinds``."""
    stale = [{"kind": kinds.get(row, kind), "id": str(row), "current": now} for row, now in current.items()]
    return Refusal(
        409,
        "stale_revision",
        "Rows were changed meanwhile: see them as they stand.",
        details={"stale": stale},
    )
