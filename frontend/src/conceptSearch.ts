// Concepts looked up as the words are typed (plan M3b H1; ConceptPicker.vue): asked once the typing rests, the answer
// to words changed meanwhile dropped, and what was found for the words before gone as soon as they change - nobody
// takes what they no longer asked for.
import { onUnmounted, ref, watch, type Ref } from "vue";

import { findConcepts, MOST_SEARCHED, type ConceptClass, type ConceptHit } from "@/api";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";

/** The most hits asked for: more than one list shows at a glance, few enough to walk by keys. */
export const MOST_FOUND = 20;
const REST_MS = 300;

export interface ConceptSearch {
  /** What was found for the words as they are; null before an answer. */
  hits: Ref<ConceptHit[] | null>;
  searching: Ref<boolean>;
  failure: Ref<Notice | null>;
  /** Asks at once, as after a failure. */
  ask: () => Promise<void>;
}

export function useConceptSearch(words: Ref<string>, scope: () => { documentId?: string; conceptClass: ConceptClass }): ConceptSearch {
  const hits = ref<ConceptHit[] | null>(null);
  const searching = ref(false);
  const failure = ref<Notice | null>(null);
  let generation = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;

  function drop(): void {
    generation++;
    clearTimeout(timer);
    hits.value = null;
    searching.value = false;
    failure.value = null;
  }

  async function ask(): Promise<void> {
    drop();
    const mine = generation;
    const asked = words.value.trim().slice(0, MOST_SEARCHED);
    if (!asked) return;
    searching.value = true;
    try {
      const found = await findConcepts(asked, { ...scope(), limit: MOST_FOUND });
      if (mine !== generation) return;
      hits.value = found;
    } catch (error) {
      if (mine !== generation) return;
      failure.value = failureNotice(error, t("interpretation.picker.failed"));
    }
    searching.value = false;
  }

  watch(words, () => {
    drop();
    if (words.value.trim()) timer = setTimeout(() => void ask(), REST_MS);
  });
  onUnmounted(drop);

  return { hits, searching, failure, ask };
}
