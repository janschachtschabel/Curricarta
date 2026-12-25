// The alignment of the confirmed concepts, and occupations, to authority data - Wikidata, the GND, ESCO - for the editors alone (plan
// M3c D4; 403 `not_editor`): its run and what there is to do (backend app/api/alignments.py), and the decisions on
// what it proposes (alignment_decisions.py). A decision names each row at the revision it was seen at.
import { apiFetch, send } from "./http";
import type { Confidence } from "./interpretation";
import type { JobProgressNote, JobStatus } from "./jobs";
import type { Labels } from "./lexicon";
import type { ReviewStatus } from "./tree";

/** What concepts are aligned to. */
export type AlignmentSystem = "wikidata" | "gnd" | "esco";

/** A source of authority data. To two no concept is aligned: the occupations' (KldB), and Wikipedia's introductions. */
export type AuthoritySource = AlignmentSystem | "kldb" | "wikipedia";

/** Why nobody may start a run now: the code a start is refused with. */
export type AlignmentClosed = "interpretation_locked" | "authority_not_loaded";

/** The run that waits or runs, else the one that ended last. */
export interface AlignmentJob {
  /** `align.run`: by rule; `align.choose`: by the model. */
  kind: string;
  status: JobStatus;
  progress: JobProgressNote | null;
  error_code: string | null;
  /** To who may follow and cancel it - who started it, an admin -; else none. */
  job_id: string | null;
  created_at: string;
  finished_at: string | null;
}

/** A source and the release of it that is read; all null where none is loaded. */
export interface AuthorityRelease {
  source: AuthoritySource;
  version: string | null;
  /** When its files were made. */
  released_on: string | null;
  loaded_at: string | null;
}

export interface AlignmentRunState {
  /** The interpretation's switch. */
  enabled: boolean;
  closed: AlignmentClosed | null;
  /** None before the first start. */
  job: AlignmentJob | null;
  sources: AuthorityRelease[];
}

/** What there is to do in a system. */
export interface AlignmentCounts {
  system: AlignmentSystem;
  /** Concepts a run by rule would look up. */
  due: number;
  /** Cases left open. */
  open: number;
  /** Proposals nobody decided on. */
  unreviewed: number;
  /** Confirmed ones whose entry the release does not know any more. */
  target_gone: number;
  /**
   * Cases the model would be asked: none of the GND. Not `open`: those it was asked already are left out. Cases
   * without a candidate or too long stay in it, so a run need not bring it to 0.
   */
  to_ask: number;
}

const RUN = "/api/v1/alignments/run";

/** How far the last run has come; asked again and again while one goes on. */
export function getAlignmentRun(): Promise<AlignmentRunState> {
  return apiFetch<AlignmentRunState>(RUN);
}

/** Every alignment is counted for it: asked on opening, after a decision and at a run's end, not while it goes on. */
export function getAlignmentCounts(): Promise<AlignmentCounts[]> {
  return apiFetch<AlignmentCounts[]>("/api/v1/alignments/counts");
}

/**
 * Start a run by rule, or with `model` by the model at the caller's cost; where one waits or runs already, that is the
 * answer and not `started`, whoever's and of whichever kind. 409 `interpretation_locked`, `authority_not_loaded`; with
 * the model 409 `nothing_to_ask`, 403 `no_budget`, 429 `too_many_jobs`, `too_many_starts`.
 */
export async function startAlignment(model: boolean): Promise<{ job: AlignmentJob; started: boolean }> {
  const response = await send(RUN, { method: "POST", body: JSON.stringify({ model }) });
  return { job: (await response.json()) as AlignmentJob, started: response.status === 202 };
}

/**
 * What the German Wikipedia's article about an item of Wikidata says first (backend IntroductionOut). It is cited:
 * shown nowhere without its article, day and licence, and never as a description, which is the entry's own source's.
 */
export interface Introduction {
  /** The article's. */
  title: string;
  /** Plain text; where it was shortened within a sentence it ends " …". */
  text: string;
  url: string;
  /** The day of the dump it was taken from. */
  released_on: string;
  license: string;
  license_url: string;
}

/** What is said of the entries of an answer's alignments, by the alignment's id; one without an article is left out. */
export type Introductions = Partial<Record<string, Introduction>>;

/** The entry as it was called in the release the alignment was made from. */
export interface AlignmentTarget {
  iri: string;
  label: string;
  version: string;
}

/** A concept's alignment to an entry (backend AlignmentOut). */
export interface Alignment {
  id: string;
  /** The token of its next change. */
  revision: number;
  system: AlignmentSystem;
  target: AlignmentTarget;
  /** A concept of cv:AlignmentRelations. */
  relation: string;
  /** A concept of cv:Origins. */
  origin: string;
  /** None of a person's choice. */
  confidence: Confidence | null;
  /** A concept of cv:ReviewStatuses. */
  review_status: string;
  /** The present release does not know the entry (any more); told with a concept read (getConcept), to editors alone. */
  target_gone?: boolean | null;
}

