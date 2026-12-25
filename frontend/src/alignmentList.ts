// What waits for the editors' decision on alignments, as their page shows it (plan M3c D4; AlignmentReviewView.vue): a
// page at a time past a key, read again after each decision - one on Wikidata takes proposals of the GND along, one
// rejected leaves a case open. Readings follow one another, and one asked for before a decision is dropped, so what
// was decided does not come back. An alignment is shown once, by its id, wherever it stands by now, and its row keeps
// what was chosen in it. The keyboard stays where it is; where its row went, it goes to the next, else to the heading.
// The list begins past the key the address named, and holds one system or all; another system is another list.
import { computed, nextTick, ref, shallowRef } from "vue";

import { ApiError, listAlignments, type AlignmentReviewItem, type AlignmentReviewPage, type AlignmentSystem, type Labels } from "@/api";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";

const PAGE = 20;
const MOST_ASKED = 50; // rows of one answer, the server's cap
export const LIST_ID = "alignment-list";

/** What tells a row from another: its alignment, or the concept and system of a case. */
export const keyOf = ({ alignment, concept, system }: AlignmentReviewItem): string => alignment?.id ?? `${concept.id}.${system}`;
export const headingId = (key: string): string => `alignment-${key}`;
export const notEditor = (error: unknown): boolean => error instanceof ApiError && error.code === "not_editor";

/** What a row's words and choices need beside it. */
export interface RelationFacts {
  relations: string[];
  labels: Labels;
}

/** `rows` with each key once, the later row in place of the one before. */
function once(rows: AlignmentReviewItem[]): AlignmentReviewItem[] {
  const last = new Map(rows.map((row, at) => [keyOf(row), at]));
  return rows.filter((row, at) => last.get(keyOf(row)) === at);
}

/**
 * `from`: the key the list begins past, null for its start; `only`: the system it holds, null for all; `kept`: whether
 * something is chosen in a row, which would go with it.
 */
