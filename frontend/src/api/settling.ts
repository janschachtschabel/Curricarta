// The curricula the editors check, freeze and publish in a row (plan M4 A2; backend app/api/settling.py): how far each
// is from its freeze, what it lacks and what is proposed for that. Nothing is changed here but a curriculum's facts
// (map.ts setDocumentFacets): each row goes on by the routes of a single document (documents.ts).
import type { DocumentWork } from "./documents";
import { apiFetch } from "./http";
import type { DocumentFacets, FacetFact } from "./map";
import type { RightsStatus } from "./sources";

/** What stands in the way of a row's freeze first; `frozen`: only its publication is missing. */
export type SettlingState = "gaps" | "check_owed" | "checking" | "violations" | "ready" | "frozen";
/** What a document's IRI is made of. */
export type SettlingMissing = "work" | "region" | "short_title" | "issuer" | "edition";
/** What it says of itself against what its IRI is going to say: its work is of a country it is not for. */
export type SettlingAtOdds = "work_region";
/** Why no work is proposed. */
export type SettlingUnsure = "region" | "subject" | "grades" | "school_forms" | "variant" | "similar";

/** A work that is there, or, without an id, one to be made. */
export interface SettlingWork {
  id: string | null;
  title: string;
  region: string | null;
  short_title: string | null;
}

/** What is proposed for what a draft lacks; null where nothing is sure. */
export interface SettlingProposal {
  work: SettlingWork | null;
  issuer: string | null;
  edition: string | null;
  unsure: SettlingUnsure[];
  /** Works that may be the draft's. */
  similar_works: SettlingWork[];
  /** Beside "variant": a name to begin a new work with, which lacks what tells the draft apart. Never sent as it is. */
  unfinished_work?: { title: string; short_title: string } | null;
  /** Drafts of the whole list that get the same new work, or may be of one. */
  same_work: { id: string; title: string | null }[];
}

/** Another edition of a draft's work: frozen, or a draft of the list. */
export interface SettlingEdition {
  id: string;
  title: string | null;
  edition: string | null;
  frozen: boolean;
}

export interface SettlingRow {
  id: string;
  source_id: string;
  title: string | null;
  sector: string;
  regions: string[];
  state: SettlingState;
  missing: SettlingMissing[];
  violations: number;
  /** Its entry's: sent with the publication as it was shown. */
  rights_status: RightsStatus;
  /** Its last check: sent with the freeze, which takes no other. */
  checked_run: string | null;
  /** Why the check started last failed; "cancelled" where it was. */
  check_failed: string | null;
  /** The statements a person has decided on, of all. */
  statements: { looked_at: number; all: number };
  /** A revision of its IRI frozen after it. */
  later_revision: number | null;
  /** When its publication was taken back. */
  withdrawn_at: string | null;
  /** It carries its IRI: its work, issuer and edition stand. */
  named: boolean;
  revision: number;
  work: DocumentWork | null;
  issuer: string | null;
  edition: string | null;
  valid_from: string | null;
  issued: string | null;
  facets: DocumentFacets[];
  /** The union of its curricula's. */
  disagrees: FacetFact[];
  at_odds: SettlingAtOdds[];
  /** Those that would count as current beside the draft, as neither takes the other's place; null without proposals. */
  other_editions: SettlingEdition[] | null;
  /** Null where nothing is lacking or at odds, or none was asked for. */
  proposal: SettlingProposal | null;
}

export interface SettlingPage {
  entries: SettlingRow[];
  /** Of all that fit what was asked. */
  total: number;
  limit: number;
  offset: number;
  /** Of the whole list under its country and sector; null where rows were asked for by id, or without proposals. */
  counts: Record<SettlingState, number> | null;
  /** Without a base for its IRIs the service freezes nothing. */
  iri_base: boolean;
}

/** The most rows of one answer, and the most documents asked for at once. */
export const MOST_SETTLING = 200;

export interface SettlingAsked {
  region?: string;
  sector?: string;
  state?: SettlingState;
  /** These alone: one that is not on the list, or no more, is missing in the answer. */
  documents?: readonly string[];
  /** False: without proposals, for who only follows the states. */
  proposals?: boolean;
  limit?: number;
  offset?: number;
}

/** The rows, the newest first; only what is given is sent. 403 `not_editor`. */
export function listSettling({ documents = [], ...asked }: SettlingAsked = {}): Promise<SettlingPage> {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(asked)) if (value !== undefined && value !== "") query.set(name, String(value));
  for (const id of documents) query.append("document", id);
  return apiFetch<SettlingPage>(`/api/v1/documents/settling?${query}`);
}
