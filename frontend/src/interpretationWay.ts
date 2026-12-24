// The way through a document's interpretation (plan M3b H3): from one row still to be seen to to the next, whichever
// button it was taken by - at the counts on the document's page or in a row's panel (InterpretationNext.vue). The step
// taken last is kept beside the address, which names its row alone: the tree's page arrives by it (treeJumps.ts), and
// the panel goes on in its kind. A reload forgets it, and the row stays.
import { shallowRef } from "vue";

import type { NextKind, NextRow } from "@/api";
import { nodeKey, statementKey, type RowKey } from "@/documentTree";
import { t } from "@/i18n/de";

export interface WayStep {
  documentId: string;
  kind: NextKind;
  key: RowKey;
  position: number;
  total: number;
}

export const wayStep = shallowRef<WayStep | null>(null);
/** The step the tree's page stands at: none once another row is chosen (treeJumps.ts). */
export const hereBy = shallowRef<WayStep | null>(null);
/** The step last arrived by: its row opened again later is not arrived at once more. */
let arrived: WayStep | null = null;

/** The step to the row found, or null where none is left. */
export function stepTo(documentId: string, kind: NextKind, found: NextRow): WayStep | null {
  if (found.id === null || found.position === null) return null;
  const key = found.kind === "node" ? nodeKey(found.id) : statementKey(found.id);
  return { documentId, kind, key, position: found.position, total: found.total };
}

/** The step that leads to the row now chosen, once. */
export function arriveBy(key: RowKey | null): WayStep | null {
  const step = wayStep.value;
  if (!step || step === arrived || step.key !== key) return null;
  return (arrived = step);
}

/** Which of how many the row is. */
export function placeWords({ kind, position, total }: WayStep): string {
  return t(`interpretation.way.place.${kind}`, { position, total });
}

/** What the document is gone through for: what the last step was, else what is to review. */
export function wayKind(documentId: string): NextKind {
  return wayStep.value?.documentId === documentId ? wayStep.value.kind : "unreviewed";
}
