// The way back to the page of curricula (plan M4v A7; DocumentsView.vue). By a page's own link it leads to the list
// with its filter as the account had it last. By the browser's it leads as far down as it was left: the row gone to
// and how many were shown stand in the browser's history with the list's own entry, no matter of the address, which
// may be shared (as alignmentPlace.ts).
import type { HistoryState, RouteLocationRaw, Router } from "vue-router";

import { session } from "@/session";

/** The list's address as last shown, and to whom: kept as long as the app is open. */
let kept: { account: string | undefined; path: string } | null = null;

export function keepCurricula(path: string): void {
  kept = { account: session.value?.id, path };
}

/** To the list as it was filtered; after a reload as the entry before in the history names it, else to all. */
export function curriculaBack(router: Router): RouteLocationRaw {
  if (kept && kept.account === session.value?.id) return kept.path;
  const back = router.options.history.state.back;
  const left = typeof back === "string" ? router.resolve(back) : null;
  return left?.name === "documents" ? left.fullPath : { name: "documents" };
}

export interface LeftCurriculum {
  id: string;
  /** How many rows were shown. */
  shown: number;
}

const LEFT = "curriculumRow";

/** Before the router moves on: it takes the entry's state along as it finds it. */
export function leaveBy(left: LeftCurriculum): void {
  window.history.replaceState({ ...window.history.state, [LEFT]: { ...left } }, "");
}

/** Where the list was left, told once: a reload later begins at its start. */
export function takeLeft(): LeftCurriculum | null {
  const state = window.history.state as HistoryState | null;
  const left = state?.[LEFT];
  if (typeof left !== "object" || left === null || Array.isArray(left)) return null;
  window.history.replaceState({ ...state, [LEFT]: undefined }, "");
  const { id, shown } = left as Record<string, unknown>;
  return typeof id === "string" && Number.isInteger(shown) ? { id, shown: Number(shown) } : null;
}
