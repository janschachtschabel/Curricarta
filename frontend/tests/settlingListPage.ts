import { mount } from "@vue/test-utils";
import { defineComponent, h } from "vue";

import type { SettlingAsked, SettlingRow } from "@/api";
import { useSettlingList, type SettlingList } from "@/settlingList";

import { countsOf, pageOf } from "./settlingFixtures";

// What the server holds, answered as it answers: by state, by ids, by its filters, without proposals where not asked.
export const kept = { rows: [] as SettlingRow[], base: true, filters: { region: "", sector: "" } };

export function answer({ state, documents, region, sector, proposals = true, limit = 50, offset = 0 }: SettlingAsked = {}) {
  const listed = kept.rows.filter(
    (row) =>
      (!documents?.length || documents.includes(row.id)) &&
      (!region || row.regions.includes(region)) &&
      (!sector || row.sector === sector),
  );
  const all = listed.filter((row) => !state || row.state === state);
  const counts = documents?.length || !proposals ? null : countsOf(listed);
  const entries = all.slice(offset, offset + limit).map((row) => (proposals ? row : { ...row, proposal: null, other_editions: null }));
  return Promise.resolve(pageOf(entries, { total: all.length, limit, offset, counts, iri_base: kept.base }));
}

export async function openList(): Promise<{ list: SettlingList; unmount: () => void }> {
  let list!: SettlingList;
  const page = mount(defineComponent({ setup() { list = useSettlingList(() => kept.filters); return () => h("div"); } }));
  await list.read();
  return { list, unmount: () => page.unmount() };
}
