"""How far a document is from its freeze (plan M4 A2): one rule for the freeze, which refuses by it
(app/db/freezing.py), and for the editors' list, which shows it (app/db/settling.py)."""

from dataclasses import dataclass
from typing import Final, Literal, get_args
from uuid import UUID

from app.domain.iris import names_part

Missing = Literal["work", "region", "short_title", "issuer", "edition"]  # what an IRI is made of
Listed = Literal["gaps", "check_owed", "checking", "violations", "ready", "frozen"]
State = Listed | Literal["unread"]  # its tree is not all there
LISTED: Final[tuple[Listed, ...]] = get_args(Listed)


@dataclass(frozen=True)
class Standing:
    frozen: bool
    job: UUID | None  # of its jobs the one that waits or runs
    extracted: bool
    work_id: UUID | None
    work_iri: str | None
    region: str | None  # the work's
    short_title: str | None
    iri: str | None  # its own: given when an earlier revision was frozen
    revision: int
    issuer: str | None
    edition: str | None
    checked_run: UUID | None  # the last of X5 that ended done: who checks it again makes another
    owed: bool  # something changed since
    unchecked: int  # wordings X5 has not looked for; none counted once it is frozen
    violations: int


def missing_of(standing: Standing) -> tuple[Missing, ...]:
    """What the document lacks to be named by."""
    named = standing.work_id is not None
    lacking: dict[Missing, bool] = {
        "work": not named,
        "region": named and standing.region is None,
        "short_title": named and standing.short_title is None,
        "issuer": not names_part(standing.issuer),
        "edition": not names_part(standing.edition),
    }
    return tuple(name for name, lacks in lacking.items() if lacks)


def state_of(standing: Standing) -> State:
    """The first that stands in the way of a freeze, in the order it asks; ``ready`` where nothing does but,
    perhaps, a service without a base for its IRIs, or an IRI another holds."""
    if standing.frozen:
        return "frozen"
    if standing.job is not None:
        return "checking"
    if not standing.extracted:
        return "unread"
    if missing_of(standing):
        return "gaps"
    if standing.owed or standing.unchecked or standing.checked_run is None:
        return "check_owed"
    return "violations" if standing.violations else "ready"
