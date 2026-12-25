"""The states of a batch and its sources: which follows which, and what is seen of a source comes to."""

from dataclasses import replace
from typing import get_args

import pytest

from app.domain.batches import BATCH_NEXT, ENDED, ITEM_NEXT, BatchState, ItemState, Seen, Step, judge

FETCHING = Seen("fetching")
CONVERTING = Seen("converting", has_file=True, conversion="pending", conversion_fits=True, job="open")
CONVERTED = replace(CONVERTING, conversion="done", job="done")
RECKONING = replace(CONVERTED, state="reckoning", job="open")
PREPARED = replace(CONVERTED, state="prepared", job=None, reckoned=True)
EXTRACTING = replace(PREPARED, state="extracting", has_document=True, job="open", document_busy=True)
HELD = replace(PREPARED, has_document=True)

SEEN = {
    # what the plan's table says of each state
    "waiting is started": (Seen("waiting"), None),
    "fetched": (replace(FETCHING, has_file=True, job="done"), Step("waiting")),
    "fetched, the job gone": (replace(FETCHING, has_file=True), Step("waiting")),
    "a file by another hand": (replace(FETCHING, has_file=True, job="failed", job_code="x"), Step("waiting")),
    "being fetched": (replace(FETCHING, job="open"), None),
    "host rests": (
        replace(FETCHING, job="failed", job_code="host_resting"),
        Step("waiting", "host_resting"),
    ),
    "not to be fetched": (
        replace(FETCHING, job="failed", job_code="robots_forbidden"),
        Step("failed", "robots_forbidden"),
    ),
    "fetch cancelled": (replace(FETCHING, job="cancelled"), Step("failed", "cancelled")),
    "fetched and taken off": (replace(FETCHING, job="done"), Step("failed", "file_taken_off")),
    "fetch swept away": (FETCHING, Step("failed", "lost")),
    "being converted": (CONVERTING, None),
    "converted by another's job": (replace(CONVERTING, job=None), None),
    "not to be converted": (
        replace(CONVERTING, conversion="failed", conversion_code="needs_ocr", job="failed"),
        Step("failed", "needs_ocr"),
    ),
    "cancelled by its own": (
        replace(CONVERTING, conversion="failed", conversion_code="cancelled", job="cancelled"),
        Step("failed", "cancelled"),
    ),
    "cancelled by another": (
        replace(CONVERTING, conversion="failed", conversion_code="cancelled", job=None, follows=True),
        Step("waiting"),
    ),
    "followed and failed": (
        replace(CONVERTING, conversion="failed", conversion_code="needs_ocr", job=None, follows=True),
        Step("failed", "needs_ocr"),
    ),
    "converted": (CONVERTED, None),
    "read before": (replace(CONVERTED, document_elsewhere=True), Step("skipped", "has_document")),
    "file taken off": (
        replace(CONVERTED, has_file=False, conversion_fits=False),
        Step("failed", "file_taken_off"),
    ),
    "another file": (replace(CONVERTED, conversion_fits=False), Step("waiting")),
    "conversion gone": (replace(CONVERTED, conversion=None, conversion_fits=False), Step("waiting")),
    "reckoned": (replace(RECKONING, job="done", reckoned=True), Step("prepared")),
    "being reckoned": (RECKONING, None),
    "reckoned in windows": (
        replace(RECKONING, job="done", reckoned=True, in_windows=True),
        Step("prepared", "reads_in_windows"),
    ),
    "reckoned anew with its document": (
        replace(RECKONING, job="done", reckoned=True, has_document=True),
        Step("prepared"),
    ),
    "its document deleted": (replace(PREPARED, document_gone=True), Step("failed", "lost")),
    "its document deleted, another there": (
        replace(PREPARED, document_gone=True, document_elsewhere=True),
        None,
    ),
    "not reckoned": (replace(RECKONING, job="failed", job_code="too_long"), Step("failed", "too_long")),
    "reckoning swept away": (replace(RECKONING, job=None), Step("failed", "lost")),
    "prepared": (PREPARED, None),
    "prepared, file changed": (replace(PREPARED, conversion_fits=False), Step("waiting")),
    "prepared, held": (HELD, None),
    "held, its file taken off": (replace(HELD, has_file=False, conversion_fits=False), None),
    "read by hand": (replace(HELD, document_read=True), Step("done")),
    "checked by hand again": (replace(HELD, document_read=True, document_busy=True), None),
    "being extracted": (EXTRACTING, None),
    **{
        f"stopped by {code}": (
            replace(EXTRACTING, job="failed", job_code=code, document_busy=False),
            Step("prepared", code),
        )
        for code in ("batch_cap", "budget_exhausted", "run_over_budget", "price_changed")
    },
    "stopped by another code": (
        replace(EXTRACTING, job="failed", job_code="model_unanswered", document_busy=False),
        Step("failed", "model_unanswered"),
    ),
    "extracted": (replace(EXTRACTING, job="done", document_busy=False, document_read=True), Step("done")),
    "extracted, the job gone": (
        replace(EXTRACTING, job=None, document_busy=False, document_read=True),
        Step("done"),
    ),
    "extraction failed": (
        replace(EXTRACTING, job="failed", job_code="crashed", document_busy=False),
        Step("failed", "crashed"),
    ),
    "extraction swept away": (replace(EXTRACTING, job=None, document_busy=False), Step("failed", "lost")),
    # an entry deleted: only a source with a document goes on
    "waiting, entry gone": (Seen("waiting", has_source=False), Step("failed", "lost")),
    "fetching, entry gone": (replace(FETCHING, has_source=False, job="done"), Step("failed", "lost")),
    "converting, entry gone": (replace(CONVERTED, has_source=False), Step("failed", "lost")),
    "prepared, entry gone": (replace(PREPARED, has_source=False), Step("failed", "lost")),
    "held, entry gone": (replace(HELD, has_source=False), None),
    # a batch cancelled
    "cancelled, waiting": (Seen("waiting", batch_cancelled=True), Step("skipped", "cancelled")),
    "cancelled, job open": (replace(CONVERTING, batch_cancelled=True), None),
    "cancelled, job over": (replace(CONVERTED, batch_cancelled=True), Step("skipped", "cancelled")),
    "cancelled, read": (
        replace(EXTRACTING, batch_cancelled=True, job="done", document_busy=False, document_read=True),
        Step("done"),
    ),
    # a job done keeps the error of the attempt before
    "an old error": (replace(RECKONING, job="done", job_code="crashed"), Step("failed", "lost")),
}


