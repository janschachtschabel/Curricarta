// A document's interpretation (plan M3b F2): its start and how far it has come (backend app/api/interpretation.py),
// and what was read of one statement or one node, reviewed and linked to concepts (interpretation_rows.py). It lies
// beside the document: a frozen one's is read and reviewed too, and so while the service's switch is off.
import type { ConceptBrief } from "./concepts";
import { apiFetch } from "./http";
import type { Job, JobStatus } from "./jobs";
import type { ReviewedRevision, ReviewStatus } from "./tree";

/** Why nobody may start it now: the code a start is refused with. */
export type InterpretationClosed = "interpretation_locked" | "not_interpretable" | "not_checked";

/** The step of the chain that waits or runs, else the one that ended last. */
export interface InterpretationStep {
  /** `interpret.run`, `embed.run`, `interpret.link`, `embed.run` once more. */
  kind: string;
  status: JobStatus;
  error_code: string | null;
  /** To who may follow and cancel it - the document's owner, an admin -; else none. */
  job_id: string | null;
  created_at: string;
}

/** The document's statements by how they stand. */
export interface StatementCounts {
  /** As they read now. */
  decomposed: number;
  /** What a start asks for. */
  due: number;
  /** The model's answer cut at its cap; a start leaves them out. */
  cut: number;
  /** The model's answer never in form; a start leaves them out. */
  unformed: number;
  /** Too long for the model's window in the last run. */
  too_long: number;
  /** With a decomposition or a link of another wording, not rejected. */
  stale: number;
  /** With a decomposition or a link nobody decided on. */
  unreviewed: number;
}

/** The nodes by the concepts their titles are linked to, as the statements by theirs. */
export type TitleCounts = Pick<StatementCounts, "stale" | "unreviewed">;

/** What a row is still to be seen to for: a decision, another wording since, no answer of the model. */
export type NextKind = "unreviewed" | "stale" | "held";

/** The next row of a kind in the tree's order; none of it where none is left in that direction. */
export interface NextRow {
  kind: "statement" | "node" | null;
  id: string | null;
  /** Among those of the kind there are now, from 1. */
  position: number | null;
  /** Statements and titles, as the status counts them; 0 once all are seen to. */
  total: number;
}

/** The last run of a part of the interpretation. */
export interface InterpretationRun {
  part: "decompose" | "link";
  outcome: string | null;
  started_at: string;
  finished_at: string | null;
  /** By what became of the statements, or of the texts to link. */
  counts: Record<string, number>;
}

export interface Interpretation {
  /** The service's switch. */
  enabled: boolean;
  closed: InterpretationClosed | null;
  /** None before the first start. */
  step: InterpretationStep | null;
  statements: StatementCounts;
  titles: TitleCounts;
  runs: InterpretationRun[];
}

/** How sure the pipeline is, as a step: no measurement stands behind a number. */
export type Confidence = "high" | "middle" | "low";

/** What a decomposition says that its statement's wording does not. */
export type BackCheck = "object_not_verbatim" | "action_not_verbatim" | "part_not_verbatim" | "lemma_unknown";

interface InterpretedRow {
  id: string;
  /** The token of its next change. */
  revision: number;
  /** A concept of cv:Origins. */
  origin: string;
  /** A concept of cv:ReviewStatuses. */
  review_status: string;
  /** None of a person's choice. */
  confidence: Confidence | null;
  /** Read from another wording than there is now. */
  stale: boolean;
  /** False once its statement or node is rejected, of another kind or addressed to no learners. */
  applies: boolean;
}

/** The link of a node, a statement or a decomposition to a concept. */
export interface ConceptLink extends InterpretedRow {
  /** `inArea` of a node alone, by the area its title names. */
  relation: "mentions" | "expresses" | "inArea";
  concept: ConceptBrief;
  /** The words that name it. */
  mention_text: string | null;
  method: string;
}

/** One action a statement asks for, in its own words; the lists' values by their IRIs. */
export interface Decomposition extends InterpretedRow {
  /** None, as the other texts, where the wording is withheld. */
  action_text: string | null;
  operator_iri: string | null;
  object_text: string | null;
  condition_text: string | null;
  quality_criterion: string | null;
  development_qualifier: string | null;
  autonomy: string | null;
  knowledge_type: string | null;
  competence_dimension: string | null;
  checks: BackCheck[];
  links: ConceptLink[];
}

