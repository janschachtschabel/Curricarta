// The rows of alignments a page shows (plan M3c D4, M3d A2; alignmentList.ts, conceptAlignments.ts): what tells one
// from another, and the keyboard among them. It stays where it is; where its row went, it goes to the one that takes
// the place, else to the heading above.
import { nextTick, shallowRef } from "vue";

import type { AlignmentReviewItem } from "@/api";
import { EXACT } from "@/alignmentWords";
import { focusIsFree } from "@/focusRescue";
import { statusOf } from "@/reviewStatus";

/** What tells a row from another: its alignment, or the concept and system of a case. */
export const keyOf = ({ alignment, concept, system }: AlignmentReviewItem): string => alignment?.id ?? `${concept.id}.${system}`;
export const headingId = (key: string): string => `alignment-${key}`;

/** The other entries of the system that are to be the same as the concept: only one can. */
export function twinsOf(item: AlignmentReviewItem, rows: AlignmentReviewItem[]): string[] {
  return rows.flatMap((other) => {
    const { alignment, concept, system } = other;
    const beside = keyOf(other) !== keyOf(item) && concept.id === item.concept.id && system === item.system;
    const exact = alignment?.relation === EXACT && statusOf(alignment.review_status) !== "rejected";
    return beside && exact ? [alignment.target.label] : [];
  });
}

/** `heading`: the id of what stands above the rows. */
export function useAlignmentRows(heading: string) {
  const items = shallowRef<AlignmentReviewItem[] | null>(null);

  const placeOf = (key: string) => (items.value ?? []).findIndex((item) => keyOf(item) === key);

  function focusAt(at: number): void {
    const item = items.value?.[at];
    document.getElementById(item ? headingId(keyOf(item)) : heading)?.focus();
  }

  /** The place of the row that holds the keyboard; -1: none does. */
  function focusedAt(): number {
    return (items.value ?? []).findIndex((item) =>
      document.getElementById(headingId(keyOf(item)))?.closest("article")?.contains(document.activeElement),
    );
  }

  /** Shows `now`; the keyboard, at the row `at` before, goes on where that went. */
  async function show(now: AlignmentReviewItem[], at = focusedAt()): Promise<void> {
    items.value = now;
    await nextTick();
    if (at >= 0 && focusIsFree()) focusAt(at);
  }

  return {
    items,
    placeOf,
    focusAt,
    focusedAt,
    show,
    has: (key: string) => placeOf(key) >= 0,
    /** The keyboard to the row, where it is shown. */
    focusOn: (key: string) => {
      if (placeOf(key) >= 0) focusAt(placeOf(key));
    },
  };
}
