// The search in the wording as its page shows it (plan M4 A5; SearchView.vue): the answer to the last search, further
// documents of it, what is said of it, and what did not come. The page keeps the field and the filters.
import { ref, shallowRef } from "vue";

import { ApiError, MOST_FOUND_DOCUMENTS, searchWording, type SearchFor, type SearchPage } from "@/api";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import type { SearchAsked } from "@/searchPlace";

const PAGE = 20;

/** What is asked of the server: only what is set. */
const askedOf = ({ q, region, sector, subject, stage, mine }: SearchAsked): SearchFor => ({
  q,
  ...(region && { region }),
  ...(sector && { sector }),
  ...(subject && { subject }),
  ...(stage && { stage }),
  ...(mine && { mine }),
});

export function useWordingSearch() {
  const page = shallowRef<SearchPage | null>(null);
  const loading = ref(false);
  const loadingMore = ref(false);
  /** The search did not go through. */
  const failure = ref<Notice | null>(null);
  /** Further documents did not come. */
  const partial = ref<Notice | null>(null);
  /** What is wrong with the term, said at its field. */
  const fault = ref("");
  /** Said aloud once an answer is there. */
  const said = ref("");
  let asked: SearchFor | null = null;
  // each search counts: an answer to one before it is no longer asked for
  let generation = 0;

  /** Whether an answer came. `shown`: how many documents the page showed when it was left. */
  async function search(wanted: SearchAsked, shown = 0): Promise<boolean> {
    const mine = ++generation;
    const query = askedOf(wanted);
    loading.value = true;
    loadingMore.value = false;
    failure.value = partial.value = null;
    fault.value = "";
    try {
      const found = await searchWording(query, { limit: Math.min(MOST_FOUND_DOCUMENTS, Math.max(PAGE, shown)) });
      if (mine !== generation) return false;
      asked = query;
      page.value = found;
      const words = found.total_documents ? t("wordingSearch.found", { total: found.total_documents }) : `${t("wordingSearch.noneTitle")}.`;
      said.value = sayAnew(said.value, words);
      return true;
    } catch (error) {
      if (mine !== generation) return false;
      // what is shown would stand under words it does not answer
      page.value = null;
      said.value = "";
      if (error instanceof ApiError && error.code === "only_stop_words") fault.value = t("refusals.only_stop_words");
      else failure.value = failureNotice(error, t("wordingSearch.failed"));
      return false;
    } finally {
      if (mine === generation) loading.value = false;
    }
  }

  /** The index of the first document added; -1 where none came. */
  async function more(): Promise<number> {
    const current = page.value;
    if (!current || !asked || loading.value || loadingMore.value) return -1;
    const mine = generation;
    loadingMore.value = true;
    partial.value = null;
    try {
      const next = await searchWording(asked, { offset: current.documents.length });
      if (mine !== generation) return -1;
      // one published or withdrawn meanwhile moves the others: none stands there twice
      const shown = new Set(current.documents.map((one) => one.id));
      const added = next.documents.filter((one) => !shown.has(one.id));
      page.value = { ...next, documents: [...current.documents, ...added] };
      return added.length ? current.documents.length : -1;
    } catch (error) {
      if (mine === generation) partial.value = failureNotice(error, t("wordingSearch.moreFailed"));
      return -1;
    } finally {
      if (mine === generation) loadingMore.value = false;
    }
  }

  return { page, loading, loadingMore, failure, partial, fault, said, search, more };
}
