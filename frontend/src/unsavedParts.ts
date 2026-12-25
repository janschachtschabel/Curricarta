// The parts of a page that hold what is not saved, each by a name of its own: what the question before the page is
// left asks about (leaveGuard.ts; ConceptReviewView.vue, alignmentLeave.ts).
import { computed, reactive } from "vue";

export function useUnsavedParts() {
  const parts = reactive(new Set<string>());
  const dirty = computed(() => parts.size > 0);

  function holds(part: string, now: boolean): void {
    if (now) parts.add(part);
    else parts.delete(part);
  }

  return { dirty, holds, has: (part: string) => parts.has(part) };
}
