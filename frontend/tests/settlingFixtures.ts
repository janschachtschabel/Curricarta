// The rows of the editors' list, "Freigabe in Reihe", as the server gives them; every curriculum is invented.
import type { DocumentFacets, SettlingPage, SettlingProposal, SettlingRow, SettlingWork } from "@/api";

export const NEW_WORK: SettlingWork = { id: null, title: "Physik Gymnasium 5-10", region: "DE-NW", short_title: "physik-gymnasium-5-10" };
export const KNOWN_WORK: SettlingWork = { id: "w9", title: "Physik", region: "DE-NW", short_title: "physik-gymnasium-7-10" };

export function facetsOf(changes: Partial<DocumentFacets> = {}): DocumentFacets {
  return {
    specification_id: "spec1",
    revision: 1,
    subject: "physik",
    subject_basis: "wording",
    grades: { grade_from: 5, grade_to: 10 },
    grades_basis: "wording",
    stages: ["lower_secondary"],
    stages_basis: "wording",
    school_forms: ["gymnasium"],
    forms_basis: "wording",
    disagrees: [],
    ...changes,
  };
}

export function proposalOf(changes: Partial<SettlingProposal> = {}): SettlingProposal {
  return { work: NEW_WORK, issuer: null, edition: "2019", unsure: [], similar_works: [], same_work: [], unfinished_work: null, ...changes };
}

/** A row ready to be frozen. */
export function rowOf(id: string, changes: Partial<SettlingRow> = {}): SettlingRow {
  return {
    id,
    source_id: `s-${id}`,
    title: `Lehrplan ${id}`,
    sector: "school",
    regions: ["DE-NW"],
    state: "ready",
    missing: [],
    violations: 0,
    rights_status: "amtlich",
    checked_run: `x5-${id}`,
    check_failed: null,
    statements: { looked_at: 40, all: 40 },
    later_revision: null,
    withdrawn_at: null,
    named: false,
    revision: 1,
    work: { id: `w-${id}`, title: `Werk ${id}`, region: "DE-NW", short_title: `werk-${id}`, iri: null },
    issuer: "Ministerium für Beispiele",
    edition: "2019",
    valid_from: "2019-08-01",
    issued: null,
    facets: [facetsOf()],
    disagrees: [],
    at_odds: [],
    other_editions: [],
    proposal: null,
    ...changes,
  };
}

/** A row whose work is of another country than it is itself. */
export const elsewhereOf = (id: string, changes: Partial<SettlingRow> = {}): SettlingRow =>
  rowOf(id, { regions: ["DE-BY"], at_odds: ["work_region"], proposal: proposalOf({ work: { ...NEW_WORK, region: "DE-BY" }, edition: null }), ...changes });

/** A row that lacks its work, issuer and edition: a new work and the edition are proposed. */
export function gapsOf(id: string, changes: Partial<SettlingRow> = {}): SettlingRow {
  return rowOf(id, {
    state: "gaps",
    missing: ["work", "issuer", "edition"],
    work: null,
    issuer: null,
    edition: null,
    proposal: proposalOf(),
    ...changes,
  });
}

export function pageOf(entries: SettlingRow[], changes: Partial<SettlingPage> = {}): SettlingPage {
  return { entries, total: entries.length, limit: 50, offset: 0, counts: null, iri_base: true, ...changes };
}

/** How many there are of each state, as the server counts the whole list. */
export function countsOf(rows: SettlingRow[]): NonNullable<SettlingPage["counts"]> {
  const counts = { gaps: 0, check_owed: 0, checking: 0, violations: 0, ready: 0, frozen: 0 };
  for (const { state } of rows) counts[state] += 1;
  return counts;
}
