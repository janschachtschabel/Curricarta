// The review statuses of nodes and statements (cv:ReviewStatuses, backend ontology/ontologie/cur-vokabular.ttl):
// proposed until an editor confirms or rejects a row; the tree shows them in words and as a tone.
import type { ReviewStatus } from "@/api";
import { messages, t } from "@/i18n/de";
import { word } from "@/registerWords";
import { isEditor } from "@/session";

export const CV = "https://w3id.org/wlo/curriculum/vocab#";

export type { ReviewStatus };

// the statuses as the API names them, in the order they are offered
export const REVIEW_STATUSES: readonly ReviewStatus[] = ["proposed", "confirmed", "rejected"];

/** The tone of a status badge (style.css, .status-badge): never the only sign, its word stands beside it. */
export const REVIEW_TONES: Record<ReviewStatus, "neutral" | "success" | "error"> = {
  proposed: "neutral",
  confirmed: "success",
  rejected: "error",
};

export function statusIri(status: ReviewStatus): string {
  return `${CV}rev_${status}`;
}

/** The status an IRI names; none for one the vocabulary does not hold. */
export function statusOf(iri: string): ReviewStatus | null {
  return REVIEW_STATUSES.find((status) => statusIri(status) === iri) ?? null;
}

/** The status as who judges is offered it, and told once it is set. */
export function judgedWord(status: ReviewStatus): string {
  return messages.documents.tree.statuses[status];
}

/**
 * The status in words, as a row is read; one the vocabulary does not hold as it is. "Vorgeschlagen" is the editors' word, who judge a
 * proposal: to anybody else it read as if the curriculum were one, and a row is said not to be checked yet.
 */
export function statusWord(iri: string): string {
  if (iri === statusIri("proposed") && !isEditor()) return t("documents.tree.unchecked");
  return word(messages.documents.tree.statuses, statusOf(iri) ?? iri);
}
