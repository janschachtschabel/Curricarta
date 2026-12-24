// The ways between a document tree's row chosen, its panel and the source (DocumentTreeView.vue, UI review M1): a
// long tree puts the panel and the source far from the row, narrow one under the other. The tree keeps its one tab
// stop and its keys; these move the keyboard alone. A row the status filter hides is said, not reached; the words go
// with the row chosen. A row arrived at on the way through the interpretation (interpretationWay.ts) is brought into
// sight, its place said here and the keyboard taken to what was read of it (RowInterpretation.vue), which stands far
// below the row's form; one the tree does not hold, added since it was read, has the tree read again first.
import { computed, nextTick, onUnmounted, ref, watch, type Ref } from "vue";

import type { RowKey } from "@/documentTree";
import { focusById, focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { arriveBy, hereBy, placeWords, wayStep } from "@/interpretationWay";
import { sayAnew } from "@/liveRegion";
import type { Notice } from "@/notice";

/** The heading of what was read of the row chosen: one in the page. */
export const INTERPRETATION_ID = "row-interpretation";

interface Focusable {
  focus: () => void;
}

export interface TreeJumpTargets {
  selected: Ref<RowKey | null>;
  /** focusRow says whether the row could be reached. */
  treeView: Ref<{ focusRow: (key: RowKey) => boolean; showRow: (key: RowKey) => boolean } | null>;
  panel: Ref<Focusable | null>;
  source: Ref<Focusable | null>;
  /** The page's reading of the tree, and the row its address names, in the tree or not (treeAddress.ts). */
  reading: {
    addressed: Ref<string | null>;
    loading: Ref<boolean>;
    failure: Ref<Notice | null>;
    load: () => Promise<void>;
    sayNotHeld: () => void;
  };
}

export function useTreeJumps({ selected, treeView, panel, source, reading }: TreeJumpTargets) {
  const note = ref("");
  /** The row arrived at: the keyboard is its panel's. */
  const arrived = computed(() => hereBy.value?.key ?? null);
  let saying: ReturnType<typeof setTimeout> | undefined;
  onUnmounted(() => clearTimeout(saying));
  // after the render: the tree has drawn the row's path, and what the keyboard rested on in the panel is gone
  watch(
    [selected, wayStep],
    ([key], [was]) => {
      const step = arriveBy(key);
      if (key === was && !step) return;
      clearTimeout(saying);
      note.value = "";
      hereBy.value = step;
      if (!step) return;
      const place = placeWords(step);
      const inSight = treeView.value?.showRow(step.key) !== false;
      // a task later: the region may have come with the tree just now, and is read out only where it changes
      saying = setTimeout(() => {
        note.value = inSight ? place : `${place}. ${t("documents.tree.jump.rowFiltered")} ${t("interpretation.way.unfilter", { all: t("documents.tree.filter.all") })}`;
      });
      // left where the reader took it while the page was read
      const wanted = key === was || focusIsFree();
      // after the row came into sight, which in one column would scroll the section out of it again
      if (wanted) void nextTick(() => focusById(INTERPRETATION_ID));
    },
    { flush: "post" },
  );

  watch(reading.addressed, async (key) => {
    if (key === null || selected.value || key !== wayStep.value?.key) return;
    await reading.load();
    // failed, that is said and the row waits in the address; overtaken, the later reading answers
    if (reading.loading.value || reading.failure.value || selected.value || reading.addressed.value !== key) return;
    reading.sayNotHeld();
    if (focusIsFree()) toPanel();
  });

  function toPanel(): void {
    panel.value?.focus();
  }

  function toRow(): void {
    if (!selected.value || !treeView.value) return;
    if (treeView.value.focusRow(selected.value)) note.value = "";
    else note.value = sayAnew(note.value, t("documents.tree.jump.rowFiltered"));
  }

  function toSource(): void {
    source.value?.focus();
  }

  return { note, arrived, toPanel, toRow, toSource };
}
