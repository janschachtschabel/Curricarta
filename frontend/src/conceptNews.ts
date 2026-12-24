// What others brought into an entry the editor had before them (plan M3b H2; ConceptGroupItem.vue): the first press on
// it shows that instead of deciding on proposals nobody has looked at.
import { computed, nextTick, ref } from "vue";

import type { News } from "@/conceptProposals";

const tokenOf = ({ id, revision }: News) => `${id} ${revision}`;

/** `boxId`: where it is said, and the keyboard goes as it is shown. */
export function useNews(news: () => News[], boxId: string) {
  const looked = ref<ReadonlySet<string>>(new Set());
  const unread = computed(() => news().some((one) => !looked.value.has(tokenOf(one))));

  function look(): void {
    looked.value = new Set(news().map(tokenOf));
  }

  /** Shows what is new in place of deciding; whether there was something. */
  function lookFirst(): boolean {
    if (!unread.value) return false;
    look();
    void nextTick(() => document.getElementById(boxId)?.focus());
    return true;
  }

  return { unread, look, lookFirst };
}
