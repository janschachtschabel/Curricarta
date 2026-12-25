// A work looked up by its title as it is typed, for a SearchPicker (WorkForm.vue, SettlingForm.vue): what was found is
// said, and whether that is all; other words let the choice go, so what is sent is what the field stands for.
import { computed, nextTick, ref, shallowRef, watch } from "vue";

import { findWorks, type DocumentWork } from "@/api";
import { workWords } from "@/documentMeta";
import { t } from "@/i18n/de";
import { MAX_SEARCH_SIGNS } from "@/registerFilters";
import { MOST_FOUND, useWordSearch } from "@/wordSearch";

export function useWorkSearch() {
  const words = ref("");
  const chosen = shallowRef<DocumentWork | null>(null);
  watch(words, () => (chosen.value = null));
  // the answers that did not hold every work of the title
  const cut = new WeakSet<DocumentWork[]>();
  const { hits, searching, failure, ask, rest } = useWordSearch(
    words,
    async (asked) => {
      const { works, truncated } = await findWorks(asked, MOST_FOUND);
      if (truncated) cut.add(works);
      return works;
    },
    t("interpretation.picker.failed"),
    MAX_SEARCH_SIGNS,
  );
  const found = computed(() => {
    if (chosen.value) return t("documents.page.edition.workPicked", { work: workWords(chosen.value) });
    if (!hits.value) return "";
    const count = hits.value.length;
    if (!count) return t("documents.page.edition.workFoundNone");
    return t(cut.has(hits.value) ? "documents.page.edition.workFoundMost" : "documents.page.edition.workFound", { count });
  });

  /** The work chosen, the field holding its name: set there after what the words' change let go. */
  async function choose(work: DocumentWork): Promise<void> {
    words.value = work.title;
    await nextTick();
    if (words.value !== work.title) return; // typed on meanwhile
    rest();
    chosen.value = work;
  }

  return { words, chosen, hits, searching, failure, found, choose, ask };
}
