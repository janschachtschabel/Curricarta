// The documents there are of the works the editors' rows have or are going to get (plan M4 A2): an edition may be frozen
// and published, on the list no more, and a second document of it can never be frozen. Read beside the list, a few
// works at a time, each once until the list is read again. Not read, nothing is said: the server refuses the second.
import { computed, shallowRef, watch, type ShallowRef } from "vue";

import { listWorkDocuments, type CurriculumDocument, type SettlingRow } from "@/api";
import { passOf } from "@/settlingChoice";
import { lacksWork, type SettlingDraft } from "@/settlingDraft";

const AT_ONCE = 4;

/** The work there is that a row has or is going to get; null where it has none, or a new one. */
export function workIdOf(row: SettlingRow, { work }: SettlingDraft): string | null {
  if (!lacksWork(row)) return row.work?.id ?? null;
  return work.kind === "known" ? work.work.id : null;
}

/** `found`: told what each reading brings, before and after it is taken. */
export function useSettlingEditions(rows: ShallowRef<SettlingRow[]>, draftFor: (row: SettlingRow) => SettlingDraft, found: (take: () => void) => void) {
  const editions = shallowRef<ReadonlyMap<string, CurriculumDocument[]>>(new Map());
  const asked = computed(() => {
    const ids = rows.value.filter((row) => passOf(row) !== null && !row.named).map((row) => workIdOf(row, draftFor(row)));
    return [...new Set(ids.filter((id) => id !== null))].sort();
  });
  let known = new Set<string>();
  let round = 0;
  let held = false;

  async function look(): Promise<void> {
    if (held) return;
    const mine = round;
    const ids = asked.value.filter((id) => !known.has(id));
    for (const id of ids) known.add(id);
    const brought = new Map<string, CurriculumDocument[]>();
    const readNext = async (): Promise<void> => {
      for (let id = ids.shift(); id !== undefined && mine === round; id = ids.shift()) {
        const documents = await listWorkDocuments(id).catch(() => null);
        if (Array.isArray(documents)) brought.set(id, documents);
      }
    };
    await Promise.all(Array.from({ length: AT_ONCE }, readNext));
    if (mine === round && brought.size) found(() => (editions.value = new Map([...editions.value, ...brought])));
  }

  /** The list was read again: so are its works. What was known of them stands until then. */
  function again(): void {
    round += 1;
    known = new Set();
    void look();
  }

  function hold(yes: boolean): void {
    held = yes;
    void look();
  }

  function leave(): void {
    round += 1;
    held = true;
  }

  // another work chosen for a row, or made for it
  watch(() => asked.value.join(" "), () => void look());

  return { editions, again, hold, leave };
}