export function useAlignmentList(from: string | null, only: AlignmentSystem | null, kept: () => boolean) {
  const items = shallowRef<AlignmentReviewItem[] | null>(null);
  const facts = shallowRef<RelationFacts>({ relations: [], labels: {} });
  const next = ref<string | null>(null);
  const system = ref(only);
  let start = from;
  /** What the rows shown begin past: `start`, once it is read. */
  const shownPast = ref(from);
  /** The key the page loaded last begins past: where a reload of the browser goes on. */
  const place = ref(from);
  /** Nothing came at all; or what is shown may be old, or goes on, and did not come. */
  const failure = ref<Notice | null>(null);
  const partial = ref<{ notice: Notice; retry: () => Promise<void> } | null>(null);
  /** The account is no editor's (any more): it reads on, and no retry changes it. */
  const closed = ref(false);
  const loadingMore = ref(false);
  /** Rows the server names no more, kept for what is chosen in them; until it names them again or they go. */
  const held = new Map<string, AlignmentReviewItem>();
  let asked = 0;
  /** Which beginning the list has: a further page asked for under the one before is of another list. */
  let beginning = 0;
  let current = false;
  let queue: Promise<void> = Promise.resolve();

  function enqueue(task: () => Promise<void>): Promise<void> {
    queue = queue.then(task);
    return queue;
  }

  const placeOf = (key: string) => (items.value ?? []).findIndex((item) => keyOf(item) === key);

  function focusAt(at: number): void {
    const item = items.value?.[at];
    document.getElementById(item ? headingId(keyOf(item)) : LIST_ID)?.focus();
  }

  /** The place of the row that holds the keyboard; -1: none does. */
  function focusedAt(): number {
    return (items.value ?? []).findIndex((item) =>
      document.getElementById(headingId(keyOf(item)))?.closest("article")?.contains(document.activeElement),
    );
  }

  /** Shows `now`; the keyboard, at the row `at` before, goes on where that went. */
  async function show(now: AlignmentReviewItem[], at = focusedAt()): Promise<void> {
    items.value = now;
    await nextTick();
    if (at >= 0 && focusIsFree()) focusAt(at);
  }

  /**
   * From where the list begins, a page at least; `whole`: as many as are shown. While something is chosen in a row, past
   * the last one shown, whatever came before it meanwhile: `next` tells how far that was, none to the end. It is asked
   * after each page, as something may be chosen, or let go, while one is on its way. No longer `wanted`, it stops.
   */
  async function readAgain(whole: boolean, wanted: () => boolean): Promise<AlignmentReviewPage> {
    const want = Math.max(PAGE, whole ? (items.value?.length ?? 0) : 0);
    const last = next.value;
    // keys follow one another as their signs do
    const short = (key: string) => kept() && (last === null || key < last);
    const all: AlignmentReviewPage = { items: [], next: start, relations: [], labels: {} };
    do {
      const limit = Math.min(MOST_ASKED, Math.max(PAGE, want - all.items.length));
      const page = await listAlignments({ after: all.next, limit, system: system.value });
      Object.assign(all, page, { items: once([...all.items, ...page.items]) });
    } while (all.next !== null && wanted() && (all.items.length < want || short(all.next)));
    return all;
  }

  /** The rows read, those held each at its place. */
  function withHeld(read: AlignmentReviewItem[]): AlignmentReviewItem[] {
    const rows = [...read];
    for (const row of read) held.delete(keyOf(row));
    for (const [key, row] of held) rows.splice(Math.max(0, placeOf(key)), 0, row);
    return rows;
  }

  /** Reads the list again; whether it is as the server has it, once no reading is left to wait for. */
  async function reload({ whole = true }: { whole?: boolean } = {}): Promise<boolean> {
    const mine = ++asked;
    void enqueue(async () => {
      if (mine !== asked) return; // a later one reads it all
      try {
        const all = await readAgain(whole, () => mine === asked);
        if (mine !== asked) return;
        current = true;
        closed.value = false;
        failure.value = partial.value = null;
        facts.value = all;
        next.value = all.next;
        shownPast.value = start;
        await show(withHeld(all.items));
      } catch (error) {
        if (mine !== asked) return;
        current = false;
        if (notEditor(error)) closed.value = true;
        if (items.value === null) failure.value = failureNotice(error, t("alignments.list.loadFailed"));
        else partial.value = { notice: failureNotice(error, t("alignments.list.reloadFailed")), retry };
      }
    });
    let waited;
    do await (waited = queue);
    while (waited !== queue);
    return current;
  }

  /** A reading the reader asked for: its button goes, the keyboard to the list's heading. */
  async function retry(): Promise<void> {
    failure.value = null;
    await reload();
    await nextTick();
    if (focusIsFree()) focusAt(-1);
  }

  /** The next page below, the keyboard to its first row. */
  async function more(): Promise<void> {
    if (loadingMore.value) return;
    loadingMore.value = true;
    const from = document.activeElement;
    const mine = beginning;
    await enqueue(async () => {
      if (mine !== beginning) return;
      const after = next.value;
      if (after === null) return;
      try {
        const page = await listAlignments({ after, limit: PAGE, system: system.value });
        if (mine !== beginning) return;
        const rows = once([...(items.value ?? []), ...page.items]);
        partial.value = null;
        facts.value = page;
        place.value = after;
        next.value = page.next;
        await show(rows);
        if (document.activeElement === from || focusIsFree()) focusAt(rows.length - once(page.items).length);
      } catch (error) {
        if (mine !== beginning) return;
        if (notEditor(error)) closed.value = true;
        partial.value = { notice: failureNotice(error, t("alignments.list.moreFailed")), retry: more };
        await nextTick();
        if (focusIsFree()) focusAt(-1); // its button went with the role
      }
    });
    if (mine === beginning) loadingMore.value = false;
  }

  function begin(past: string | null): void {
    beginning += 1;
    loadingMore.value = false;
    start = place.value = past;
  }

  /** From the first row on, what is chosen kept. */
  async function fromStart(): Promise<void> {
    begin(null);
    await reload({ whole: false });
    if (focusIsFree()) focusAt(-1);
  }

  /**
   * The list of `other`, or of all, past the key `past` or from its start; whether it was read. Nothing of the one
   * before stays, so nothing may be chosen in it, and what is on its way for that is not waited for.
   */
  async function choose(other: AlignmentSystem | null, past: string | null = null): Promise<boolean> {
    begin(past);
    system.value = other;
    items.value = next.value = failure.value = partial.value = null;
    held.clear();
    queue = Promise.resolve();
    const read = await reload();
    await nextTick();
    if (focusIsFree()) focusAt(-1); // the choice went with the role
    return read;
  }

  /** The row goes, decided on; a reading under way still has it, and is dropped for the one that follows. */
  async function remove(key: string): Promise<void> {
    asked += 1;
    held.delete(key);
    const at = placeOf(key);
    if (at < 0) return;
    // a press of the mouse leaves no keyboard on the button in some browsers
    const here = focusIsFree() || focusedAt() === at;
    await show((items.value ?? []).filter((item) => keyOf(item) !== key), here ? at : -1);
  }

  /** Shows `row` as it is now and keeps it; a reading under way has it as it was, and is dropped. */
  function hold(row: AlignmentReviewItem): void {
    asked += 1;
    held.set(keyOf(row), row);
    items.value = (items.value ?? []).map((item) => (keyOf(item) === keyOf(row) ? row : item));
  }

  return {
    items,
    facts,
    failure,
    partial,
    closed,
    loadingMore,
    system,
    place,
    begun: computed(() => shownPast.value !== null),
    further: computed(() => next.value !== null),
    has: (key: string) => placeOf(key) >= 0,
    /** The keyboard to the row, where it is shown. */
    focusOn: (key: string) => {
      if (placeOf(key) >= 0) focusAt(placeOf(key));
    },
    /** A decision was refused for the role: nothing more is offered. */
    shut: () => void (closed.value = true),
    reload,
    retry,
    more,
    fromStart,
    choose,
    remove,
    hold,
  };
}

export type AlignmentList = ReturnType<typeof useAlignmentList>;
