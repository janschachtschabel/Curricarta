// The search in the wording as it was left (plan M4 A5; SearchView.vue): what was searched for stands in the
// browser's history with the page's own entry, so the way back and a reload find it - and in no address, which may be
// shared and which servers write down. One exception: the link to "Lehrpläne" after an answer without a hit
// (SearchView.vue) carries the words, as that page's own search does. Told to the account alone that searched: another may sign in in the same tab.
import type { Sector } from "@/api";
import { SECTORS } from "@/curriculumFilters";
import { SCHOOL_STAGES, SUBJECT_LINES } from "@/holdingsFilters";
import { COUNTRIES, searchOf } from "@/registerFilters";
import { session } from "@/session";

export interface SearchAsked {
  q: string;
  /** Empty for every Land. */
  region: string;
  sector: Sector | "";
  /** Both of school alone; empty for every one. */
  subject: string;
  stage: string;
  mine: boolean;
}

/** Whether subject and stage are offered: a curriculum of another sector is told by neither. */
export const ofSchool = (sector: Sector | ""): boolean => sector === "" || sector === "school";

const LEFT = "wordingSearch";

/** `shown`: how many documents the page shows. */
export function keepSearch(asked: SearchAsked, shown: number): void {
  const left = { ...asked, shown, account: session.value?.id ?? "" };
  window.history.replaceState({ ...window.history.state, [LEFT]: left }, "");
}

const stateNow = () => window.history.state as Record<string, unknown> | null;

/** Left by the link of this hit (HitList.vue), before the router moves on. Told once: the next search is kept without. */
export function leaveSearch(hit: string): void {
  const state = stateNow();
  window.history.replaceState({ ...state, [LEFT]: { ...(state?.[LEFT] as object | undefined), hit } }, "");
}

/** What was searched for as the page was left, read as a stranger's words are; null for none. */
export function searchLeft(): { asked: SearchAsked; shown: number; hit: string } | null {
  const left = stateNow()?.[LEFT];
  if (typeof left !== "object" || left === null) return null;
  const { q, region, sector: before, subject, stage, mine, shown, account, hit } = left as Record<string, unknown>;
  if (typeof q !== "string" || !searchOf(q) || account !== session.value?.id) return null;
  const sector = SECTORS.find((one) => one === before) ?? "";
  return {
    asked: {
      q: searchOf(q),
      region: COUNTRIES.find((one) => one === region) ?? "",
      sector,
      subject: (ofSchool(sector) && SUBJECT_LINES.find((one) => one === subject)) || "",
      stage: (ofSchool(sector) && SCHOOL_STAGES.find((one) => one === stage)) || "",
      mine: mine === true,
    },
    shown: Number.isInteger(shown) ? Number(shown) : 0,
    hit: typeof hit === "string" ? hit : "",
  };
}
