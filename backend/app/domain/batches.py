"""The states of a batch of sources and of each source in it, which follows which, and what the state of a
source comes to by what is seen of it (plan M4v B2).

What is seen is what there is - the entry's file, its conversion, the document's last check - before what
became of a job: jobs go after their time (RETENTION_JOBS_DAYS), what they made stays. The tables hold the
same lists (migration batch); the beat (app/batches/beat.py) asks ``judge`` and starts the steps.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Final, Literal

BatchState = Literal["preparing", "ready", "running", "held", "done", "cancelled"]
ItemState = Literal[
    "waiting", "fetching", "converting", "reckoning", "prepared", "extracting", "done", "failed", "skipped"
]
JobEnd = Literal["done", "failed", "cancelled"]
# A source at its end: the beat looks at it no more. Only a failed one goes on, by a retry
ENDED: Final[tuple[ItemState, ...]] = ("done", "failed", "skipped")
BATCH_ENDED: Final[tuple[BatchState, ...]] = ("done", "cancelled")  # no open batch; a retry opens one again
BATCH_NEXT: Final[Mapping[BatchState, frozenset[BatchState]]] = {
    "preparing": frozenset({"ready", "done", "cancelled"}),
    "ready": frozenset({"running", "preparing", "done", "cancelled"}),
    "running": frozenset({"held", "done", "cancelled"}),
    "held": frozenset({"running", "preparing", "done", "cancelled"}),
    "done": frozenset({"preparing"}),
    "cancelled": frozenset(),
}
# Back to "waiting" goes a source whose host rests, one whose entry holds another file than was converted, and
# one whose conversion somebody else asked for and cancelled
ITEM_NEXT: Final[Mapping[ItemState, frozenset[ItemState]]] = {
    "waiting": frozenset({"waiting", "fetching", "converting", "failed", "skipped"}),
    "fetching": frozenset({"waiting", "failed", "skipped"}),
    "converting": frozenset({"waiting", "reckoning", "failed", "skipped"}),
    "reckoning": frozenset({"waiting", "prepared", "failed", "skipped"}),
    "prepared": frozenset({"waiting", "reckoning", "extracting", "done", "failed", "skipped"}),
    "extracting": frozenset({"prepared", "done", "failed", "skipped"}),
    "done": frozenset(),
    "failed": frozenset({"waiting", "converting", "prepared"}),
    "skipped": frozenset(),
}
# The codes of the batch's own; any other is that of the job, the conversion or the refusal that ended it
CANCELLED = "cancelled"
FILE_TAKEN_OFF = "file_taken_off"  # an editor took the entry's file off: the address leads to the same again
HAS_DOCUMENT = "has_document"  # its conversion was read before
HOST_RESTING = "host_resting"  # the fetch's own (app/sources/fetch_job.py)
HOST_GIVEN_UP = "host_given_up"  # not asked: its host had refused another of the batch MAX_RESTS times
READS_IN_WINDOWS = "reads_in_windows"  # on a source prepared: its estimate is less sure (reckon_ahead.py)
LOST = "lost"  # its entry or its document is gone, or its job without a trace of what it made
UNEXPECTED = "unexpected"
# How a job that reads a source ends for want of money (app/pipeline/asking.py, watch.py), and what its batch
# is held for; "price_changed" is the beat's own too (app/batches/spend.py). The source goes back to
# "prepared" with its document: what is done is not paid again
HeldCode = Literal["cap_reached", "no_budget", "price_changed", "model_failing"]
OUT_OF_MONEY: Final[Mapping[str, HeldCode]] = {
    "batch_cap": "cap_reached",
    "budget_exhausted": "no_budget",
    "run_over_budget": "no_budget",
    "price_changed": "price_changed",
}
# How a job that reads a source ends by the model and not by the source: the provider refused, was not reached
# or did not answer, however often tried ("handler_error"); it refused for good, a key or a quota; its answers
# never took their form; the worker has none. Each but the last can be one document's doing as well, or a
# fault of the service's own: the batch is held ("model_failing") once so many in a row end so, and they go
# back to "prepared". Two may be chance, and each more costs up to three attempts. In a row: in the order the
# beat finds them ended, since the release. One read or cut in its answer breaks the row, for the model
# answered; one that ended otherwise, was skipped or cancelled says nothing of the model and is passed over
MODEL_NOT_CONFIGURED = "model_not_configured"
BY_MODEL: Final[frozenset[str]] = frozenset(
    {"handler_error", "model_refused", "model_unanswered", MODEL_NOT_CONFIGURED}
)
BY_MODEL_IN_A_ROW = 3
ANSWER_CUT = "answer_cut"
# A host at rest is asked again after it said, but after this long at the least: one that names no time is
# held off by the gate for a moment alone. Each refusal while the host serves nobody doubles that, so that one
# back within the hour loses nothing; after so many the source ends, two and a half hours after the first
# (app/db/batch_hosts.py)
LEAST_REST = timedelta(minutes=10)
MAX_RESTS = 5


def rest_after(rests: int) -> timedelta:
    """How long a host is left alone at the least that refused a source ``rests`` times."""
    return LEAST_REST * (1 << max(rests - 1, 0))


@dataclass(frozen=True)
class Seen:
    """A source of a batch as the beat finds it."""

    state: ItemState
    batch_cancelled: bool = False
    has_source: bool = True
    has_file: bool = False
    # the open step's job: "open" while it waits or runs, how it ended, None where there is none (any more)
    job: Literal["open"] | JobEnd | None = None
    job_code: str | None = None
    follows: bool = False  # the step has no job of the batch's: someone else asked for the conversion
    # the conversion the source stands on, and whether it is that of the file its entry holds now
    conversion: Literal["pending", "done", "failed"] | None = None
    conversion_code: str | None = None
    conversion_fits: bool = False
    reckoned: bool = False
    in_windows: bool = False  # as its reckoning says
    document_elsewhere: bool = False  # a document read of that conversion, which who started may read
    has_document: bool = False  # its own
    document_gone: bool = False  # it had one, and somebody deleted it
    document_read: bool = False  # checked by X5
    document_busy: bool = False  # a job of it waits or runs, whoever started it


@dataclass(frozen=True)
class Step:
    """The state a source goes on to, without a job started."""

    state: ItemState
    code: str | None = None


def judge(seen: Seen) -> Step | None:
    """Where the source goes from what is seen of it; None where nothing changes: it is at its end, its job
    is open, or its next step is one to be started."""
    if seen.state in ENDED or seen.job == "open":
        return None
    if seen.document_read and not seen.document_busy:
        return Step("done")
    if seen.batch_cancelled:
        return None if seen.document_busy else Step("skipped", CANCELLED)
    if seen.has_document:
        return _of_its_document(seen)
    if seen.document_gone and not seen.document_elsewhere:
        return Step("failed", LOST)  # what was paid for went with it: only a retry reads it anew
    if not seen.has_source:
        return Step("failed", LOST)
    if seen.state == "waiting":
        return None
    if seen.state == "fetching":
        return _fetched(seen)
    return _of_its_file(seen)


def _of_its_document(seen: Seen) -> Step | None:
    if seen.state == "reckoning":
        return _reckoned(seen)
    if seen.state != "extracting" or seen.document_busy:
        return None  # held, it goes on once there is room, or by its owner's hand
    if seen.job == "failed" and seen.job_code in OUT_OF_MONEY:
        return Step("prepared", seen.job_code)
    return _without_result(seen)


def _reckoned(seen: Seen) -> Step:
    if not seen.reckoned:
        return _without_result(seen)
    return Step("prepared", READS_IN_WINDOWS if seen.in_windows else None)


def _fetched(seen: Seen) -> Step:
    if seen.has_file:
        return Step("waiting")
    if seen.job == "failed" and seen.job_code == HOST_RESTING:
        return Step("waiting", HOST_RESTING)
    if seen.job == "done":
        return Step("failed", FILE_TAKEN_OFF)
    return _without_result(seen)


def _of_its_file(seen: Seen) -> Step | None:
    """A source converted, or under way to it, without a document yet."""
    if not seen.has_file:
        return Step("failed", FILE_TAKEN_OFF)
    if seen.conversion is None or not seen.conversion_fits:
        return Step("waiting")
    if seen.state == "converting":
        if seen.conversion == "failed" and seen.follows and seen.conversion_code == CANCELLED:
            return Step("waiting")  # cancelled by whoever asked for it: begun anew in the batch's name
        if seen.conversion == "failed":
            return Step("failed", seen.conversion_code or LOST)
        if seen.conversion == "done" and seen.document_elsewhere:
            return Step("skipped", HAS_DOCUMENT)
        return None  # done: its reckoning is to be started
    if seen.state == "reckoning":
        return _reckoned(seen)
    return _without_result(seen) if seen.state == "extracting" else None


def _without_result(seen: Seen) -> Step:
    """The step's job is over and made nothing: why, where the job is still there to say it."""
    if seen.job == "cancelled":
        return Step("failed", CANCELLED)
    # a job done keeps the error of an attempt before
    return Step("failed", seen.job_code if seen.job == "failed" and seen.job_code else LOST)
