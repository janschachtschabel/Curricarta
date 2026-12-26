// Documents and their extraction (backend app/api/documents.py): made of an entry's finished
// conversion with their extraction started at once; one extraction or repair of a document waits or
// runs at a time - a start while one does gives that one back. Their findings
// (app/api/document_findings.py).
import { apiFetch } from "./http";
import type { Job, JobStatus } from "./jobs";
import type { MemOrigin } from "./mem";
import type { SettlingAtOdds } from "./settling";
import type { RightsStatus } from "./sources";

/** A notation of cv:EducationSectors (backend ontology/ontologie/cur-vokabular.ttl). */
export type Sector = "elementary" | "school" | "vocational" | "higher" | "adult";

/**
 * How much of a document's wording the caller is told, by the rights of its entry (backend app/db/access.py): all of
 * it, or only that there is one - `quote` too: the fields that hold it are null then.
 */
export type Wording = "full" | "quote" | "hidden";

/** The work a document is an edition of (backend WorkOut): its IRI once a document of it was frozen. */
export interface DocumentWork {
  id: string;
  title: string;
  /** An ISO 3166-2 code of the region vocabulary. */
  region: string | null;
  short_title: string | null;
  iri: string | null;
}

/** The edition a document supersedes (backend SupersededOut): frozen, of the same work, under another IRI. */
export interface SupersededEdition {
  id: string;
  iri: string;
  edition: string | null;
}

/** The one that counts in another's place: published. */
export interface CurrentDocument {
  id: string;
  iri: string;
  edition: string | null;
  revision: number;
}

/** Whether another took its place, by what is published alone; an API of the image before does not say it. */
export interface Outdated {
  /** Another edition did. */
  superseded: boolean;
  /** The last published revision of its IRI, where that is later than this one. */
  newer_revision: number | null;
}

export interface CurriculumDocument extends Outdated {
  id: string;
  source_id: string;
  conversion_id: string;
  /** The caller's own: who may start its extraction. */
  own: boolean;
  /**
   * The caller may change the document and its content, and is told its working state - runs, findings, units; an
   * owner whose entry was closed to them may not, and still changes its title, issuer and edition.
   */
  may_edit: boolean;
  /** The caller may take its publication back: an editor, or the owner of it and of its entry. */
  may_withdraw: boolean;
  /** How much of its wording the caller is told, wherever they read of it. */
  wording: Wording;
  title: string | null;
  document_type_iri: string | null;
  sector: string;
  /** ISO 3166-2 codes, "DE" for all Länder. */
  regions: string[];
  /** Who issued it and which edition it is: with the work, what its IRI is made of (plan M1 9b). */
  issuer: string | null;
  edition: string | null;
  work: DocumentWork | null;
  /** What of a draft is to be looked at before its freeze, as the editors' list has it of a row; an API of the image before does not say it. */
  at_odds: SettlingAtOdds[];
  /** Given at the first freeze; a draft copy carries its frozen original's. */
  iri: string | null;
  /** 1 for the first, one up for each draft copy. */
  revision: number;
  frozen_at: string | null;
  /** Since when every account reads it; none: they do not. */
  published_at: string | null;
  /** Where the original is to be had; none where no public address is known. */
  origin_url: string | null;
  /** The frozen document a draft copy was made of. */
  copy_of: string | null;
  /** The edition of its work it supersedes (cur:supersedes), set before it is frozen. */
  supersedes: SupersededEdition | null;
  /** The one to go to instead; null where it is the one, or none counts. */
  current: CurrentDocument | null;
  created_at: string;
  /** The latest extraction job, whatever became of it; its id only for who may follow it - the
   * owner, an admin - null for an editor, who reads the status; why it failed, for every reader. */
  extraction: { job_id: string | null; kind: string; status: JobStatus; error_code: string | null } | null;
  /** Its last check, for who edits it: sent with the freeze, which takes no other. Null before one. */
  checked_run: string | null;
  /** The MEM-Schule plan an import was made of; null for an extracted document. */
  mem: MemOrigin | null;
}

/** The job kind of a document's repair: X6, then X5 again (backend app/pipeline/x6_repair.py). */
export const REPAIR_KIND = "extract.repair";

/** The job kind of a document checked again: X5, with no model (backend app/api/document_check.py). */
export const CHECK_KIND = "extract.check";

/** How grave a finding is (backend app/domain/l1.py, Severity). */
export type FindingSeverity = "violation" | "warning" | "info";

export interface DocumentFinding {
  /** "x5.wording_not_found", "shacl.StatementShape" … */
  rule: string;
  severity: FindingSeverity;
  /** The stage whose run found it, "X5". */
  stage: string | null;
  /**
   * The row it is about: its kind ("statement", "node", "document", "workload" …), and its wording or title;
   * a value's ("level_assignment", "time_span", "workload") the row that holds it - a workload's period its
   * workload's -, whose wording or title the label is; none for another row and for a value no longer there.
   */
  focus: {
    kind: string;
    id: string;
    label: string | null;
    holder_kind: string | null;
    holder_id: string | null;
    /** A placement's, or a value's at one: the node it places, which the tree counts it at (plan M3a K). */
    placed_node_id: string | null;
  };
  /** The property, or the place in the model's answer, where it names one. */
  path: string | null;
  /** The server's: English but where `message_lang` says otherwise. */
  message: string;
  /** The message's language where the stage knew it - SHACL's German, "de" -; else English. */
  message_lang: string | null;
  /** The work package it names, "E2". */
  unit: string | null;
}

