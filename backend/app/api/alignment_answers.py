"""How the API tells an alignment of a concept to authority data, what Wikipedia says of the item it leads to
(plan M3d B3), and its answers to what is refused of one (plan M3c D2; app/api/alignments.py,
alignment_decisions.py, concepts.py).

Each refusal has a code of its own; its details name rows by their ids and never by their words.
"""

from collections.abc import Collection, Iterable
from datetime import date
from typing import Final
from uuid import UUID

import psycopg
from pydantic import BaseModel

from app.api.concept_answers import refusal, stale_rows
from app.api.errors import Refusal
from app.core.auth import Principal
from app.db.alignment_cases import NoCase, ProposalWaiting
from app.db.alignment_proposals import ReviewItem
from app.db.alignment_review import ExactMatchExists, NoAlignment, StaleAlignment, UnknownTarget
from app.db.alignments import AlignmentRow
from app.db.concept_standing import ConceptDecided, NoConcept, StaleConcept
from app.db.introductions import introductions_of
from app.domain.alignment import System, item_id
from app.domain.interpretation import ConfidenceLevel, confidence_level
from app.domain.introductions import article_address
from app.vocab.form_values import FieldError

# What a decision on an alignment may meet
REFUSED = (
    ConceptDecided, ExactMatchExists, FieldError, NoAlignment, NoCase, NoConcept, ProposalWaiting,
    StaleAlignment, StaleConcept, UnknownTarget,
)  # fmt: skip
EXACT_MATCH = (
    "exact_match_exists (details.alignment_id: the concept is the same as another entry by that one, "
    "details.concept_id: where it is read)"
)
_LICENSE: Final = "CC BY-SA 4.0"  # of Wikipedia's texts, and where its terms stand
_LICENSE_URL: Final = "https://creativecommons.org/licenses/by-sa/4.0/deed.de"
NOT_CONFIRMED = "concept_not_confirmed (details.concept_id, details.state: proposed, rejected or merged)"


class TargetOut(BaseModel):
    """The entry as it was called in the release the alignment was made from."""

    iri: str
    label: str
    version: str


class IntroductionOut(BaseModel):
    """What the German Wikipedia's article about an item says first. It is cited: in no answer the text stands
    without its article, the day of the dump it was taken from and its licence, and never as a description,
    which is what the entry's own source says.

    ``text`` is not the article's as it stands: it is shortened, and remains of templates and empty brackets
    are taken out. Where it ends with a whole sentence nothing in it shows that; whoever passes it on
    says so."""

    title: str
    text: str
    url: str
    released_on: date
    license: str
    license_url: str


class AlignmentOut(BaseModel):
    id: UUID
    revision: int
    system: System
    target: TargetOut
    relation: str
    origin: str
    confidence: ConfidenceLevel | None  # none of a person's choice
    review_status: str


def alignment_out(row: AlignmentRow) -> AlignmentOut:
    return AlignmentOut(
        id=row.id,
        revision=row.revision,
        system=row.system,
        target=TargetOut(iri=row.target_iri, label=row.target_label, version=row.target_version),
        relation=row.relation,
        origin=row.origin,
        confidence=confidence_level(row.confidence),
        review_status=row.review_status,
    )


def alignment_of(item: ReviewItem) -> AlignmentOut | None:
    """The alignment there is to decide on; None of a case left open."""
    if item.alignment_id is None:
        return None
    told = vars(item) | {"id": item.alignment_id, "confidence": confidence_level(item.confidence)}
    return AlignmentOut.model_validate(told, from_attributes=True)


async def introductions_told(
    connection: psycopg.AsyncConnection, items: Collection[str]
) -> dict[str, IntroductionOut]:
    """What the articles about these items say, by QID; an item without one is left out."""
    return {
        item: IntroductionOut(
            title=found.title,
            text=found.text,
            url=article_address(found.title),
            released_on=found.released_on,
            license=_LICENSE,
            license_url=_LICENSE_URL,
        )
        for item, found in (await introductions_of(connection, items)).items()
    }


async def introductions_to(
    connection: psycopg.AsyncConnection, alignments: Iterable[AlignmentOut]
) -> dict[UUID, IntroductionOut]:
    """What is said of the items these alignments lead to, by the alignment's id. It tells what they tell: so
    those alone go in that the caller may see."""
    items = {each.id: item for each in alignments if (item := item_id(each.target.iri)) is not None}
    told = await introductions_told(connection, set(items.values()))
    return {of: told[item] for of, item in items.items() if item in told}


async def alignment_refusal(connection: psycopg.AsyncConnection, who: Principal, error: Exception) -> Refusal:
    """The answer to a decision refused by ``error``, one of REFUSED."""
    match error:
        case NoAlignment():
            return Refusal(404, "no_alignment", "There is no such alignment (any more).")
        case StaleAlignment():
            return stale_rows({error.alignment_id: error.current}, {}, "alignment")
        case ExactMatchExists():
            # it may be hidden at the concept shown, and is read at its own alone
            cursor = await connection.execute(
                "SELECT source_id FROM alignment WHERE id = %s", (error.alignment_id,)
            )
            (source,) = await cursor.fetchone() or (None,)
            details = {"alignment_id": str(error.alignment_id), "concept_id": source and str(source)}
            return Refusal(
                409, "exact_match_exists", "The concept is the same as another entry.", details=details
            )
        case UnknownTarget():
            return Refusal(409, "no_such_target", "The system's release has no such entry to align to.")
        case NoCase():
            return Refusal(409, "no_open_case", "The concept has no open case in the system.")
        case ProposalWaiting():
            details = {"alignment_id": str(error.alignment_id)}
            return Refusal(409, "proposal_waiting", "A proposal is to be judged first.", details=details)
        case ConceptDecided():
            details = {"concept_id": str(error.concept_id), "state": error.state}
            return Refusal(
                409, "concept_not_confirmed", "Confirmed concepts alone are aligned.", details=details
            )
        case _:  # the concept's, or a field's
            return await refusal(connection, who, error)
