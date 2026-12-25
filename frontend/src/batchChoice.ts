// The register's entries picked for a batch (SourcesView.vue, BatchStart.vue; plan M4v B5): they stay picked over the
// register's pages and filters, and while one of them is looked at on its own page - as long as the app is open, for
// the account that picked them.
import { computed, shallowRef } from "vue";

import type { SourceEntry } from "@/api";
import { session } from "@/session";

const NONE: ReadonlyMap<string, SourceEntry> = new Map();
const kept = shallowRef<{ account: string | undefined; entries: ReadonlyMap<string, SourceEntry> }>({ account: undefined, entries: NONE });

export function useBatchChoice() {
  const chosen = computed(() => (kept.value.account === session.value?.id ? kept.value.entries : NONE));

  function change(by: (entries: Map<string, SourceEntry>) => void): void {
    const entries = new Map(chosen.value);
    by(entries);
    kept.value = { account: session.value?.id, entries };
  }

  return {
    /** By their ids, in the order they were picked. */
    chosen,
    choose: (entries: readonly SourceEntry[], picked: boolean) =>
      change((held) => {
        for (const entry of entries) {
          if (picked) held.set(entry.id, entry);
          else held.delete(entry.id);
        }
      }),
    drop: (ids: readonly string[]) => change((held) => ids.forEach((id) => held.delete(id))),
    clear: () => change((held) => held.clear()),
  };
}
