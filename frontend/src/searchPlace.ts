// The search in the wording as it was left (plan M4 A5; SearchView.vue): what was searched for stands in the
// browser's history with the page's own entry, so the way back and a reload find it - and in no address, which may be
// shared and which servers write down. Told to the account alone that searched: another may sign in in the same tab.
import type { Sector } from "@/api";
import { SECTORS } from "@/curriculumFilters";
import { COUNTRIES, searchOf } from "@/registerFilters";
import { session } from "@/session";

export interface SearchAsked {
  q: string;
  /** Empty for every Land. */
  region: string;
  sector: Sector | "";
  mine: boolean;
}

const LEFT = "wordingSearch";

/** `shown`: how many documents the page shows. */
export function keepSearch(asked: SearchAsked, shown: number): void {
  const left = { ...asked, shown, account: session.value?.id ?? "" };
  window.history.replaceState({ ...window.history.state, [LEFT]: left }, "");
}

/** What was searched for as the page was left, read as a stranger's words are; null for none. */
export function searchLeft(): { asked: SearchAsked; shown: number } | null {
  const left = (window.history.state as Record<string, unknown> | null)?.[LEFT];
  if (typeof left !== "object" || left === null) return null;
  const { q, region, sector, mine, shown, account } = left as Record<string, unknown>;
  if (typeof q !== "string" || !searchOf(q) || account !== session.value?.id) return null;
  return {
    asked: {
      q: searchOf(q),
      region: COUNTRIES.find((one) => one === region) ?? "",
      sector: SECTORS.find((one) => one === sector) ?? "",
      mine: mine === true,
    },
    shown: Number.isInteger(shown) ? Number(shown) : 0,
  };
}
