// What a curriculum is counted by, set by hand in the editors' list (plan M4 A2; SettlingFacets.vue): only what was
// changed is sent, with the revision it was shown at. Saved at once and by itself, no part of a pass: another subject
// makes another proposal, which the editor is to see before the row is chosen.
import { setFacets, type FacetsGiven, type SchoolStage, type SettlingFacets } from "@/api";
import { t } from "@/i18n/de";
import { forSure, rowNow, Stopped, type RowEnd } from "@/settlingSteps";

/** As the form holds it; the grades as its two fields say them, empty for none. */
export interface FacetsDraft {
  subject: string;
  from: string;
  to: string;
  forms: string[];
  stages: SchoolStage[];
}

export function facetsDraftOf({ subject, grades, school_forms, stages }: SettlingFacets): FacetsDraft {
  return {
    subject: subject ?? "",
    from: grades ? String(grades.grade_from) : "",
    to: grades ? String(grades.grade_to) : "",
    forms: [...school_forms],
    stages: [...stages],
  };
}

/** Both grades or none, the first not above the last. */
export function spanOk({ from, to }: FacetsDraft): boolean {
  return (from === "") === (to === "") && Number(from) <= Number(to);
}

const same = (one: readonly string[], other: readonly string[]): boolean => one.length === other.length && one.every((value) => other.includes(value));

/** What the draft changes; null where that is nothing. */
export function facetsToSend(facet: SettlingFacets, draft: FacetsDraft): FacetsGiven | null {
  const before = facetsDraftOf(facet);
  const given: Omit<FacetsGiven, "revision"> = {};
  if (draft.subject !== before.subject) given.subject = draft.subject || "none";
  if (draft.from !== before.from || draft.to !== before.to) {
    given.grades = draft.from === "" ? "none" : { grade_from: Number(draft.from), grade_to: Number(draft.to) };
  }
  if (!same(draft.forms, before.forms)) given.school_forms = draft.forms;
  if (!same(draft.stages, before.stages)) given.stages = draft.stages;
  return Object.keys(given).length ? { revision: facet.revision, ...given } : null;
}

/** What the editor changed of `before`, over what another set meanwhile: that alone is sent again. */
export function carriedOver(draft: FacetsDraft, before: SettlingFacets, now: SettlingFacets): FacetsDraft {
  const [was, is] = [facetsDraftOf(before), facetsDraftOf(now)];
  const grades = draft.from !== was.from || draft.to !== was.to ? draft : is;
  return {
    subject: draft.subject !== was.subject ? draft.subject : is.subject,
    from: grades.from,
    to: grades.to,
    forms: same(draft.forms, was.forms) ? is.forms : draft.forms,
    stages: same(draft.stages, was.stages) ? is.stages : draft.stages,
  };
}

const BY_HAND = [
  ["subject", "subject_basis"],
  ["grades", "grades_basis"],
  ["school_forms", "forms_basis"],
  ["stages", "stages_basis"],
] as const;

/** The facts a person set. */
export function byHand(facet: SettlingFacets): (typeof BY_HAND)[number][0][] {
  return BY_HAND.filter(([, basis]) => facet[basis] === "human").map(([fact]) => fact);
}

/** Gives all of them back to the rules. */
export function givenBack(facet: SettlingFacets): FacetsGiven {
  return { revision: facet.revision, ...Object.fromEntries(byHand(facet).map((fact) => [fact, null])) };
}

function isGiven(now: SettlingFacets, given: FacetsGiven): boolean {
  const set = byHand(now);
  const subject = given.subject === "none" ? null : given.subject;
  if (given.subject !== undefined && (given.subject === null ? set.includes("subject") : now.subject !== subject)) return false;
  if (given.grades !== undefined) {
    if (given.grades === null ? set.includes("grades") : false) return false;
    const wanted = given.grades === "none" ? null : given.grades;
    if (given.grades !== null && (now.grades?.grade_from !== wanted?.grade_from || now.grades?.grade_to !== wanted?.grade_to)) return false;
  }
  if (given.school_forms !== undefined && (given.school_forms === null ? set.includes("school_forms") : !same(now.school_forms, given.school_forms))) return false;
  return given.stages === undefined || (given.stages === null ? !set.includes("stages") : same(now.stages, given.stages));
}

export async function saveFacets(documentId: string, facet: SettlingFacets, given: FacetsGiven): Promise<RowEnd> {
  const id = facet.specification_id;
  try {
    await forSure<true>(
      async () => {
        await setFacets(documentId, id, given);
        return true;
      },
      async () => {
        const now = (await rowNow(documentId))?.facets.find((one) => one.specification_id === id);
        if (now && now.revision !== facet.revision && isGiven(now, given)) return { made: true };
        return now?.revision === facet.revision ? "not" : "changed";
      },
      t("settling.facets.saveFailed"),
    );
    return { end: "done" };
  } catch (error) {
    if (error instanceof Stopped) return error.why;
    throw error;
  }
}
