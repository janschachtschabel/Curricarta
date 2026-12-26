// What a curriculum of a document is counted by, as its form holds it at the document and in the editors' list (plan M4
// A2, A4; DocumentFacetsForm.vue): only what was changed is sent, with the revision it was shown at. Saved at once and
// by itself, no part of a pass: another subject makes another proposal, which the editor is to see first.
import { getDocumentFacets, setDocumentFacets, type DocumentFacets, type DocumentFacetsGiven, type GradeSpan, type SchoolStage } from "@/api";
import { t } from "@/i18n/de";
import { forSure, Stopped, type RowStop } from "@/settlingSteps";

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

/** The facts a person set. */
export function byHand(facets: DocumentFacets): (typeof BASES)[number][0][] {
  return BASES.filter(([, basis]) => facets[basis] === "human").map(([fact]) => fact);
}

/** Gives all of them back to the rules. */
export function givenBack(facets: DocumentFacets): DocumentFacetsGiven {
  return { revision: facets.revision, ...Object.fromEntries(byHand(facets).map((fact) => [fact, null])) };
}

/** Of a list, or the grades: as given, or by hand no more where given back. */
function stands<T>(given: T | null | undefined, isByHand: boolean, asGiven: (value: T) => boolean): boolean {
  if (given === undefined) return true;
  return given === null ? !isByHand : asGiven(given);
}

function isGiven(now: DocumentFacets, given: DocumentFacetsGiven): boolean {
  const set = byHand(now);
  return (
    stands(given.subject, set.includes("subject"), (subject) => now.subject === (subject === "none" ? null : subject)) &&
    stands(given.grades, set.includes("grades"), (grades) => {
      const wanted = grades === "none" ? null : grades;
      return now.grades?.grade_from === wanted?.grade_from && now.grades?.grade_to === wanted?.grade_to;
    }) &&
    stands(given.school_forms, set.includes("school_forms"), (forms) => same(now.school_forms, forms)) &&
    stands(given.stages, set.includes("stages"), (stages) => same(now.stages, stages))
  );
}

/** The facts as they stand once saved, or why they are not; a lost answer is settled by reading them. */
export async function saveFacets(documentId: string, facets: DocumentFacets, given: DocumentFacetsGiven): Promise<DocumentFacets | RowStop> {
  const id = facets.specification_id;
  try {
    return await forSure<DocumentFacets>(
      () => setDocumentFacets(documentId, id, given),
      async () => {
        const now = (await getDocumentFacets(documentId)).find((one) => one.specification_id === id);
        if (now && now.revision !== facets.revision && isGiven(now, given)) return { made: now };
        return now?.revision === facets.revision ? "not" : "changed";
      },
      t("facets.saveFailed"),
    );
  } catch (error) {
    if (error instanceof Stopped) return error.why;
    throw error;
  }
}

/** Grade 0 is the time before school. */
export function gradesText(grades: GradeSpan | null): string {
  if (!grades) return t("facets.unknown");
  const { grade_from: from, grade_to: to } = grades;
  if (to === 0) return t("facets.beforeSchool");
  if (from === 0) return t("facets.fromBeforeSchool", { to });
  return from === to ? t("facets.oneGrade", { from }) : t("facets.grades", { from, to });
}
