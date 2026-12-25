// The curricula the editors check, freeze and publish in a row (plan M4 A2; backend app/api/settling.py): how far each
// is from its freeze, what it lacks and what is proposed for that. Nothing is changed here but a curriculum's facts
// (app/api/facets.py): each row goes on by the routes of a single document (documents.ts).
import type { DocumentWork } from "./documents";
import { apiFetch } from "./http";
import type { RightsStatus } from "./sources";

/** What stands in the way of a row's freeze first; `frozen`: only its publication is missing. */
export type SettlingState = "gaps" | "check_owed" | "checking" | "violations" | "ready" | "frozen";
/** What a document's IRI is made of. */
export type SettlingMissing = "work" | "region" | "short_title" | "issuer" | "edition";
/** Why no work is proposed. */
export type SettlingUnsure = "region" | "subject" | "grades" | "school_forms" | "variant" | "similar";
/** A fact of a curriculum that what is known of it may tell differently. */
export type SettlingFact = "subject" | "grades" | "school_forms";
export type FacetBasis = "human" | "value" | "wording" | "register" | "none";
export type SchoolStage = "early" | "primary" | "lower_secondary" | "upper_secondary" | "vocational" | "higher" | "continuing";

/** A work that is there, or, without an id, one to be made. */
export interface SettlingWork {
  id: string | null;
  title: string;
  region: string | null;
  short_title: string | null;
}

export interface GradeSpan {
  grade_from: number;
  grade_to: number;
}

/** What a curriculum of the document is counted by. */
export interface SettlingFacets {
  specification_id: string;
  /** The token of a change; null where nothing is stored yet. */
  revision: number | null;
  subject: string | null;
  subject_basis: FacetBasis;
  grades: GradeSpan | null;
  grades_basis: FacetBasis;
  stages: SchoolStage[];
  stages_basis: FacetBasis;
  school_forms: string[];
  forms_basis: FacetBasis;
  disagrees: SettlingFact[];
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
  facets: SettlingFacets[];
  /** The union of its curricula's. */
  disagrees: SettlingFact[];
  /** Null where nothing is lacking, or none was asked for. */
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

/** The facts to set by hand: one left out stays, null gives it back to the rules, "none" or an empty list says there is none. */
export interface FacetsGiven {
  /** As it was read. */
  revision: number | null;
  subject?: string | null;
  grades?: GradeSpan | "none" | null;
  stages?: SchoolStage[] | null;
  school_forms?: string[] | null;
}

/** 403 `not_editor`; 404 `no_document`, `no_specification`; 409 `stale_revision` (`details.current`); 422 `invalid_field`. */
export function setFacets(documentId: string, specificationId: string, given: FacetsGiven): Promise<SettlingFacets> {
  return apiFetch<SettlingFacets>(
    `/api/v1/documents/${encodeURIComponent(documentId)}/facets/${encodeURIComponent(specificationId)}`,
    { method: "PUT", body: JSON.stringify(given) },
  );
}
