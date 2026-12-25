// The editors' list, "Freigabe in Reihe", as its page holds it (plan M4 A2; SettlingView.vue): the rows of each state
// with their number, read anew on the editor's word and after a pass, and those being checked followed until none is
// left. What came last holds. What is chosen and written of them is settlingChosen.ts.
import { onBeforeUnmount, ref, shallowRef } from "vue";

import { listSettling, MOST_SETTLING, type SettlingPage, type SettlingRow, type SettlingState } from "@/api";
import { t } from "@/i18n/de";
import { mayAskAgain } from "@/jobWatch";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { changedParts, type ChangedPart } from "@/settlingChanges";
import { useSettlingChosen } from "@/settlingChosen";

export const STATES: readonly SettlingState[] = ["gaps", "check_owed", "checking", "violations", "ready", "frozen"];
const POLL_MS = 5000;
const AT_FIRST = 50;

export interface SettlingFilters {
  region: string;
  sector: string;
}

const none = (): Record<SettlingState, number> => ({ gaps: 0, check_owed: 0, checking: 0, violations: 0, ready: 0, frozen: 0 });

export function useSettlingList(filters: () => SettlingFilters) {
  const rows = shallowRef<SettlingRow[]>([]);
  const totals = ref(none());
  const iriBase = ref(true);
  const loaded = ref(false);
  const loading = ref(false);
  const failure = ref<Notice | null>(null);
  const status = ref("");
  const own = useSettlingChosen(rows, iriBase);

  let generation = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let left = false;
  let held = false;
  /** What came of the checks followed, until all are done. */
  let came = { ready: 0, violations: 0, other: 0 };

  const group = (state: SettlingState): SettlingRow[] => rows.value.filter((row) => row.state === state);

  function say(...sentences: string[]): void {
    const words = sentences.filter(Boolean).join(" ");
    if (words) status.value = sayAnew(status.value, words);
  }

  function schedule(): void {
    clearTimeout(timer);
    if (!left && !held && group("checking").length) timer = setTimeout(() => void follow(), POLL_MS);
  }

  /** What changed of the rows known, before the newer ones take their place. */
  function changesOf(now: SettlingRow[], proposals: (row: SettlingRow) => boolean): Map<string, ChangedPart[]> {
    const known = new Map(rows.value.map((row) => [row.id, row]));
    const changed = new Map<string, ChangedPart[]>();
    for (const row of now) {
      const before = known.get(row.id);
      const parts = before ? changedParts(before, row, proposals(row)) : [];
      if (parts.length) changed.set(row.id, parts);
    }
    return changed;
  }

  /** The rows chosen that are on the list no more: chosen no more either. How many. */
  function letGone(ids: string[]): number {
    const gone = ids.filter((id) => own.chosen.value.has(id));
    for (const id of gone) own.choose(id, false);
    return gone.length;
  }

  /** The rows `asked` for by their ids as they stand now, taken into the list; one that did not come is off it. */
  function takeSome(asked: string[], page: SettlingPage, proposals: boolean): void {
    const now = new Map(page.entries.map((row) => [row.id, row]));
    const moved = own.letGo(changesOf(page.entries, () => proposals));
    const gone = letGone(asked.filter((id) => !now.has(id)));
    const next = { ...totals.value };
    rows.value = rows.value.flatMap((before) => {
      if (!asked.includes(before.id)) return [before];
      next[before.state] -= 1;
      const row = now.get(before.id);
      if (!row) return [];
      next[row.state] += 1;
      return [!proposals && row.state === "gaps" ? { ...row, proposal: before.proposal } : row];
    });
    totals.value = next;
    iriBase.value = page.iri_base;
    say(moved ? t("settling.movedSaid", { count: moved }) : "", gone ? t("settling.goneSaid", { count: gone }) : "");
  }

  /** Read these rows again, after something was done to them; the error where they do not come. */
  async function refresh(ids: string[]): Promise<void> {
    const mine = ++generation;
    const page = await listSettling({ documents: ids, proposals: true });
    if (!left && mine === generation) takeSome(ids, page, true);
    schedule();
  }

  async function follow(): Promise<void> {
    const mine = ++generation;
    const ids = group("checking").slice(0, MOST_SETTLING).map((row) => row.id);
    try {
      const page = await listSettling({ documents: ids, proposals: false });
      if (left || mine !== generation) return;
      failure.value = null;
      const states = new Map(page.entries.map((row) => [row.id, row.state]));
      for (const id of ids) {
        const state = states.get(id);
        if (state === "checking") continue;
        came[state === "ready" || state === "violations" ? state : "other"] += 1;
      }
      takeSome(ids, page, false);
      if (group("checking").length) return schedule();
      const words = t("settling.checksDone", came);
      came = { ready: 0, violations: 0, other: 0 };
      // what is proposed for the others may be another by now
      await read(words);
    } catch (error) {
      if (left || mine !== generation) return;
      failure.value = failureNotice(error, t("settling.followFailed"));
      if (mayAskAgain(error)) schedule();
    }
  }

  const asOf = (state: SettlingState, limit: number, offset = 0): Promise<SettlingPage> =>
    listSettling({ ...filters(), state, proposals: state === "gaps", limit, offset });

  /** The whole list, as many of each state as are shown; `also`: said with what changed. */
  async function read(also = ""): Promise<void> {
    const mine = ++generation;
    clearTimeout(timer);
    loading.value = true;
    try {
      const pages = await Promise.all(
        STATES.map((state) => asOf(state, Math.min(Math.max(group(state).length, AT_FIRST), MOST_SETTLING))),
      );
      const found = new Map(pages.flatMap((page) => page.entries).map((row) => [row.id, row]));
      // chosen, and beyond what is shown, or in another state by the time that one was read
      const sought = [...own.chosen.value].filter((id) => !found.has(id)).slice(0, MOST_SETTLING);
      if (sought.length) {
        const page = await listSettling({ ...filters(), documents: sought, proposals: true });
        for (const row of page.entries) found.set(row.id, row);
      }
      if (left || mine !== generation) return;
      const now = [...found.values()];
      const moved = own.letGo(changesOf(now, (row) => row.state === "gaps"));
      const gone = letGone([...own.chosen.value].filter((id) => !found.has(id)));
      rows.value = now;
      totals.value = Object.fromEntries(STATES.map((state, at) => [state, pages[at].total])) as Record<SettlingState, number>;
      iriBase.value = pages.every((page) => page.iri_base);
      loaded.value = true;
      failure.value = null;
      say(also, moved ? t("settling.movedSaid", { count: moved }) : "", gone ? t("settling.goneSaid", { count: gone }) : "");
      schedule();
    } catch (error) {
      if (left || mine !== generation) return;
      failure.value = failureNotice(error, t(loaded.value ? "settling.reloadFailed" : "settling.loadFailed"));
      say(also);
      if (loaded.value && mayAskAgain(error)) schedule();
    } finally {
      if (mine === generation) loading.value = false;
    }
  }

  /** The next rows of a state. */
  async function more(state: SettlingState): Promise<void> {
    const mine = ++generation;
    clearTimeout(timer);
    loading.value = true;
    try {
      const page = await asOf(state, AT_FIRST, group(state).length);
      if (left || mine !== generation) return;
      const known = new Set(rows.value.map((row) => row.id));
      rows.value = [...rows.value, ...page.entries.filter((row) => !known.has(row.id))];
      totals.value = { ...totals.value, [state]: page.total };
      failure.value = null;
    } catch (error) {
      if (left || mine !== generation) return;
      failure.value = failureNotice(error, t("settling.moreFailed"));
    } finally {
      if (mine === generation) loading.value = false;
      schedule();
    }
  }

  /** While a pass runs, or a question about the chosen rows stands, nothing is read in the background. */
  function hold(yes: boolean): void {
    held = yes;
    schedule();
  }

  onBeforeUnmount(() => {
    left = true;
    clearTimeout(timer);
  });

  return { rows, totals, iriBase, loaded, loading, failure, status, group, say, read, more, refresh, hold, ...own };
}

export type SettlingList = ReturnType<typeof useSettlingList>;
