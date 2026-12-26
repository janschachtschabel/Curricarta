// What the editors wrote for rows of their list (plan M4 A2; settlingDraft.ts): of each row that alone is kept, the
// rest of its draft follows what is proposed whenever the row is read. A work written while another was proposed than
// now is told: what it was written for may have changed under it.
import { computed, shallowRef, watch, type ShallowRef } from "vue";

import type { SettlingRow } from "@/api";
import { draftOf, type SettlingDraft, type SettlingWritten } from "@/settlingDraft";

interface Entry {
  written: SettlingWritten;
  /** The proposal of a work the editor's was written over. */
  over: string | null;
}
export type WrittenRows = ReadonlyMap<string, Entry>;

const proposedWork = ({ proposal }: SettlingRow): string => JSON.stringify([proposal?.work ?? null, proposal?.unfinished_work ?? null]);

export function useSettlingWritten(rows: ShallowRef<SettlingRow[]>, before: WrittenRows = new Map()) {
  const entries = shallowRef<WrittenRows>(before);

  const writtenFor = (id: string): SettlingWritten => entries.value.get(id)?.written ?? {};
  const draftFor = (row: SettlingRow): SettlingDraft => ({ ...draftOf(row), ...writtenFor(row.id) });

  function write(row: SettlingRow, changes: SettlingWritten): void {
    const entry = entries.value.get(row.id);
    const over = changes.work ? proposedWork(row) : (entry?.over ?? null);
    entries.value = new Map(entries.value).set(row.id, { written: { ...entry?.written, ...changes }, over });
  }

  function forget(id: string): void {
    const next = new Map(entries.value);
    next.delete(id);
    entries.value = next;
  }

  /** The editor's work stands where another is proposed by now. */
  const overtaken = (row: SettlingRow): boolean => {
    const entry = entries.value.get(row.id);
    return row.state === "gaps" && entry?.written.work !== undefined && entry.over !== proposedWork(row);
  };

  // rows seen to lack nothing any more, or off the list: one that a filter or the first page leaves out is neither
  const past = shallowRef<ReadonlySet<string>>(new Set());
  function pass(ids: readonly string[]): void {
    past.value = new Set([...past.value, ...ids]);
  }
  watch(
    rows,
    (now) => {
      const next = new Set(past.value);
      for (const { id, state } of now) {
        if (state === "gaps") next.delete(id);
        else next.add(id);
      }
      past.value = next;
    },
    { flush: "sync" },
  );

  const unsent = computed(() => [...entries.value.keys()].filter((id) => !past.value.has(id)));
  /** Rows with something written and not sent, shown or not. */
  const written = computed(() => unsent.value.length);
  /** Those among them written before the page was opened. */
  const restored = computed(() => unsent.value.filter((id) => before.has(id)).length);
  const isWritten = (id: string): boolean => entries.value.has(id);

  return { entries, writtenFor, draftFor, write, forget, overtaken, pass, written, restored, isWritten };
}
