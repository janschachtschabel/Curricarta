// Batches of sources as the server answers them, for the tests of their pages. Titles and figures are invented.
import type { BatchDetail, BatchItem, BatchItemState } from "@/api";

export const PRICE = "openai|modell-x|0.1|6";
const MIO = 1_000_000;

export function countsOf(counts: Partial<Record<BatchItemState, number>>): Record<BatchItemState, number> {
  return { waiting: 0, fetching: 0, converting: 0, reckoning: 0, prepared: 0, extracting: 0, done: 0, failed: 0, skipped: 0, ...counts };
}

export function itemOf(position: number, changes: Partial<BatchItem> = {}): BatchItem {
  return {
    position,
    state: "prepared",
    code: null,
    wait_until: null,
    source_id: `s${position}`,
    source_title: `Quelle ${position}`,
    document_id: null,
    job_id: null,
    sector: "school",
    regions: ["DE-NW"],
    expected_tokens: 200_000,
    unfavourable_tokens: 400_000,
    changed_at: "2026-12-20T10:00:00Z",
    note: null,
    begun_document_id: null,
    ...changes,
  };
}

/** A batch ready for its release: 48 sources prepared, nothing spent. */
export function batchOf(changes: Partial<BatchDetail> = {}): BatchDetail {
  const items = changes.items ?? [itemOf(1), itemOf(2)];
  return {
    id: "b1",
    title: "Physik der Länder",
    account_id: "0190-r",
    mine: true,
    state: "ready",
    held_code: null,
    created_at: "2026-12-20T09:00:00Z",
    counts: countsOf({ prepared: 48 }),
    spending: { cap_tokens: null, spent_tokens: 0, reserved_tokens: 0, left_tokens: null },
    estimate: { expected_tokens: 9 * MIO, unfavourable_tokens: 20 * MIO, sources_without: 0, sources_read_since: 0, sources_begun_before: 0 },
    proposal: { tokens: 21 * MIO, rest_tokens: 21 * MIO, price: PRICE },
    waits_for: null,
    account_tokens_left: 60 * MIO,
    items,
    total: items.length,
    limit: 50,
    offset: 0,
    ...changes,
  };
}

/** The same released, being read. */
export function runningOf(changes: Partial<BatchDetail> = {}): BatchDetail {
  return batchOf({
    state: "running",
    counts: countsOf({ prepared: 40, extracting: 1, done: 7 }),
    spending: { cap_tokens: 21 * MIO, spent_tokens: 3 * MIO, reserved_tokens: 1 * MIO, left_tokens: 17 * MIO },
    proposal: null,
    ...changes,
  });
}

/** Stopped at its cap; what it still needs is more than the cap leaves. */
export function heldOf(changes: Partial<BatchDetail> = {}): BatchDetail {
  return batchOf({
    state: "held",
    held_code: "cap_reached",
    counts: countsOf({ prepared: 10, done: 38 }),
    spending: { cap_tokens: 15 * MIO, spent_tokens: 14 * MIO, reserved_tokens: 0, left_tokens: 1 * MIO },
    estimate: { expected_tokens: 2 * MIO, unfavourable_tokens: 5 * MIO, sources_without: 0, sources_read_since: 0, sources_begun_before: 0 },
    proposal: { tokens: 20 * MIO, rest_tokens: 6 * MIO, price: PRICE },
    ...changes,
  });
}
