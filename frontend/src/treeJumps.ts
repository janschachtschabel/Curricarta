// The ways between a document tree's row chosen, its panel and the source (DocumentTreeView.vue, UI review M1): a
// long tree puts the panel and the source far from the row, narrow one under the other. The tree keeps its one tab
// stop and its keys; these move the keyboard alone. A row the status filter hides is said, not reached; the words go
// with the row chosen. A row arrived at on the way through the interpretation (interpretationWay.ts) is brought into
// sight, its place said here and the keyboard taken to its panel, as it is there to be reviewed.
import { ref, watch, type Ref } from "vue";

import type { RowKey } from "@/documentTree";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { arriveBy, wayStep } from "@/interpretationWay";
import { sayAnew } from "@/liveRegion";

interface Focusable {
  focus: () => void;
}

export interface TreeJumpTargets {
  selected: Ref<RowKey | null>;
  /** focusRow says whether the row could be reached. */
  treeView: Ref<{ focusRow: (key: RowKey) => boolean; showRow: (key: RowKey) => boolean } | null>;
  panel: Ref<Focusable | null>;
  source: Ref<Focusable | null>;
}

export function useTreeJumps({ selected, treeView, panel, source }: TreeJumpTargets) {
  const note = ref("");
  /** The row last arrived at: the keyboard is its panel's. */
  const arrived = ref<RowKey | null>(null);
  // after the render: the tree has drawn the row's path, and what the keyboard rested on in the panel is gone
  watch(
    [selected, wayStep],
    ([key], [was]) => {
      const step = arriveBy(key);
      if (key === was && !step) return;
      note.value = step ? sayAnew(note.value, t(`interpretation.way.place.${step.kind}`, { position: step.position, total: step.total })) : "";
      arrived.value = step && key;
      if (!step) return;
      treeView.value?.showRow(step.key);
      // left where the reader took it while the page was read
      if (key === was || focusIsFree()) panel.value?.focus();
    },
    { flush: "post" },
  );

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
