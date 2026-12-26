import type { CurriculumDocument } from "@/api";

/** A document as the server gives it: the caller's own draft, never frozen, no work or IRI yet. */
export function documentOf(changes: Partial<CurriculumDocument> = {}): CurriculumDocument {
  return {
    id: "d1",
    source_id: "s1",
    conversion_id: "c1",
    own: true,
    may_edit: true,
    may_withdraw: false,
    wording: "full",
    title: "Lehrplan Physik",
    document_type_iri: null,
    sector: "school",
    regions: ["DE-NW"],
    issuer: null,
    edition: null,
    work: null,
    at_odds: [],
    iri: null,
    revision: 1,
    frozen_at: null,
    published_at: null,
    origin_url: null,
    copy_of: null,
    supersedes: null,
    superseded: false,
    newer_revision: null,
    current: null,
    created_at: "2026-10-29T10:00:00Z",
    extraction: null,
    checked_run: "x5-1",
    mem: null,
    ...changes,
  };
}
