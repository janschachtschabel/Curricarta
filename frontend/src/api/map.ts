// What the map tells of all published curricula (plan M4; backend app/api/coverage.py, app/api/facets.py): how many
// are held here by country and subject, the addresses the register knows of besides, and what a document's curricula
// are counted by. The curricula behind a cell are a page of documents (documents.ts, `mapped`).
import type { Sector } from "./documents";
import { apiFetch } from "./http";
import type { RegisterStatus } from "./sources";

export type SchoolStage = "early" | "primary" | "lower_secondary" | "upper_secondary" | "vocational" | "higher" | "continuing";

export interface CoverageCell {
  region: string;
  here: number;
  /** Editions another took the place of: not among those here, unless asked for with them. */
  older: number;
  /** Whether the register names one; it counts none. */
  register: "known" | "none";
}

export interface CoverageLine {
  /** "none" for those without a subject; null but of school. */
  subject: string | null;
  /** One of two countries once. */
  here: number;
  older: number;
  /** A country left out holds nothing, and the register knows of none. */
  cells: CoverageCell[];
}

export interface Coverage {
  sector: string;
  as_of: string;
  total: number;
  older: number;
  /** A subject left out has nothing anywhere. */
  lines: CoverageLine[];
  /** Those one of whose curricula has none; null but of school. */
  without_subject: number | null;
  /** Those the filter leaves out as nobody knows it of them, 0 where it asks for these; null where none is set. */
  without_stage: number | null;
  without_school_form: number | null;
  /** Of the sector, whatever the filters. */
  not_counted: number;
  older_rules: number;
}

export interface CoverageFilters {
  sector: Sector;
  /** A SchoolStage, or "none" for those it is not known of. */
  stage?: string;
  school_form?: string;
}

/** Of a cell: a line of the table ("none": without a subject) and a country. */
export interface CellFilters extends CoverageFilters {
  subject?: string;
  region?: string;
}

/** An address of the register, however many of its entries name it. */
export interface KnownPlan {
  /** Its entry's. */
  id: string;
  title: string;
  country: string;
  url: string | null;
  register_status: RegisterStatus;
  subjects: string[];
}

export interface KnownPlans {
  entries: KnownPlan[];
  total: number;
  limit: number;
  offset: number;
}

function given(filters: object): URLSearchParams {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) if (value) query.set(name, String(value));
  return query;
}

/** The same for every account; only the filters given are sent. 422 `unknown_sector`. */
export function getCoverage(filters: CoverageFilters): Promise<Coverage> {
  return apiFetch<Coverage>(`/api/v1/coverage?${given(filters)}`);
}

/** The addresses behind a cell's "known", by country and title. */
export function listKnownPlans(filters: CellFilters, { limit = 50, offset = 0 }: { limit?: number; offset?: number } = {}): Promise<KnownPlans> {
  const query = given(filters);
  query.set("limit", String(limit));
  query.set("offset", String(offset));
  return apiFetch<KnownPlans>(`/api/v1/coverage/register?${query}`);
}

/** What says a fact: a person, a confirmed value, the wording, the register; "none" where nothing does. */
export type FacetBasis = "human" | "value" | "wording" | "register" | "none";

/** A fact that what is known of a curriculum may tell differently. */
export type FacetFact = "subject" | "grades" | "school_forms";

export interface GradeSpan {
  grade_from: number;
  grade_to: number;
}

/** What a curriculum of a document is counted by on the map. */
export interface DocumentFacets {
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
  /** Of which what is known says different things: told to who edits the document. */
  disagrees: FacetFact[];
}

/** The facts to set by hand: one left out stays, null gives it back to the rules, "none" or an empty list says there is none. */
export interface DocumentFacetsGiven {
  /** As it was read. */
  revision: number | null;
  subject?: string | null;
  grades?: GradeSpan | "none" | null;
  stages?: SchoolStage[] | null;
  school_forms?: string[] | null;
}

const facetsPath = (documentId: string) => `/api/v1/documents/${encodeURIComponent(documentId)}/facets`;

/** One for each curriculum of the document. 404 `no_document`. */
export function getDocumentFacets(documentId: string): Promise<DocumentFacets[]> {
  return apiFetch<DocumentFacets[]>(facetsPath(documentId));
}

/** 403 `not_editor`; 404 `no_specification`; 409 `stale_revision` (`details.current`); 422 `invalid_field`. */
export function setDocumentFacets(documentId: string, specificationId: string, facets: DocumentFacetsGiven): Promise<DocumentFacets> {
  return apiFetch<DocumentFacets>(`${facetsPath(documentId)}/${encodeURIComponent(specificationId)}`, {
    method: "PUT",
    body: JSON.stringify(facets),
  });
}
