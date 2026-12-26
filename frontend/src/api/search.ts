// The search in the wording of curricula (backend app/api/search.py; plan M4 A5). The term goes in the body, into no
// address, so no log of a server on the way holds it - but where somebody follows the link to "Lehrpläne" after an
// answer without a hit, which searches titles by an address (SearchView.vue).
import type { Outdated } from "./documents";
import { apiFetch } from "./http";

/** A part of a text, never markup: `hit` where it is a word that was searched for. */
export interface SearchPiece {
  text: string;
  hit: boolean;
}

/** A section of a document that holds every word. */
export interface SectionHit {
  node_id: string;
  /** Empty where the document names none. */
  title: SearchPiece[];
  /** Of its wording; empty where the title alone holds the words, or is all that is told. */
  excerpt: SearchPiece[];
}

export interface FoundDocument extends Outdated {
  id: string;
  title: string | null;
  regions: string[];
  sector: string | null;
  issuer: string | null;
  edition: string | null;
  revision: number;
  /** A draft and a frozen one are the caller's own, which others do not see. */
  state: "draft" | "frozen" | "published";
  /** False: the titles of its sections alone were searched. */
  wording_searched: boolean;
  /** How many sections hold every word. */
  sections: number;
  /** Three of them at most. */
  first: SectionHit[];
}

export interface SearchPage {
  documents: FoundDocument[];
  total_documents: number;
  /** Of the documents the caller may search and the filters leave: how many by their wording, how many by titles. */
  searched_whole: number;
  searched_titles: number;
  /** Not yet: their words are still to be written. */
  not_searchable: number;
  /** Of the caller's own: the ten changed last, up to an amount of text, are searched. */
  drafts_left_out: number;
  limit: number;
  offset: number;
}

export interface SearchFor {
  q: string;
  region?: string;
  sector?: string;
  subject?: string;
  stage?: string;
  mine?: boolean;
}

/** The most documents one answer holds. */
export const MOST_FOUND_DOCUMENTS = 50;

/** 422 `only_stop_words`: the term holds no word to search for; 429 `too_many_searches`; 503 `search_too_long`. */
export function searchWording(asked: SearchFor, { limit = 20, offset = 0 }: { limit?: number; offset?: number } = {}): Promise<SearchPage> {
  return apiFetch<SearchPage>("/api/v1/search", { method: "POST", body: JSON.stringify({ ...asked, limit, offset }) });
}
