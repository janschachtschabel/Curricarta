// A row of an editor section that went with a reading while a form of it was open (plan M3a L): the section says so
// and lets its form go - a draft in it goes with its row.
import { watch } from "vue";

/** `listed`: the ids a reading lists, none before the first; `held`: those with a form open or a draft. */
export function useGoneRows(listed: () => readonly string[] | null, held: () => Iterable<string>, gone: (ids: string[]) => Promise<void>): void {
  watch(listed, (now) => {
    if (!now) return;
    const known = new Set(now);
    const lost = [...new Set(held())].filter((id) => !known.has(id));
    if (lost.length) void gone(lost);
  });
}

/** The ids of the rows whose forms hold a draft, by the forms' keys (`values:<id>`). */
export function idsOf(drafting: ReadonlySet<string>): string[] {
  return [...drafting].filter((key) => key.includes(":")).map((key) => key.slice(key.indexOf(":") + 1));
}
