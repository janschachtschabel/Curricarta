// The concepts documents speak of (plan M3b F2; backend app/api/concepts.py): as another row names one, looked up by
// their names, and read one by one; and what the editors alone do with them (403 `not_editor`): the open proposals of
// all documents (concept_proposals.py) and the decisions on them (concept_decisions.py).
import type { Alignment, Introductions } from "./alignments";
import { apiFetch } from "./http";
import type { Confidence } from "./interpretation";
import type { Labels } from "./lexicon";

/** A subject matter, what learners do with one, or the field several belong to. */
export type ConceptClass = "content" | "competency" | "area";

/** `proposed` and `rejected` in its document, `confirmed` for everybody, `merged` into another. */
export type ConceptState = "proposed" | "confirmed" | "rejected" | "merged";

interface ConceptNamed {
  id: string;
  concept_class: ConceptClass;
  label: string;
  /** Tells homonyms apart; empty where there is none. */
  qualifier: string;
  /** The label's language (BCP 47). */
  language: string;
}

/** A concept as another row names it (backend ConceptBrief). */
export interface ConceptBrief extends ConceptNamed {
  state: ConceptState;
}

/** A concept a search found (backend ConceptHitOut). */
export interface ConceptHit extends ConceptNamed {
  /** The label of one broader concept. */
  broader: string | null;
  /** Else a proposal of the document asked with. */
  confirmed: boolean;
}

/** The longest search the server takes, in signs. */
export const MOST_SEARCHED = 500;

/**
 * The concepts whose names begin with or share the words `words`, the best fitting first, at most `limit` (1 to 50):
 * everybody's, and with `documentId` that document's open proposals. 403 `file_hidden`, 404 `no_document`.
 */
export function findConcepts(
  words: string,
  { documentId, conceptClass, limit }: { documentId?: string; conceptClass?: ConceptClass; limit: number },
): Promise<ConceptHit[]> {
  const asked = new URLSearchParams({ q: words, limit: String(limit) });
  if (documentId) asked.set("document_id", documentId);
  if (conceptClass) asked.set("concept_class", conceptClass);
  return apiFetch<ConceptHit[]>(`/api/v1/concepts?${asked.toString()}`);
}

/** Another name of a concept: `alt` beside its label; `hidden` and `ambiguous` are former ones, told to editors. */
export interface ConceptName {
  label: string;
  role: "alt" | "hidden" | "ambiguous" | "context" | "counter";
  language: string;
}

/** One concept as it stands (backend ConceptOut). */
export interface Concept extends ConceptBrief {
  /** The token of its next change. */
  revision: number;
  definition: string | null;
  /** An IRI, a content's alone. */
  granularity: string | null;
  origin: string;
  /** Its lasting address, given when it was confirmed. */
  iri: string | null;
  /** Whose proposal it is; none once confirmed. */
  document_id: string | null;
  /** A competency's, with its content. */
  operator_iri: string | null;
  content: ConceptBrief | null;
  names: ConceptName[];
  broader: ConceptBrief[];
  /** What stands for it now. */
  merged_into: ConceptBrief | null;
  /** To authority data, those of concepts merged into it too: the confirmed ones, and to editors the proposed ones. */
  alignments: Alignment[];
  /** Absent where the server is older than the page, as for the moments of an update. */
  introductions?: Introductions;
  /** The lists' values named above by their German labels. */
  labels: Labels;
}

/** 404 `no_concept` where there is none the account may read. */
export function getConcept(id: string): Promise<Concept> {
  return apiFetch<Concept>(`/api/v1/concepts/${encodeURIComponent(id)}`);
}

/** Where a proposal is named: a statement, by the action and object of its decomposition, or a node's title. */
export interface ConceptPassage {
  statement_id: string | null;
  node_id: string | null;
  action_text: string | null;
  object_text: string | null;
}

/** What one document proposes. */
export interface ConceptProposal {
  id: string;
  revision: number;
  document_id: string;
  label: string;
  language: string;
  qualifier: string;
  granularity: string | null;
  origin: string;
  confidence: Confidence | null;
  /** How many places name it. */
  links: number;
  /** The first few of them. */
  passages: ConceptPassage[];
}

/** The proposals of all documents for one concept. */
export interface ProposalGroup {
  concept_class: ConceptClass;
  label: string;
  operator_iri: string | null;
  content: ConceptBrief | null;
  /** The concept confirmed as this one already. */
  confirmed: ConceptBrief | null;
  /** The oldest, as many as one decision takes. */
  proposals: ConceptProposal[];
  /** Of all there are. */
  count: number;
}

export interface ProposalPage {
  groups: ProposalGroup[];
  /** `after` of the following page. */
  next: string | null;
  /** The titles of the documents named. */
  documents: Record<string, string | null>;
  /** What a content's granularity may be. */
  granularities: string[];
  labels: Labels;
}

/** The open proposals past the key `after`, the longest open first; `limit` 1 to 50. */
export function listProposals({ after, limit }: { after: string | null; limit: number }): Promise<ProposalPage> {
  const asked = new URLSearchParams({ limit: String(limit) });
  if (after) asked.set("after", after);
  return apiFetch<ProposalPage>(`/api/v1/concepts/review?${asked.toString()}`);
}

/** A concept to decide on, at the revision it was seen at; stands it otherwise by then, 409 `stale_revision`. */
export interface SeenConcept {
  id: string;
  revision: number;
}

/** What a concept is called, and how fine it is. */
export interface ConceptFields {
  label: string;
  qualifier: string;
  granularity: string | null;
}

function decide<T>(decision: string, body: object): Promise<T> {
  return apiFetch<T>(`/api/v1/concepts/${decision}`, { method: "POST", body: JSON.stringify(body) });
}

/** Makes the proposals of one concept everybody's concept; the first named becomes it, the others lead to it. */
export function confirmProposals(proposals: SeenConcept[], fields: ConceptFields): Promise<Concept> {
  return decide("confirm", { proposals, ...fields });
}

export function rejectProposals(concepts: SeenConcept[]): Promise<{ revisions: SeenConcept[] }> {
  return decide("reject", { concepts });
}

/** Takes a rejection back. */
export function reopenProposals(concepts: SeenConcept[]): Promise<{ revisions: SeenConcept[] }> {
  return decide("reopen", { concepts });
}

/** The answer is the concept merged, at the revision by which the merge is taken back. */
export function mergeConcept(concept: SeenConcept, target: string): Promise<Concept> {
  return decide("merge", { concept, target });
}

/** `keeping`: confirmed competencies that go on naming the concept merged into. */
export function undoMerge(concept: SeenConcept): Promise<{ concept: Concept; keeping: ConceptBrief[] }> {
  return decide("undo-merge", { concept });
}

/** Changes the fields named; one not named stays. */
export function changeConcept(id: string, revision: number, fields: Partial<ConceptFields>): Promise<Concept> {
  return apiFetch<Concept>(`/api/v1/concepts/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify({ revision, ...fields }),
  });
}