export interface StatementInterpretation {
  statement_id: string;
  decompositions: Decomposition[];
  /** Of the statement itself, as of one that names content. */
  links: ConceptLink[];
  /** Each value of a list named above by its German label. */
  labels: Record<string, string>;
}

export interface NodeInterpretation {
  node_id: string;
  /** What its title names. */
  links: ConceptLink[];
}

/** What a link is of. */
export interface LinkHolder {
  kind: "node" | "statement" | "decomposition";
  id: string;
}

/** A decomposition or a link a review names, at the revision it was read at. */
export interface InterpretationItem {
  kind: "decomposition" | "concept_link";
  id: string;
  revision: number;
}

/**
 * Start the document's interpretation, or be given the step that waits or runs. 403 `no_budget`, `not_owner`,
 * `file_hidden`; 409 `interpretation_locked`, `not_checked`, `not_interpretable`, `job_open` (a repair waits or runs); 429
 * `too_many_jobs`, `too_many_starts`.
 */
export function startInterpretation(documentId: string): Promise<Job> {
  return apiFetch<Job>(path(documentId), { method: "POST" });
}

/** How far it has come; 403 `file_hidden`, 404 `no_document`. */
export function getInterpretation(documentId: string): Promise<Interpretation> {
  return apiFetch<Interpretation>(path(documentId));
}

/** The next row of the kind after the statement or node `after`, the first without; 404 `no_statement`: it is gone. */
export function getNextInterpretation(documentId: string, kind: NextKind, after: string | null): Promise<NextRow> {
  const query = new URLSearchParams({ kind, ...(after === null ? {} : { after }) });
  return apiFetch<NextRow>(`${path(documentId)}/next?${query.toString()}`);
}

/** What was read of a statement; 403 `file_hidden`, 404 `no_document`, `no_statement`. */
export function getStatementInterpretation(documentId: string, statementId: string): Promise<StatementInterpretation> {
  return apiFetch<StatementInterpretation>(`${path(documentId)}/statements/${encodeURIComponent(statementId)}`);
}

/** What a node's title is linked to; 403 `file_hidden`, 404 `no_document`, `no_node`. */
export function getNodeInterpretation(documentId: string, nodeId: string): Promise<NodeInterpretation> {
  return apiFetch<NodeInterpretation>(`${path(documentId)}/nodes/${encodeURIComponent(nodeId)}`);
}

/** Set the review status of the rows named, all or none; 409 `stale_revision` (details.stale). */
export function reviewInterpretation(
  documentId: string,
  status: ReviewStatus,
  items: InterpretationItem[],
): Promise<{ revisions: ReviewedRevision[] }> {
  return apiFetch<{ revisions: ReviewedRevision[] }>(`${path(documentId)}/review`, {
    method: "POST",
    body: JSON.stringify({ status, items }),
  });
}

/**
 * Link `holder` to a concept a person chose, confirmed at once, in place of the link `replaces`, which is rejected; the
 * link's id. A link to that concept already decided on has to be the one `replaces` names. 404 `no_concept`,
 * `no_link`; 409 `stale_revision`, `concept_decided`, `holder_unfit`, `link_unfit`.
 */
export function linkConcept(
  documentId: string,
  holder: LinkHolder,
  conceptId: string,
  replaces: { id: string; revision: number } | null,
): Promise<{ id: string }> {
  return apiFetch<{ id: string }>(`${path(documentId)}/links`, {
    method: "PUT",
    body: JSON.stringify({ holder, concept_id: conceptId, replaces }),
  });
}

/**
 * Link `holder` to the content `label` names - proposed in the document where there is none -, confirmed at once, in
 * place of the link `replaces`, which is rejected; the link's id. A label that ends in "(…)" says a qualifier too. Sent
 * again it is the same link. 409 `label_taken` (details.concepts: those it may mean, one or more), `concept_decided`
 * (the editors rejected it), `stale_revision` (details.stale), `holder_unfit`; 404 `no_link`; 422 `invalid_field`.
 */
export function proposeConcept(
  documentId: string,
  holder: LinkHolder,
  label: string,
  replaces: { id: string; revision: number } | null,
): Promise<{ id: string }> {
  return apiFetch<{ id: string }>(`${path(documentId)}/concepts`, {
    method: "POST",
    body: JSON.stringify({ holder, label, replaces }),
  });
}

function path(documentId: string): string {
  return `/api/v1/documents/${encodeURIComponent(documentId)}/interpretation`;
}
