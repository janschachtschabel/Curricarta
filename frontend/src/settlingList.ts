// The editors' list, "Freigabe in Reihe", as its page holds it (plan M4 A2; SettlingView.vue): the rows of each state
// with their number, read anew on the editor's word and after a pass, those being checked followed until none is left.
// The newest reading of the whole list holds; rows read by themselves are taken one by one, after it. What is chosen
// of them is settlingChosen.ts.
import { onBeforeUnmount, ref, shallowRef } from "vue";

import { listSettling, MOST_SETTLING, type SettlingPage, type SettlingRow, type SettlingState } from "@/api";
import { t } from "@/i18n/de";
import { mayAskAgain } from "@/jobWatch";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";
import { changedParts, type ChangedPart } from "@/settlingChanges";
import { useSettlingChosen } from "@/settlingChosen";
import type { SettlingKept } from "@/settlingKept";

export const STATES: readonly SettlingState[] = ["gaps", "check_owed", "checking", "violations", "ready", "frozen"];
const POLL_MS = 5000;
const AT_FIRST = 50;

export interface SettlingFilters {
  region: string;
  sector: string;
}

const none = (): Record<SettlingState, number> => ({ gaps: 0, check_owed: 0, checking: 0, violations: 0, ready: 0, frozen: 0 });

/** What lacks something, and what has a work of another country, are proposed one. */
const isProposedFor = ({ state, at_odds }: SettlingRow): boolean => state === "gaps" || at_odds.length > 0;

const TOLD_EDITIONS: readonly SettlingState[] = ["ready", "violations"]; // that go on to their freeze: with other_editions
/** What a reading without proposals leaves out of the row: without, no doubt shows. */
const isBare = (row: SettlingRow): boolean => (isProposedFor(row) && !row.proposal) || (TOLD_EDITIONS.includes(row.state) && row.other_editions === null);

