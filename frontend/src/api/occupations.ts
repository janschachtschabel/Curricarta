// The occupations a document's specifications train for, of the directory of the KldB (plan M3c F2; backend
// app/api/occupations.py). Who reads the document with its content reads them; the editors alone decide on them, find
// names and are told what a text leaves open (403 `not_editor`).
import type { Alignment, AtRevision } from "./alignments";
import type { Wording } from "./documents";
import { apiFetch } from "./http";
import type { Confidence } from "./interpretation";
import type { ReviewStatus } from "./tree";

/** An occupation as the directory calls it; one code has many names. */
export interface OccupationName {
  code: string;
  name: string;
}

export interface OccupationLink {
  id: string;
  /** The token of its next change. */
  revision: number;
  /** As the release `version` had it; its name is told to the editors alone. */
  occupation: { id: string; name: string | null; code: string; version: string };
  /** The specification's words for it; none where it does not say it. */
  mention_text: string | null;
  /** A concept of cv:Origins. */
  origin: string;
  /** A concept of cv:ReviewStatuses. */
  review_status: string;
  /** None of a person's choice. */
  confidence: Confidence | null;
  /** The occupation's, confirmed ones alone. */
  alignments: Alignment[];
}

export interface TrainedSpecification {
  id: string;
  title: string;
  field_text: string | null;
  /** Rejected ones too. */
  links: OccupationLink[];
}

export interface DocumentOccupations {
  /** The release of the directory that is read; none where none is loaded. */
  directory: string | null;
  /** How much of the wording - a specification's field, its words for an occupation - the caller is told. */
  wording: Wording;
  specifications: TrainedSpecification[];
}

/** 403 `file_hidden`, 404 `no_document`. */
export function getOccupations(documentId: string): Promise<DocumentOccupations> {
  return apiFetch<DocumentOccupations>(path(documentId));
}

/** What a specification names without saying which it is. */
export interface OpenSpecification {
  specification_id: string;
  /** The first of those in question. */
  names: OccupationName[];
}

/** Reckoned anew each time, at some cost: asked where somebody is to choose. 503 `occupations_unavailable`. */
export function getOpenOccupations(documentId: string): Promise<OpenSpecification[]> {
  return apiFetch<OpenSpecification[]>(`${path(documentId)}/open`);
}

/** 409 `stale_revision` - also where the link is gone -, `no_iri_base`. */
export function reviewOccupation(
  documentId: string,
  linkId: string,
  verdict: { status: ReviewStatus; revision: number },
): Promise<AtRevision> {
  return apiFetch<AtRevision>(`${path(documentId)}/${encodeURIComponent(linkId)}/review`, {
    method: "POST",
    body: JSON.stringify(verdict),
  });
}

export interface OccupationChoice extends OccupationName {
  specification_id: string;
  /** Every link of the specification as it was shown, rejected ones too. */
  seen: AtRevision[];
  /** The one it goes in place of, which is rejected. */
  replaces: string | null;
}

/**
 * Link the specification to an occupation of the directory, confirmed at once; the answer is the link. 404
 * `no_specification`; 409 `stale_revision`, `no_such_target`, `no_iri_base`.
 */
export function setOccupation(documentId: string, choice: OccupationChoice): Promise<AtRevision> {
  return apiFetch<AtRevision>(path(documentId), { method: "PUT", body: JSON.stringify(choice) });
}

/** The directory's names that have the words, up to 20; none where it is not loaded. */
export function findOccupations(words: string): Promise<(OccupationName & { version: string })[]> {
  return apiFetch<(OccupationName & { version: string })[]>(`/api/v1/occupations?${new URLSearchParams({ q: words }).toString()}`);
}

function path(documentId: string): string {
  return `/api/v1/documents/${encodeURIComponent(documentId)}/occupations`;
}
