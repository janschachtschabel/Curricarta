// What a search answers, with invented curricula (backend app/api/search.py).
import type { FoundDocument, SearchPage, SearchPiece, SectionHit } from "@/api";

/** "Sie beschreiben die [Brechung] des Lichts." as pieces: what stands in brackets was found. */
export function pieces(text: string): SearchPiece[] {
  return text
    .split(/[[\]]/)
    .map((part, at) => ({ text: part, hit: at % 2 === 1 }))
    .filter((one) => one.text);
}

export function sectionHit(node_id: string, title = "Optik", excerpt = "Sie beschreiben die [Brechung] des Lichts."): SectionHit {
  return { node_id, title: pieces(title), excerpt: pieces(excerpt) };
}

export function foundDocument(id: string, title: string | null = "Lehrplan Physik", changes: Partial<FoundDocument> = {}): FoundDocument {
  return {
    id,
    title,
    regions: ["DE-NW"],
    sector: "school",
    issuer: "Ministerium",
    edition: "2024",
    revision: 1,
    state: "published",
    superseded: false,
    newer_revision: null,
    wording_searched: true,
    sections: 1,
    first: [sectionHit(`${id}-n1`)],
    ...changes,
  };
}

export function searchPage(documents: FoundDocument[] = [], changes: Partial<SearchPage> = {}): SearchPage {
  return {
    documents,
    total_documents: documents.length,
    searched_whole: 31,
    searched_titles: 112,
    not_searchable: 0,
    drafts_left_out: 0,
    limit: 20,
    offset: 0,
    ...changes,
  };
}
