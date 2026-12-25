"""What the routes of the batches refuse (app/api/batches.py), each by its code."""

from app.api.batch_answers import proposal_of, rests_until
from app.api.errors import Refusal
from app.db.batch_making import MOST_OPEN, BatchRefused
from app.db.batch_release import RELEASABLE, Figures


def not_editor() -> Refusal:
    return Refusal(403, "not_editor", "Only the editors have batches of sources.")


def no_batch() -> Refusal:
    return Refusal(404, "no_batch", "No such batch.")


def not_ready(state: str) -> Refusal:
    return Refusal(409, "not_ready", "The batch is in no state for this.", details={"state": state})


def too_many_batches() -> Refusal:
    return Refusal(409, "too_many_batches", f"The account has {MOST_OPEN} open batches already.")


def not_made(refused: BatchRefused) -> Refusal:
    named = {"source_ids": [str(source_id) for source_id in refused.source_ids]}
    match refused.code:
        case "too_many_batches":
            return too_many_batches()
        case "key_taken":
            return Refusal(409, "key_taken", "The request's key made another batch before.")
        case "unknown_source":
            return Refusal(422, "unknown_source", "No such register entries.", details=named)
        case "no_way_to_fetch":
            return Refusal(422, "no_way_to_fetch", "Entries no batch can fetch the file of.", details=named)
        case "sector_missing":
            return Refusal(422, "sector_missing", "Entries without an education sector.", details=named)
        case "unknown_sector":
            return Refusal(422, "unknown_sector", "No such education sector.")
        case "unknown_region":
            return Refusal(422, "unknown_region", "No such region.")


def not_released(figures: Figures, shown_rest: int, price: str) -> Refusal:
    """What stood in the way, by the figures the release was decided by."""
    if not figures.allowed:
        return not_editor()
    if figures.state not in RELEASABLE:
        return not_ready(figures.state)
    match figures.waits_for:
        case "nothing_to_read":
            return Refusal(409, "nothing_to_read", "No source of the batch is left to read.")
        case "host_rests":
            until = rests_until(figures)
            details = {"rests_until": until.isoformat() if until else None}
            return Refusal(409, "host_rests", "The host of a source asked to wait.", details=details)
        case "figures_pending":
            return Refusal(409, "figures_pending", "Sources of the batch are still being reckoned.")
        case "figures_missing":
            return Refusal(409, "figures_missing", "A source of the batch is without figures that hold.")
    proposed = figures.proposed
    assert proposed is not None  # noqa: S101 - it waits for something otherwise
    if proposed.rest > shown_rest or proposed.price != price:
        now = proposal_of(proposed)
        return Refusal(409, "figures_changed", "The batch was reckoned anew meanwhile.", details=now)
    least = {"least_tokens": figures.least_cap}
    return Refusal(422, "cap_too_low", "The cap does not hold the smallest source.", details=least)
