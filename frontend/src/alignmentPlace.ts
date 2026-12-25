// Where the editors' review of alignments stands, as its address says (plan M3d A3; AlignmentReviewView.vue):
// ?ab=<key>&system=<system>. What is no key or no system counts as none, and so does a key of another system than the
// one chosen: the list of that one never went on past it, and to begin there would leave out rows.
// The row a concept's page was gone to from is no matter of the address, which may be shared: the browser's history
// keeps it with the list's own entry, so that the way back leads to it.
import type { HistoryState, LocationQuery, LocationQueryRaw } from "vue-router";

import type { AlignmentSystem } from "@/api";

/** What concepts are aligned to, in the order it is offered. */
export const SYSTEMS: readonly AlignmentSystem[] = ["wikidata", "gnd", "esco"];

/** A key of the server's (backend app/db/alignment_proposals.py, read_key): place, id and system. */
const KEY = /^[0-5]\.[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.([a-z]+)$/;

export interface AlignmentPlace {
  /** The key the list begins past; null: from its start. */
  key: string | null;
  /** The system it holds; null: all. */
  system: AlignmentSystem | null;
}

export function placeOf({ ab, system: named }: LocationQuery): AlignmentPlace {
  const system = SYSTEMS.find((one) => one === named) ?? null;
  const of = typeof ab === "string" ? KEY.exec(ab)?.[1] : undefined;
  const fits = system ? of === system : SYSTEMS.some((one) => one === of);
  return { key: typeof ab === "string" && fits ? ab : null, system };
}

export function withPlace(query: LocationQuery, { key, system }: AlignmentPlace): LocationQueryRaw {
  return { ...query, ab: key ?? undefined, system: system ?? undefined };
}

/** The list as it was left by a row. */
export interface LeftRow {
  row: string;
  /** Its place, from 0. */
  at: number;
  /** The key the list began past; the address names that of the page loaded last. */
  past: string | null;
  /** How many rows were shown. */
  shown: number;
}

const LEFT = "alignmentRow";

/** Before the router moves on: it takes the entry's state along as it finds it. */
export function leaveBy(left: LeftRow): void {
  window.history.replaceState({ ...window.history.state, [LEFT]: { ...left } }, "");
}

/** The reader has gone on in the list: the row is not where they are any more. */
export function forgetLeft(): void {
  const state = window.history.state as HistoryState | null;
  if (state?.[LEFT]) window.history.replaceState({ ...state, ...NONE_LEFT }, "");
}

/** What the state of a history entry says of it, in the list of `system`; anything else says nothing. */
export function leftBy(state: HistoryState, system: AlignmentSystem | null): LeftRow | null {
  const left = state[LEFT];
  if (typeof left !== "object" || left === null || Array.isArray(left)) return null;
  const { row, at, past, shown } = left as Record<string, unknown>;
  const count = (one: unknown): one is number => Number.isInteger(one) && Number(one) >= 0;
  if (typeof row !== "string" || !count(at) || !count(shown)) return null;
  return { row, at, shown, past: typeof past === "string" ? placeOf({ ab: past, system }).key : null };
}

/** The state with which the entry says nothing of it any more. */
export const NONE_LEFT: HistoryState = { [LEFT]: undefined };
