// Where the editors' review of alignments stands, as its address says (plan M3d A3; AlignmentReviewView.vue):
// ?ab=<key>&system=<system>. What is no key or no system counts as none, and so does a key of another system than the
// one chosen: the list of that one never went on past it, and to begin there would leave out rows.
import type { LocationQuery, LocationQueryRaw } from "vue-router";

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
