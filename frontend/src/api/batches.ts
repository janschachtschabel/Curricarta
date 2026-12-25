// Batches of sources (backend app/api/batches.py): the editors' way to take many entries at once from the register to a
// read curriculum. Prepared without a model; read once the account that pays has consented to what it costs.
import { apiFetch } from "./http";

export type BatchState = "preparing" | "ready" | "running" | "held" | "done" | "cancelled";
export type BatchItemState =
  | "waiting"
  | "fetching"
  | "converting"
  | "reckoning"
  | "prepared"
  | "extracting"
  | "done"
  | "failed"
  | "skipped";
/** What a batch stopped for. */
export type BatchHeldCode = "cap_reached" | "no_budget" | "price_changed" | "model_failing";
/** Why no cap is proposed. */
export type BatchWaitsFor = "nothing_to_read" | "host_rests" | "figures_pending" | "figures_missing";
/** Of another document of the same file: read in part - paid for again here -, or being read just now. */
export type BatchItemNote = "begun_before" | "being_read";

/** In tokens weighed by their price; the cap counts over the batch's whole life. */
export interface BatchSpending {
  cap_tokens: number | null;
  spent_tokens: number;
  reserved_tokens: number;
  left_tokens: number | null;
}

export interface Batch {
  id: string;
  title: string;
  /** Who started it, pays for it and owns its documents. */
  account_id: string;
  mine: boolean;
  state: BatchState;
  held_code: BatchHeldCode | null;
  created_at: string;
  counts: Record<BatchItemState, number>;
  spending: BatchSpending;
}

/** What is still to be read is reckoned to cost, beside what was spent. */
export interface BatchEstimate {
  expected_tokens: number;
  unfavourable_tokens: number;
  /** Open sources not reckoned yet, in neither sum. */
  sources_without: number;
  /** Read since by another batch or by hand: skipped later, paid for by nobody here, in no sum and not in the proposal. */
  sources_read_since: number;
  /** Sources read in part before and paid for once more, on whatever page. */
  sources_begun_before: number;
}

/** The cap under which each source is read to its end in the unfavourable case. */
export interface BatchProposal {
  tokens: number;
  rest_tokens: number;
  price: string;
}

export interface BatchWaits {
  code: BatchWaitsFor;
  rests_until: string | null;
}

export interface BatchItem {
  position: number;
  state: BatchItemState;
  /** Why it failed, was skipped or waits; or what its figures are less. */
  code: string | null;
  wait_until: string | null;
  source_id: string | null;
  source_title: string | null;
  document_id: string | null;
  job_id: string | null;
  sector: string;
  regions: string[];
  expected_tokens: number | null;
  unfavourable_tokens: number | null;
  changed_at: string;
  note: BatchItemNote | null;
  begun_document_id: string | null;
}

/** A batch with a page of its sources. */
export interface BatchDetail extends Batch {
  estimate: BatchEstimate;
  proposal: BatchProposal | null;
  waits_for: BatchWaits | null;
  /** Of the paying account's budget; null: no limit. */
  account_tokens_left: number | null;
  items: BatchItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface BatchPage {
  batches: Batch[];
  total: number;
  limit: number;
  offset: number;
}

export interface BatchAsk {
  /** A UUID for this batch alone: sent again with the same contents, it gives back the batch made then. */
  request_key: string;
  title: string;
  source_ids: string[];
  /** For the entries that name none of their own. */
  sector?: string;
  regions: string[];
}

export interface BatchRelease {
  cap_tokens: number;
  /** The proposal's rest and price as they were shown. */
  shown_rest_tokens: number;
  price: string;
}

export const BATCH_PAGE_SIZE = 50;
/** The most sources one batch takes, and the longest title (backend app/api/batch_bodies.py). */
export const MOST_BATCH_SOURCES = 200;
export const MAX_BATCH_TITLE_SIGNS = 200;

const at = (id: string) => `/api/v1/batches/${encodeURIComponent(id)}`;

/** The account's batches - an admin's all -, newest first. */
export function listBatches({ limit = BATCH_PAGE_SIZE, offset = 0 }: { limit?: number; offset?: number } = {}): Promise<BatchPage> {
  return apiFetch<BatchPage>(`/api/v1/batches?limit=${limit}&offset=${offset}`);
}

/** The batch with a page of its sources, those in `state` alone where one is named; 404 `no_batch`: none, or another's. */
export function getBatch(id: string, { state, offset = 0 }: { state?: BatchItemState; offset?: number } = {}): Promise<BatchDetail> {
  const query = new URLSearchParams();
  if (state) query.set("state", state);
  query.set("limit", String(BATCH_PAGE_SIZE));
  query.set("offset", String(offset));
  return apiFetch<BatchDetail>(`${at(id)}?${query}`);
}

/**
 * Makes a batch and has it prepared; nothing is read before its release. Refusals: 409 `too_many_batches`, or
 * `key_taken` where its key made one of other contents; 422
 * `unknown_source`, `no_way_to_fetch`, `sector_missing`, each with `details.source_ids`.
 */
export function makeBatch(ask: BatchAsk): Promise<BatchDetail> {
  return apiFetch<BatchDetail>("/api/v1/batches", { method: "POST", body: JSON.stringify(ask) });
}

/**
 * The consent to spend, by the account that pays alone. Holds while no more is left to spend than was shown, at the
 * same price: 409 `figures_changed` else, with the proposal as it is now in its details. 422 `cap_too_low`.
 */
export function releaseBatch(id: string, consent: BatchRelease): Promise<BatchDetail> {
  return apiFetch<BatchDetail>(`${at(id)}/release`, { method: "POST", body: JSON.stringify(consent) });
}

/** Takes the failed sources up again; the release ends with it. */
export function retryBatch(id: string): Promise<BatchDetail> {
  return apiFetch<BatchDetail>(`${at(id)}/retry`, { method: "POST" });
}

/** Stops the batch for good; said again, it stays so. */
export function cancelBatch(id: string): Promise<BatchDetail> {
  return apiFetch<BatchDetail>(`${at(id)}/cancel`, { method: "POST" });
}
