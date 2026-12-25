"""What the routes of the batches are sent (app/api/batches.py)."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints

from app.api.documents import Notation
from app.api.source_register import OneSpelling, ShowsWhole
from app.api.usage import MAX_LIMIT

MOST_SOURCES = 200
# a count as JSON writes one: no "5000", no true
Tokens = Annotated[StrictInt, Field(ge=1, le=MAX_LIMIT)]


class BatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), OneSpelling, ShowsWhole
    ]
    request_key: UUID = Field(
        description="Chosen by the caller for this batch alone, and sent again whenever the request is"
    )
    source_ids: list[UUID] = Field(min_length=1, max_length=MOST_SOURCES)  # each counts once
    # for the entries that name none of their own, by their notations: "school", "DE-NW"
    sector: Notation | None = None
    regions: list[Notation] = Field(default_factory=list, max_length=17)


class ReleaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cap_tokens: Tokens = Field(description="Over the batch's whole life: what it spent already counts")
    shown_rest_tokens: Annotated[StrictInt, Field(ge=0, le=MAX_LIMIT)] = Field(
        description="proposal.rest_tokens as the caller was shown it"
    )
    price: Annotated[str, StringConstraints(max_length=500, pattern=r"^[^\x00-\x1f\x7f]+$")] = Field(
        description="proposal.price as the caller was shown it"
    )