export type AlignedClass = "content" | "competency" | "area" | "occupation";

/** What is aligned: a concept, or an occupation, which goes the same ways. */
export interface AlignedConcept {
  id: string;
  revision: number;
  concept_class: AlignedClass;
  label: string;
  qualifier: string;
  definition: string | null;
}

export interface ConceptAlignments extends AlignedConcept {
  /** Rejected ones are not among them. */
  alignments: Alignment[];
  /** Absent where the server is older than the page, as for the moments of an update. */
  introductions?: Introductions;
}

/** What a concept or an occupation is aligned to, itself, whatever it was merged into. 404 `no_concept`. */
export function getConceptAlignments(id: string): Promise<ConceptAlignments> {
  return apiFetch<ConceptAlignments>(`/api/v1/concepts/${encodeURIComponent(id)}/alignments`);
}

/** What waits for a decision: an alignment, or a case the look-up left open, which has none. */
export interface AlignmentReviewItem {
  system: AlignmentSystem;
  /** As it is called now, at the revision a decision names. */
  concept: AlignedConcept;
  alignment: Alignment | null;
  /** The entry's, in the present release. */
  description: string | null;
  /** The present release does not know the entry (any more). */
  target_gone: boolean;
  introduction: Introduction | null;
}

export interface AlignmentReviewPage {
  items: AlignmentReviewItem[];
  /** `after` of the following page. */
  next: string | null;
  /** What a confirmation may name. */
  relations: string[];
  labels: Labels;
}

/** What waits past the key `after`, in `system` or, null, in all; `limit` 1 to 50. */
export function listAlignments({
  after,
  limit,
  system,
}: {
  after: string | null;
  limit: number;
  system: AlignmentSystem | null;
}): Promise<AlignmentReviewPage> {
  const asked = new URLSearchParams({ limit: String(limit) });
  if (after) asked.set("after", after);
  if (system) asked.set("system", system);
  return apiFetch<AlignmentReviewPage>(`/api/v1/alignments/review?${asked.toString()}`);
}

/** A row at the revision it stands at. */
export interface AtRevision {
  id: string;
  revision: number;
}

export interface AlignmentVerdict {
  /** `proposed`: a decision taken back. */
  status: ReviewStatus;
  revision: number;
  /** As it was shown: with a confirmation, always. */
  concept?: AtRevision;
  /** With a confirmation alone; without, the one it has. */
  relation?: string;
}

/** 404 `no_alignment`; 409 `stale_revision` (details.stale), `exact_match_exists` (details.alignment_id, concept_id). */
export function reviewAlignment(id: string, verdict: AlignmentVerdict): Promise<AtRevision> {
  return apiFetch<AtRevision>(`/api/v1/alignments/${encodeURIComponent(id)}/review`, {
    method: "POST",
    body: JSON.stringify(verdict),
  });
}

/**
 * Align the concept, seen at `revision`, to an entry chosen by hand, confirmed; the answer is the alignment, a new one
 * or the one it had to that entry. 404 `no_concept`; 409 `stale_revision`, `concept_not_confirmed`, `no_such_target`,
 * `exact_match_exists`.
 */
export function setAlignment(
  conceptId: string,
  choice: { system: AlignmentSystem; entry_id: string; relation: string; revision: number },
): Promise<AtRevision> {
  return apiFetch<AtRevision>(`/api/v1/concepts/${encodeURIComponent(conceptId)}/alignments`, {
    method: "POST",
    body: JSON.stringify(choice),
  });
}

/**
 * Say that no entry of the system fits the concept: nothing takes that back. Said twice it is no error. 404
 * `no_concept`; 409 `stale_revision`, `concept_not_confirmed`, `no_open_case`, `proposal_waiting`.
 */
export async function closeAlignmentCase(conceptId: string, open: { system: AlignmentSystem; revision: number }): Promise<void> {
  await apiFetch<null>(`/api/v1/concepts/${encodeURIComponent(conceptId)}/alignments/close`, {
    method: "POST",
    body: JSON.stringify(open),
  });
}

/** An entry of a source (backend EntryOut). */
export interface AuthorityEntry {
  /** What an alignment set by hand names. */
  id: string;
  kind: string;
  label: string;
  description: string | null;
  code: string | null;
  /** A page that only lists what a word may mean. */
  ambiguous: boolean;
  version: string;
  /** Of an item of Wikidata alone. */
  introduction: Introduction | null;
}

/** The most entries one search answers. */
export const MOST_ENTRIES = 20;

/** The entries that fit the words, up to `MOST_ENTRIES`; of ESCO the kind alone that can be set for the class. */
export function findEntries(system: AlignmentSystem, words: string, conceptClass: AlignedClass): Promise<AuthorityEntry[]> {
  const asked = new URLSearchParams({ q: words });
  if (system === "esco") asked.set("kind", conceptClass === "occupation" ? "occupation" : "skill");
  return apiFetch<AuthorityEntry[]>(`/api/v1/authority/${system}?${asked.toString()}`);
}
