// What a document's tree page does where it loses what it showed (DocumentTreeView.vue; plan M4v A7): the document
// itself, withdrawn or closed while it is read, or its source alone. Each is said by the page's region, the tab names
// it no more, and the keyboard goes where the reader reads on, what it rested on having gone.
import { computed, nextTick, ref, watch, type Ref } from "vue";
import { useRoute } from "vue-router";

import type { Tree } from "@/api";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { sayAnew } from "@/liveRegion";
import { pageTitle } from "@/pageTitle";

interface Focusable {
  focus: () => void;
}

export interface TreeShown {
  documentId: Ref<string>;
  /** The document's name for the tab, once it is known. */
  name: Ref<string | null>;
  atOwnRoute: () => boolean;
  tree: Ref<Tree | null>;
  missing: Ref<boolean>;
  hidden: Ref<boolean>;
  load: () => Promise<void>;
  /** What the page's region holds. */
  said: Ref<string>;
  /** The notice in the tree's place, and the panel of the row chosen. */
  gone: Ref<Focusable | null>;
  panel: Ref<Focusable | null>;
}

export function useTreeLost({ documentId, name, atOwnRoute, tree, missing, hidden, load, said, gone, panel }: TreeShown) {
  /** What stands in the tree's place; null while none was lost. */
  const lost = computed(() => {
    if (missing.value) return t("documents.page.notFoundTitle");
    return hidden.value ? t("conversionPage.hiddenTitle") : null;
  });
  watch([lost, tree], async ([words], [was, before]) => {
    if (!words || words === was) return;
    said.value = sayAnew(said.value, words);
    await nextTick();
    // first come here, the page's opening places the keyboard
    if (before && focusIsFree()) gone.value?.focus();
  });

  // The tab names the document once it is known, or that it is gone; until then the router's name for the page stands.
  // The router names the page alone on each move, the query's too (router.afterEach): named again after it.
  const route = useRoute();
  watch([() => lost.value ?? name.value, () => route.fullPath], ([words]) => {
    if (atOwnRoute() && words) document.title = pageTitle(words);
  });

  /** The document whose blocks were refused. */
  const refusedOf = ref<string | null>(null);

  /** The document whose source was shown before that. */
  const closedOf = ref<string | null>(null);

  /** The source is refused: `shown` before, its rights are others by now, and the tree is read again for its wording. */
  async function sourceRefused(shown: boolean): Promise<void> {
    refusedOf.value = documentId.value;
    if (!shown) return;
    closedOf.value = documentId.value; // seen in its place, and heard
    said.value = sayAnew(said.value, t("documents.tree.source.closed"));
    await nextTick();
    if (focusIsFree()) panel.value?.focus();
    await load();
  }

  return {
    sourceRefused,
    sourceRefusedHere: computed(() => refusedOf.value === documentId.value),
    sourceClosed: computed(() => closedOf.value === documentId.value),
  };
}
