import type { Coverage, CoverageCell, CoverageLine, DocumentFacets, KnownPlan } from "@/api";

export function cellOf(region: string, changes: Partial<CoverageCell> = {}): CoverageCell {
  return { region, here: 0, older: 0, register: "none", ...changes };
}

/** A line of the table: what a country holds, one curriculum in each cell counted once. */
export function lineOf(subject: string | null, cells: CoverageCell[], changes: Partial<CoverageLine> = {}): CoverageLine {
  return { subject, here: cells.reduce((sum, { here }) => sum + here, 0), older: cells.reduce((sum, { older }) => sum + older, 0), cells, ...changes };
}

export function coverageOf(lines: CoverageLine[], changes: Partial<Coverage> = {}): Coverage {
  return {
    sector: "school",
    as_of: "2026-12-26T13:05:00Z",
    total: lines.reduce((sum, { here }) => sum + here, 0),
    older: lines.reduce((sum, { older }) => sum + older, 0),
    lines,
    without_subject: 0,
    without_stage: null,
    without_school_form: null,
    not_counted: 0,
    older_rules: 0,
    ...changes,
  };
}

export function knownPlan(id: string, changes: Partial<KnownPlan> = {}): KnownPlan {
  return {
    id,
    title: `Rahmenplan ${id}`,
    country: "DE-BY",
    url: `https://example.org/plan/${id}`,
    register_status: "unchecked",
    subjects: ["physik"],
    ...changes,
  };
}

export function facetsOf(changes: Partial<DocumentFacets> = {}): DocumentFacets {
  return {
    specification_id: "sp1",
    revision: 1,
    subject: "physik",
    subject_basis: "wording",
    grades: { grade_from: 5, grade_to: 9 },
    grades_basis: "wording",
    stages: ["lower_secondary"],
    stages_basis: "wording",
    school_forms: ["gymnasium"],
    forms_basis: "wording",
    disagrees: [],
    ...changes,
  };
}