@pytest.mark.parametrize(("seen", "step"), SEEN.values(), ids=SEEN.keys())
def test_what_is_seen_of_a_source_says_where_it_goes(seen: Seen, step: Step | None) -> None:
    assert judge(seen) == step
    if step is not None:
        assert step.state in ITEM_NEXT[seen.state]


@pytest.mark.parametrize("state", ENDED)
def test_a_source_at_its_end_goes_nowhere_by_itself(state: ItemState) -> None:
    assert judge(Seen(state, batch_cancelled=True, document_read=True, job="failed")) is None


def test_every_state_is_named_with_what_follows_it() -> None:
    assert set(BATCH_NEXT) == set(get_args(BatchState))
    assert set(ITEM_NEXT) == set(get_args(ItemState))
    assert [state for state in BATCH_NEXT if "cancelled" not in BATCH_NEXT[state]] == ["done", "cancelled"]
    assert not BATCH_NEXT["cancelled"] and not ITEM_NEXT["done"] and not ITEM_NEXT["skipped"]
    # nothing is paid for before a release, and no state but a retry's leads back out of an end
    assert [state for state in BATCH_NEXT if "running" in BATCH_NEXT[state]] == ["ready", "held"]
    assert [state for state in ITEM_NEXT if "extracting" in ITEM_NEXT[state]] == ["prepared"]
