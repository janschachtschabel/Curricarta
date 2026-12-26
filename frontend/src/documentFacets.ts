// What a curriculum of a document is counted by on the map, as its form holds it (plan M4 A4; DocumentFacetsForm.vue):
// only what was changed is sent, with the revision it was shown at.
import type { DocumentFacets, DocumentFacetsGiven, GradeSpan, SchoolStage } from "@/api";
import { t } from "@/i18n/de";

/** The grades as the form's two fields say them, empty for none. */
export interface FacetsDraft {
  subject: string;
  from: string;
  to: string;
  forms: string[];
  stages: SchoolStage[];
}

export function draftOf({ subject, grades, school_forms, stages }: DocumentFacets): FacetsDraft {
  return {
    subject: subject ?? "",
    from: grades ? String(grades.grade_from) : "",
    to: grades ? String(grades.grade_to) : "",
    forms: [...school_forms],
    stages: [...stages],
  };
}

/** Both grades or none, the first not above the last. */
export const spanOk = ({ from, to }: FacetsDraft): boolean => (from === "") === (to === "") && Number(from) <= Number(to);

const same = (one: readonly string[], other: readonly string[]): boolean => one.length === other.length && one.every((value) => other.includes(value));
const sameSpan = (one: FacetsDraft, other: FacetsDraft): boolean => one.from === other.from && one.to === other.to;

/** What the draft changes of `facets`; null where that is nothing. */
export function changesOf(facets: DocumentFacets, draft: FacetsDraft): DocumentFacetsGiven | null {
  const before = draftOf(facets);
  const given: DocumentFacetsGiven = {
    revision: facets.revision,
    ...(draft.subject !== before.subject && { subject: draft.subject || "none" }),
    ...(!sameSpan(draft, before) && { grades: draft.from === "" ? "none" : { grade_from: Number(draft.from), grade_to: Number(draft.to) } }),
    ...(!same(draft.forms, before.forms) && { school_forms: draft.forms }),
    ...(!same(draft.stages, before.stages) && { stages: draft.stages }),
  };
  return Object.keys(given).length > 1 ? given : null;
}

/** What was changed of `before`, over what another set meanwhile. */
export function carriedOver(draft: FacetsDraft, before: DocumentFacets, now: DocumentFacets): FacetsDraft {
  const [was, is] = [draftOf(before), draftOf(now)];
  const { from, to } = sameSpan(draft, was) ? is : draft;
  return {
    subject: draft.subject === was.subject ? is.subject : draft.subject,
    from,
    to,
    forms: same(draft.forms, was.forms) ? is.forms : draft.forms,
    stages: same(draft.stages, was.stages) ? is.stages : draft.stages,
  };
}

const BASES = [
  ["subject", "subject_basis"],
  ["grades", "grades_basis"],
  ["school_forms", "forms_basis"],
  ["stages", "stages_basis"],
] as const;

/** What gives every fact a person set back to the rules; null where none was. */
export function givenBack(facets: DocumentFacets): DocumentFacetsGiven | null {
  const byHand = BASES.filter(([, basis]) => facets[basis] === "human").map(([fact]) => [fact, null]);
  return byHand.length ? { revision: facets.revision, ...Object.fromEntries(byHand) } : null;
}

/** Grade 0 is the time before school. */
export function gradesText(grades: GradeSpan | null): string {
  if (!grades) return t("documents.page.counted.unknown");
  const { grade_from: from, grade_to: to } = grades;
  if (to === 0) return t("documents.page.counted.beforeSchool");
  if (from === 0) return t("documents.page.counted.fromBeforeSchool", { to });
  return from === to ? t("documents.page.counted.oneGrade", { from }) : t("documents.page.counted.grades", { from, to });
}