export interface FindingsPage {
  /** Of all the document's findings. */
  counts: Record<FindingSeverity, number>;
  /** Gravest first, at most 500. */
  findings: DocumentFinding[];
  /** More were found than are listed. */
  truncated: boolean;
  /** The work packages a repair would ask again: to the owner, once X5 has checked the document. */
  repairable: string[];
}

/** How far X4 has come with a unit: done, open; read typed by X3 (frame), or not at all (none). */
export type UnitState = "done" | "open" | "frame" | "none";

/** One of X2's work packages of a document (backend app/pipeline/x2_segments.py). */
export interface Unit {
  /** "E0", "E1" … in the document's order; E0 the title pages. */
  key: string;
  /** The titles from the top down to its section; none for the title pages, or a document of no headings. */
  path: string[];
  /** Its first and last page. */
  pages: [number, number];
  state: UnitState;
  /** The statements X4 wrote of it, once it is done. */
  statements: number | null;
}

export interface DocumentStarted {
  document: CurriculumDocument;
  job: Job;
  /** False where the account's document of the entry being extracted came back instead (200). */
  made: boolean;
}

/** How a run of a stage stands: its outcome, else running, or left with its attempt. */
export type RunState = "done" | "failed" | "budget_exhausted" | "running" | "abandoned";

export interface Run {
  /** The stage's notation, "X1". */
  stage: string;
  attempt: number | null;
  state: RunState;
  started_at: string;
  finished_at: string | null;
  /** What broke a failed run, by its type ("LeaseLost"). */
  failure: string | null;
}

export interface DocumentRequest {
  source_id: string;
  conversion_id: string;
  sector: Sector;
  regions: string[];
}

/** Makes a document of the conversion and starts its extraction. */
export function makeDocument(asked: DocumentRequest): Promise<DocumentStarted> {
  return apiFetch<DocumentStarted>("/api/v1/documents", { method: "POST", body: JSON.stringify(asked) });
}

/** Starts the document's extraction again; the one waiting or running where there is one. */
export function startExtraction(documentId: string): Promise<Job> {
  return apiFetch<Job>(`${documentPath(documentId)}/extraction`, { method: "POST" });
}

/** Starts the document's repair; the extraction or repair waiting or running where there is one. */
export function startRepair(documentId: string): Promise<Job> {
  return apiFetch<Job>(`${documentPath(documentId)}/repair`, { method: "POST" });
}

/**
 * Checks the document again (X5, no model asked): the job made, or the one of the document waiting or running
 * where the caller may follow it. It goes in the owner's lane: who is not the owner follows it no further than
 * this answer. 409 `not_checked`, `frozen`, `job_open`; 403 `file_hidden`.
 */
export function startDocumentCheck(documentId: string): Promise<Job> {
  return apiFetch<Job>(`${documentPath(documentId)}/check`, { method: "POST" });
}

/** A document's title, issuer and edition to change, and the edition it supersedes (a document's id): one left
 * out stays, null empties it. */
export interface MetaFields {
  title?: string | null;
  issuer?: string | null;
  edition?: string | null;
  /** The countries it is for; none: its work's. */
  regions?: string[];
  supersedes?: string | null;
}

/** A work to make for the document: its title, a region of the vocabulary and the short title its IRI takes. */
export interface NewWork {
  title: string;
  region: string;
  short_title: string;
}

/**
 * Changes the document's title, issuer, edition or countries, or the edition it supersedes, by its owner or an editor
 * (backend app/api/document_meta.py). 422 `invalid_field` (`details.field`, `problem`; `supersedes` where the
 * edition is no frozen one of the same work under another IRI the caller reads); 409 `frozen`, `job_open`,
 * `not_extracted`, `named` (an IRI holds the issuer and the edition), `metadata_changed` (`details.now`) where one
 * of `insteadOf`, the values the page showed, is another by now.
 */
export function editDocument(
  documentId: string,
  fields: MetaFields,
  insteadOf?: MetaFields,
): Promise<CurriculumDocument> {
  return apiFetch<CurriculumDocument>(documentPath(documentId), {
    method: "PATCH",
    body: JSON.stringify({ ...fields, instead_of: insteadOf }),
  });
}

/**
 * Sets the document's work, a new one or one there is, by an editor. 403 `not_editor`; 422 `invalid_field`;
 * 409 `work_exists` for a new one of a country and short title there is one of (`details.work`, where it may be told);
 * `frozen`, `job_open`, `named`, `work_changed` (`details.work`) where the work is another by now than
 * `insteadOf`, the one the page showed, null for none; 404 `no_work`.
 */
