// The concepts documents speak of (plan M3b F2; backend app/api/concepts.py): as another row names one, and looked up
// by their names.
import { apiFetch } from "./http";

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
  /** The label's language (BCP 47). The routes do not name it yet: unmarked then, as the page's own. */
  language?: string;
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
