// What the editors chose of their list, and wrote for its rows (plan M4 A2; settlingList.ts). A row is chosen by hand
// alone. What they see is what is sent: a chosen row another reading finds changed is chosen no more, and says what
// changed until it is chosen again.
import { computed, shallowRef, type Ref, type ShallowRef } from "vue";

import type { SettlingRow } from "@/api";
import type { ChangedPart } from "@/settlingChanges";
import { choosable, doubtsOf, passOf, type Pass } from "@/settlingChoice";
import { draftOf, type SettlingDraft } from "@/settlingDraft";

export function useSettlingChosen(rows: ShallowRef<SettlingRow[]>, iriBase: Ref<boolean>) {
  const chosen = shallowRef<ReadonlySet<string>>(new Set());
  const moved = shallowRef<ReadonlyMap<string, ChangedPart[]>>(new Map());
  /** Written in by the editor; every other row's follows what is proposed for it. */
  const drafts = shallowRef<ReadonlyMap<string, SettlingDraft>>(new Map());

  const draftFor = (row: SettlingRow): SettlingDraft => drafts.value.get(row.id) ?? draftOf(row);
  const mayChoose = (row: SettlingRow): boolean => choosable(row, draftFor(row), iriBase.value);

  function choose(id: string, yes: boolean): void {
    const row = rows.value.find((one) => one.id === id);
    const next = new Set(chosen.value);
    if (!yes) next.delete(id);
    else if (row && mayChoose(row)) {
      next.add(id);
      const notes = new Map(moved.value);
      notes.delete(id);
      moved.value = notes;
    }
    chosen.value = next;
  }

  const rowsOf = (pass: Pass): SettlingRow[] => rows.value.filter((row) => passOf(row) === pass);
  const chosenOf = (pass: Pass): SettlingRow[] => rowsOf(pass).filter((row) => chosen.value.has(row.id));

  /** Every row of the pass without a doubt; how many with one are left. */
  function chooseAll(pass: Pass): { chosen: number; left: number } {
    const may = rowsOf(pass).filter(mayChoose);
    for (const row of may) if (!doubtsOf(row).length) choose(row.id, true);
    const taken = chosenOf(pass).length;
    return { chosen: taken, left: may.length - taken };
  }

  function chooseNone(pass: Pass): void {
    for (const row of chosenOf(pass)) choose(row.id, false);
  }

  /** The rows with the parts of them that changed: those chosen are so no more. How many were. */
  function letGo(changed: ReadonlyMap<string, ChangedPart[]>): number {
    const gone = [...changed].filter(([id]) => chosen.value.has(id));
    if (!gone.length) return 0;
    moved.value = new Map([...moved.value, ...gone]);
    chosen.value = new Set([...chosen.value].filter((id) => !changed.has(id)));
    return gone.length;
  }

  function setDraft(row: SettlingRow, draft: SettlingDraft): void {
    drafts.value = new Map(drafts.value).set(row.id, draft);
    if (!mayChoose(row)) choose(row.id, false);
  }

  function dropDraft(id: string): void {
    const next = new Map(drafts.value);
    next.delete(id);
    drafts.value = next;
    const row = rows.value.find((one) => one.id === id);
    if (row && !mayChoose(row)) choose(id, false);
  }

  /** Rows of the list with something written and not sent. */
  const written = computed(() => rows.value.filter((row) => row.state === "gaps" && drafts.value.has(row.id)).length);
  const isWritten = (id: string): boolean => drafts.value.has(id);

  return { chosen, moved, draftFor, mayChoose, choose, chosenOf, chooseAll, chooseNone, letGo, setDraft, dropDraft, written, isWritten };
}