export function setWork(
  documentId: string,
  work: NewWork | { work_id: string },
  insteadOf?: string | null,
): Promise<CurriculumDocument> {
  return apiFetch<CurriculumDocument>(`${documentPath(documentId)}/work`, {
    method: "PATCH",
    body: JSON.stringify({ ...work, instead_of: insteadOf }),
  });
}

/**
 * Freezes the document, by an editor: its rows get their IRIs and change no more. Its violations are taken only
 * when `acceptViolations` says so, and it is frozen only as `checkedRun`, the check it was shown with, found it. 409
 * `frozen`, `job_open`, `not_extracted`, `incomplete` (`details.missing`), `no_iri_base`, `changed_since`,
 * `check_owed`, `has_violations` (`details.violations`), `iri_taken` (`details.iri`); 403 `not_editor`.
 */
export function freezeDocument(documentId: string, acceptViolations: boolean, checkedRun: string): Promise<CurriculumDocument> {
  return apiFetch<CurriculumDocument>(`${documentPath(documentId)}/freeze`, {
    method: "POST",
    body: JSON.stringify({ accept_violations: acceptViolations, checked_run: checkedRun }),
  });
}

/**
 * Copies a frozen document as a draft, by an editor: the copy (201). 409 `not_frozen`, `draft_open`
 * (`details.document_id`), `not_latest`, `vocabulary_changed`; 403 `not_editor`.
 */
export function copyDocument(documentId: string): Promise<CurriculumDocument> {
  return apiFetch<CurriculumDocument>(`${documentPath(documentId)}/draft-copy`, { method: "POST" });
}

/** The documents of an entry the caller may read; the newest first. */
export function listDocuments(sourceId: string): Promise<CurriculumDocument[]> {
  return apiFetch<CurriculumDocument[]>(`/api/v1/documents?${new URLSearchParams({ source_id: sourceId })}`);
}

export interface DocumentFilters {
  /** In the title, the issuer or the title of the work. */
  q?: string;
  /** A code the document names itself: one for all Länder is found by "DE", not by a Land's. */
  region?: string;
  sector?: string;
  /** Only published ones, or only those that are not. */
  published?: boolean;
  /** What a cell of the map counts (map.ts): its country may be the work's then, and the four below go with it alone. */
  mapped?: boolean;
  /** A line of the map, "none" for those without a subject. */
  subject?: string;
  stage?: string;
  school_form?: string;
  /** With the editions another took the place of. */
  superseded?: boolean;
}

/** A page of the documents the caller may read, newest first. */
export interface DocumentList {
  entries: CurriculumDocument[];
  total: number;
  limit: number;
  offset: number;
}

/** A page of the documents the caller may read - published ones, their own, an editor all -; only the filters given are sent. */
export function pageDocuments(
  filters: DocumentFilters = {},
  { limit = 50, offset = 0 }: { limit?: number; offset?: number } = {},
): Promise<DocumentList> {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) if (value || value === false) query.set(name, String(value));
  query.set("limit", String(limit));
  query.set("offset", String(offset));
  return apiFetch<DocumentList>(`/api/v1/documents/page?${query}`);
}

/**
 * Publishes a frozen document to every account, by an editor who was told what its entry's `rights` let others see;
 * again, it changes nothing. 409 `rights_changed` where they are others by now, `not_frozen`, `mem_not_published`,
 * `private_entry` (another account's upload); 403 `not_editor`, `not_yours_to_edit`.
 */
export function publishDocument(documentId: string, rights: RightsStatus): Promise<CurriculumDocument> {
  return apiFetch<CurriculumDocument>(`${documentPath(documentId)}/publication`, {
    method: "PUT",
    body: JSON.stringify({ audience: "accounts", rights_status: rights }),
  });
}

/** Takes the publication back, by an editor or the document's owner; again, it changes nothing. */
export function withdrawDocument(documentId: string): Promise<void> {
  return apiFetch<void>(`${documentPath(documentId)}/publication`, { method: "DELETE" });
}

/** All documents of the work the caller may read, past the cap of the whole list; none for a work unknown or
 * unseen. */
export function listWorkDocuments(workId: string): Promise<CurriculumDocument[]> {
  return apiFetch<CurriculumDocument[]>(`/api/v1/documents?${new URLSearchParams({ work_id: workId })}`);
}

export function getDocument(id: string): Promise<CurriculumDocument> {
  return apiFetch<CurriculumDocument>(documentPath(id));
}

/** The runs of the document's stages, in the order they began. */
export function getRuns(id: string): Promise<Run[]> {
  return apiFetch<Run[]>(`${documentPath(id)}/runs`);
}

/** The document's units, in its order; none before X2 has parted it. */
export function getUnits(id: string): Promise<Unit[]> {
  return apiFetch<Unit[]>(`${documentPath(id)}/units`);
}

/** What the stages found on the document, gravest first. */
export function getFindings(id: string): Promise<FindingsPage> {
  return apiFetch<FindingsPage>(`${documentPath(id)}/findings`);
}

function documentPath(id: string): string {
  return `/api/v1/documents/${encodeURIComponent(id)}`;
}
