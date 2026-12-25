// The works documents are editions of (backend app/api/works.py): looked up by their title.
import type { DocumentWork } from "./documents";
import { apiFetch } from "./http";

export interface FoundWorks {
  /** By title. */
  works: DocumentWork[];
  /** There are more than these. */
  truncated: boolean;
}

/** The works whose title holds `words`, at most `limit` (the server's most: 50). */
export function findWorks(words: string, limit: number): Promise<FoundWorks> {
  return apiFetch<FoundWorks>(`/api/v1/works?${new URLSearchParams({ q: words, limit: String(limit) })}`);
}
