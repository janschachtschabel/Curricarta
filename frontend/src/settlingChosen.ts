// What the editors chose of their list (plan M4 A2; settlingList.ts). A row is chosen by hand alone. What they see is
// what is sent: a chosen row another reading finds changed is chosen no more, and says what changed until its own box
// is ticked again; so does one a pass stopped at, and one set aside as the same document as another. None of them is
// taken by "choose all".
import { shallowRef, type Ref, type ShallowRef } from "vue";

import type { SettlingRow, SettlingWork } from "@/api";
import type { ChangedPart } from "@/settlingChanges";
import { choosable, doubtsOf, passOf, type Pass } from "@/settlingChoice";
import type { SettlingWritten } from "@/settlingDraft";
import type { SettlingKept } from "@/settlingKept";
import { useSettlingEditions } from "@/settlingEditions";
import { useSettlingTwins, type Twin } from "@/settlingTwins";
import { useSettlingWritten } from "@/settlingWritten";

/** What the page itself knows of a row that is to be looked at before it is chosen. */
export type RowNote =
  /** The work written for it, where another is proposed by now. */
  | { kind: "overtaken" }
  /** The last pass did not get through with it. */
  | { kind: "stopped" }
  /** Its new work is there already: this one, where the server named it. */
  | { kind: "exists"; work: SettlingWork }
  /** Said to be the same document as this one. */
  | { kind: "aside"; title: string | null }
  /** Its edition is frozen already. */
  | { kind: "taken"; others: Twin[] }
  /** Others with its work, issuer and edition: one IRI for all. */
  | { kind: "twin"; others: Twin[] };

export function useSettlingChosen(rows: ShallowRef<SettlingRow[]>, iriBase: Ref<boolean>, saidTaken: (gone: number) => void, before: SettlingKept | null = null) {
  const chosen = shallowRef<ReadonlySet<string>>(new Set());
  const moved = shallowRef<ReadonlyMap<string, ChangedPart[]>>(before?.moved.value ?? new Map());
  const marks = shallowRef<ReadonlyMap<string, RowNote>>(before?.marks.value ?? new Map());
  /** Works the server named as there already, by the row that would have made them again: offered, never taken. */
  const offers = shallowRef<ReadonlyMap<string, SettlingWork>>(before?.offers.value ?? new Map());
  const own = useSettlingWritten(rows, before?.entries.value);
  const { draftFor } = own;
  const { editions, ...reading } = useSettlingEditions(rows, draftFor, takeEditions);
  const twinsOf = useSettlingTwins(rows, draftFor, editions);
  const isTaken = (row: SettlingRow): boolean => twinsOf(row).taken.length > 0;

  const mayChoose = (row: SettlingRow): boolean => choosable(row, draftFor(row), iriBase.value);

  function notesOf(row: SettlingRow): RowNote[] {
    const mark = marks.value.get(row.id);
    const { taken, open } = twinsOf(row);
    return [
      ...(mark ? [mark] : []),
      ...(own.overtaken(row) ? [{ kind: "overtaken" as const }] : []),
      ...(taken.length ? [{ kind: "taken" as const, others: taken }] : []),
      ...(open.length ? [{ kind: "twin" as const, others: open }] : []),
    ];
  }
  const isDoubted = (row: SettlingRow): boolean => doubtsOf(row, own.writtenFor(row.id).work).length > 0 || moved.value.has(row.id) || notesOf(row).length > 0;

  function without<T>(map: ReadonlyMap<string, T>, id: string): ReadonlyMap<string, T> {
    return new Map([...map].filter(([one]) => one !== id));
  }

  /** By its own box: what was to be looked at of it has been. */
  function choose(id: string, yes: boolean): void {
    const row = rows.value.find((one) => one.id === id);
    const next = new Set(chosen.value);
    if (!yes) next.delete(id);
    else if (row && mayChoose(row)) {
      next.add(id);
      moved.value = without(moved.value, id);
      marks.value = without(marks.value, id);
    }
    chosen.value = next;
  }

  /** A row chosen before its edition was known to be frozen is so no more. */
  function takeEditions(take: () => void): void {
    const before = rows.value.filter((row) => chosen.value.has(row.id) && !isTaken(row));
    take();
    const gone = before.filter(isTaken);
    for (const { id } of gone) choose(id, false);
    if (gone.length) saidTaken(gone.length);
  }

  /** Chosen no more, and to be looked at before it is again. */
  function mark(id: string, note: RowNote): void {
    choose(id, false);
    marks.value = new Map(marks.value).set(id, note);
    if (note.kind === "exists") offers.value = new Map(offers.value).set(id, note.work);
  }

  const rowsOf = (pass: Pass): SettlingRow[] => rows.value.filter((row) => passOf(row) === pass);
  const chosenOf = (pass: Pass): SettlingRow[] => rowsOf(pass).filter((row) => chosen.value.has(row.id));

  /** Every row of the pass without a doubt; how many are chosen now, are left with one, and lack something. */
  function chooseAll(pass: Pass): { chosen: number; doubted: number; lacking: number } {
    const all = rowsOf(pass);
    const may = all.filter(mayChoose);
    for (const row of may) if (!isDoubted(row)) choose(row.id, true);
    const taken = chosenOf(pass).length;
    return { chosen: taken, doubted: may.length - taken, lacking: all.length - may.length };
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

  function unlessOpen(id: string): void {
    const row = rows.value.find((one) => one.id === id);
    if (row && !mayChoose(row)) choose(id, false);
  }

  function setDraft(row: SettlingRow, changes: SettlingWritten): void {
    own.write(row, changes);
    unlessOpen(row.id);
  }

  function dropDraft(id: string): void {
    own.forget(id);
    unlessOpen(id);
  }

  const { entries, writtenFor, written, restored, isWritten, pass: passWritten } = own;
  return {
    chosen, moved, marks, offers, draftFor, mayChoose, notesOf, choose, mark, chosenOf, chooseAll, chooseNone, letGo, setDraft, dropDraft,
    entries, writtenFor, written, restored, isWritten, passWritten, reading,
  };
}
