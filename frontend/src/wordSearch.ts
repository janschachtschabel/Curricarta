// Something looked up by its name as the words are typed (plan M3b H1; SearchPicker.vue): asked once the typing rests,
// the answer to words changed meanwhile dropped, and what was found for the words before gone as soon as they change -
// nobody takes what they no longer asked for.
import { onUnmounted, ref, shallowRef, watch, type Ref } from "vue";

import { MOST_SEARCHED } from "@/api";
import { failureNotice, type Notice } from "@/notice";

/** The most hits asked for: more than one list shows at a glance, few enough to walk by keys. */
export const MOST_FOUND = 20;
const REST_MS = 300;

export interface WordSearch<Hit> {
  /** What was found for the words as they are; null before an answer. */
  hits: Readonly<Ref<Hit[] | null>>;
  searching: Ref<boolean>;
  failure: Ref<Notice | null>;
  /** Asks at once, as after a failure. */
  ask: () => Promise<void>;
  /** Asks nothing for the words as they are: something chosen gave them. */
  rest: () => void;
}

/** `failed` says that a search did not go through; `most`: the signs it takes. */
export function useWordSearch<Hit>(words: Ref<string>, find: (asked: string) => Promise<Hit[]>, failed: string, most = MOST_SEARCHED): WordSearch<Hit> {
  const hits = shallowRef<Hit[] | null>(null);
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
    const asked = words.value.trim().slice(0, most);
    if (!asked) return;
    searching.value = true;
    try {
      const found = await find(asked);
      if (mine !== generation) return;
      hits.value = found;
    } catch (error) {
      if (mine !== generation) return;
      failure.value = failureNotice(error, failed);
    }
    searching.value = false;
  }

  watch(words, () => {
    drop();
    if (words.value.trim()) timer = setTimeout(() => void ask(), REST_MS);
  });
  onUnmounted(drop);

  return { hits, searching, failure, ask, rest: drop };
}
