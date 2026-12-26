// Rows of the editors' list that would get one IRI (plan M4 A2): of the same work, issuer and edition, by what they
// have or by what is going to be sent. Nearly always one document read twice; only the first of them can be frozen.
import { computed, type ShallowRef } from "vue";

import type { CurriculumDocument, SettlingRow, SettlingState } from "@/api";
import { lacks, lacksWork, type SettlingDraft } from "@/settlingDraft";
import { workIdOf } from "@/settlingEditions";

type PartOfWork = { id?: string | null; region: string | null; short_title: string | null };

/** The work a row has or is going to get, by its country and short title, what its IRI is made of; null where none. */
export function workKey(row: SettlingRow, draft: SettlingDraft): string | null {
  const { work } = draft;
  const has: PartOfWork | null = !lacksWork(row) ? row.work : work.kind === "known" ? work.work : work.kind === "new" ? work : null;
  if (has?.region && has.short_title) return `${has.region}/${has.short_title}`;
  return has?.id ? `id:${has.id}` : null;
}

export function namedAs(row: SettlingRow, draft: SettlingDraft, part: "issuer" | "edition"): string {
  return ((lacks(row, part) ? draft[part] : row[part]) ?? "").trim();
}

function keyOfNames(...names: string[]): string | null {
  const parts = names.map((name) => name.normalize("NFC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, ""));
  return parts.every(Boolean) ? parts.join("/") : null;
}

/** Its edition among those of its work; null while something of it is open. */
export const editionKey = (row: SettlingRow, draft: SettlingDraft): string | null =>
  keyOfNames(namedAs(row, draft, "issuer"), namedAs(row, draft, "edition"));

/** Another document of the row's edition; `at`: where it stands in the list, if it does. */
export interface Twin {
  title: string | null;
  at?: { place: number; state: SettlingState };
}
export interface Twins {
  /** Frozen: the row can be so no more. */
  taken: Twin[];
  /** Of these and the row, one can be. */
  open: Twin[];
}

export function useSettlingTwins(
  rows: ShallowRef<SettlingRow[]>,
  draftFor: (row: SettlingRow) => SettlingDraft,
  editions: ShallowRef<ReadonlyMap<string, CurriculumDocument[]>>,
) {
  const keyOf = (row: SettlingRow): string | null => {
    const draft = draftFor(row);
    const [work, edition] = [workKey(row, draft), editionKey(row, draft)];
    return work && edition ? `${work}/${edition}` : null;
  };
  const byKey = computed(() => {
    const found = new Map<string, SettlingRow[]>();
    for (const row of rows.value) {
      const key = keyOf(row);
      if (key) found.set(key, [...(found.get(key) ?? []), row]);
    }
    return found;
  });

  const places = computed(() => {
    const next = new Map<SettlingState, number>();
    return new Map(
      rows.value.map(({ id, state }) => {
        const place = (next.get(state) ?? 0) + 1;
        next.set(state, place);
        return [id, { place, state }];
      }),
    );
  });

  /** None for a row that carries its IRI already: a copy of a frozen edition has all three by right. */
  return (row: SettlingRow): Twins => {
    const key = row.named || row.state === "frozen" ? null : keyOf(row);
    if (!key) return { taken: [], open: [] };
    const listed = (byKey.value.get(key) ?? []).filter(({ id }) => id !== row.id).map((one) => ({ title: one.title, at: places.value.get(one.id), frozen: one.state === "frozen" }));
    // those of the list stand there as they are going to be
    const edition = editionKey(row, draftFor(row));
    const beside = (editions.value.get(workIdOf(row, draftFor(row)) ?? "") ?? [])
      .filter((one) => !places.value.has(one.id) && keyOfNames(one.issuer ?? "", one.edition ?? "") === edition)
      .map(({ title, iri }) => ({ title, at: undefined, frozen: iri !== null }));
    const all = [...listed, ...beside];
    const told = (frozen: boolean): Twin[] => all.filter((one) => one.frozen === frozen).map(({ title, at }) => ({ title, at }));
    return { taken: told(true), open: told(false) };
  };
}