/** `before`: what the page held of its rows when an ended sign-in took it away. */
export function useSettlingList(filters: () => SettlingFilters, before: SettlingKept | null = null) {
  const rows = shallowRef<SettlingRow[]>([]);
  const totals = ref(none());
  const iriBase = ref(true);
  const loaded = ref(false);
  const loading = ref(false);
  const failure = ref<Notice | null>(null);
  const status = ref("");
  const own = useSettlingChosen(rows, iriBase, (count) => say(t("settling.takenSaid", { count })), before);

  /** Of the whole readings: the newest holds, and what was asked for before it began is let go. */
  let generation = 0;
  let whole: Promise<void> | null = null;
  let turns: Promise<unknown> = Promise.resolve();
  let underWay = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let left = false;
  let held = false;
  /** What came of the checks followed, until all are done. */
  let came = { ready: 0, violations: 0, other: 0 };
  /** How far each state is shown, and the rows shown from beyond: the next ones are asked for from there. */
  let reached = none();
  let beyond = new Set<string>();

  const group = (state: SettlingState): SettlingRow[] => rows.value.filter((row) => row.state === state);

  function say(...sentences: string[]): void {
    const words = sentences.filter(Boolean).join(" ");
    if (words) status.value = sayAnew(status.value, words);
  }

  function schedule(): void {
    clearTimeout(timer);
    if (!left && !held && group("checking").length) timer = setTimeout(() => void inTurn(follow), POLL_MS);
  }

  /** A reading of some rows, after those before it and after a whole one under way: none takes another's place. */
  function inTurn(reading: () => Promise<void>): Promise<void> {
    const turn = turns.then(async () => {
      while (whole) await whole;
      if (!left) await reading();
    });
    turns = turn.catch(() => undefined);
    return turn;
  }

  async function shownAsLoading(reading: () => Promise<void>): Promise<void> {
    underWay += 1;
    loading.value = true;
    try {
      await reading();
    } finally {
      underWay -= 1;
      loading.value = underWay > 0;
    }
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
    const missing = asked.filter((id) => !now.has(id));
    const gone = letGone(missing);
    own.passWritten(missing);
    const next = { ...totals.value };
    rows.value = rows.value.flatMap((before) => {
      if (!asked.includes(before.id)) return [before];
      const row = now.get(before.id);
      if (row?.state !== before.state) {
        next[before.state] -= 1;
        if (row) next[row.state] += 1;
        if (!beyond.has(before.id)) reached[before.state] -= 1;
        beyond.add(before.id); // where it stands among its new ones is not known
      }
      if (!row) return [];
      if (proposals || !isBare(row)) return [row];
      return [{ ...row, proposal: isProposedFor(row) ? (row.proposal ?? before.proposal) : null, other_editions: row.other_editions ?? before.other_editions }];
    });
    totals.value = next;
    iriBase.value = page.iri_base;
    say(moved ? t("settling.movedSaid", { count: moved }) : "", gone ? t("settling.goneSaid", { count: gone }) : "");
  }

  /** Read these rows again after something was done to them; the error where they do not come. Without `proposals`,
   * which take the server long, they keep what was proposed until the whole list is read. */
  function refresh(ids: string[], proposals = true): Promise<void> {
    return inTurn(async () => {
      const mine = generation;
      try {
        const page = await listSettling({ documents: ids, proposals });
        if (!left && mine === generation) takeSome(ids, page, proposals);
      } finally {
        schedule();
      }
    });
  }

  /** A page with what a reading without proposals left out of its rows. */
  async function withProposals(page: SettlingPage): Promise<SettlingPage> {
    const bare = page.entries.filter(isBare).map((row) => row.id);
    if (!bare.length) return page;
    const { entries } = await listSettling({ documents: bare, proposals: true });
    const full = new Map(entries.map((row) => [row.id, row]));
    return { ...page, entries: page.entries.map((row) => full.get(row.id) ?? row) };
  }

  /** What came of the checks: each row being checked until now, with how it stands. */
  function count(checked: [id: string, now: SettlingState | "gone"][]): void {
    for (const [, now] of checked) if (now !== "checking") came[now === "ready" || now === "violations" ? now : "other"] += 1;
  }

  /** In words, once, and nothing where none came to its end. */
  function counted(): string {
    const words = came.ready + came.violations + came.other ? t("settling.checksDone", came) : "";
    came = { ready: 0, violations: 0, other: 0 };
    return words;
  }

  async function follow(): Promise<void> {
    if (held) return;
    const mine = generation;
    const ids = group("checking").slice(0, MOST_SETTLING).map((row) => row.id);
    if (!ids.length) return;
    try {
      const page = await withProposals(await listSettling({ documents: ids, proposals: false }));
      if (left || mine !== generation) return;
      failure.value = null;
      const states = new Map(page.entries.map((row) => [row.id, row.state]));
      count(ids.map((id) => [id, states.get(id) ?? "gone"]));
      takeSome(ids, page, false);
      if (group("checking").length) return schedule();
      // what is proposed for the others may be another by now
      await read(counted());
    } catch (error) {
      if (left || mine !== generation) return;
      failure.value = failureNotice(error, t("settling.followFailed"));
      if (mayAskAgain(error)) schedule();
    }
  }

  async function asOf(state: SettlingState, limit: number, offset = 0): Promise<SettlingPage> {
    const proposals = state === "gaps" || TOLD_EDITIONS.includes(state); // isBare
    const page = await listSettling({ ...filters(), state, proposals, limit, offset });
    return proposals ? page : withProposals(page);
  }
  const asShown = (state: SettlingState): Promise<SettlingPage> => asOf(state, Math.min(Math.max(reached[state], AT_FIRST), MOST_SETTLING));

  /** The first rows of each state: the gaps, whose answer counts all, then those of the states that have any. */
  async function readStates(): Promise<Map<SettlingState, SettlingPage>> {
    const gaps = await asShown("gaps");
    const others = STATES.filter((state) => state !== "gaps" && (gaps.counts === null || gaps.counts[state] > 0));
    const pages = await Promise.all(others.map(asShown));
    return new Map([["gaps", gaps], ...others.map((state, at) => [state, pages[at]] as const)]);
  }

  /**
   * The whole list, as many of each state as are shown; `also`: said with what changed, `anyway`: where the reading
   * fails as well, having nothing to do with it.
   */
  function read(also = "", anyway = true): Promise<void> {
    const reading = shownAsLoading(() => readWhole(also, anyway));
    whole = reading;
    return reading.finally(() => {
      if (whole === reading) whole = null;
    });
  }

  async function readWhole(also: string, anyway: boolean): Promise<void> {
    const mine = ++generation;
    clearTimeout(timer);
    try {
      const pages = await readStates();
      const found = new Map([...pages.values()].flatMap((page) => page.entries).map((row) => [row.id, row]));
      // chosen, and beyond what is shown, or in another state by the time that one was read
      const sought = [...own.chosen.value].filter((id) => !found.has(id)).slice(0, MOST_SETTLING);
      const more = sought.length ? (await listSettling({ ...filters(), documents: sought, proposals: true })).entries : [];
      for (const row of more) found.set(row.id, row);
      if (left || mine !== generation) return;
      const now = [...found.values()];
      count(group("checking").map((row) => [row.id, found.get(row.id)?.state ?? "checking"]));
      const moved = own.letGo(changesOf(now, (row) => isProposedFor(row) || TOLD_EDITIONS.includes(row.state)));
      const gone = letGone([...own.chosen.value].filter((id) => !found.has(id)));
      rows.value = now;
      totals.value = none();
      reached = none();
      for (const [state, page] of pages) {
        totals.value[state] = page.total;
        reached[state] = page.entries.length;
      }
      beyond = new Set(more.map((row) => row.id));
      iriBase.value = [...pages.values()].every((page) => page.iri_base);
      loaded.value = true;
      failure.value = null;
      own.reading.again();
      say(also, group("checking").length ? "" : counted(), moved ? t("settling.movedSaid", { count: moved }) : "", gone ? t("settling.goneSaid", { count: gone }) : "");
      schedule();
    } catch (error) {
      if (left || mine !== generation) return;
      failure.value = failureNotice(error, t(loaded.value ? "settling.reloadFailed" : "settling.loadFailed"));
      if (anyway) say(also);
      else status.value = ""; // what was said of the last one is not so of this
      if (loaded.value && mayAskAgain(error)) schedule();
    }
  }

  /** The next rows of a state. */
  function more(state: SettlingState): Promise<void> {
    return shownAsLoading(() => inTurn(() => readMore(state)));
  }

  async function readMore(state: SettlingState): Promise<void> {
    const mine = generation;
    try {
      const page = await asOf(state, AT_FIRST, reached[state]);
      if (left || mine !== generation) return;
      const known = new Set(rows.value.map((row) => row.id));
      rows.value = [...rows.value, ...page.entries.filter((row) => !known.has(row.id))];
      totals.value = { ...totals.value, [state]: page.total };
      reached[state] += page.entries.length;
      for (const row of page.entries) beyond.delete(row.id);
      failure.value = null;
    } catch (error) {
      if (left || mine !== generation) return;
      failure.value = failureNotice(error, t("settling.moreFailed"));
    } finally {
      schedule();
    }
  }

  /** While a pass runs, or a question about the chosen rows stands, nothing is read in the background. */
  function hold(yes: boolean): void {
    held = yes;
    own.reading.hold(yes);
    schedule();
  }

  onBeforeUnmount(() => {
    left = true;
    own.reading.leave();
    clearTimeout(timer);
  });

  return { rows, totals, iriBase, loaded, loading, failure, status, group, say, read, more, refresh, hold, ...own };
}

export type SettlingList = ReturnType<typeof useSettlingList>;
