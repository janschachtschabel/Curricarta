// The open proposals as the editors' review shows them (plan M3b H2; ConceptReviewView.vue): a page at a time past a
// key, read again after each decision - one decision changes others: a content confirmed frees its competencies, one
// merged takes them along. Readings follow one another, and one asked for before a decision is dropped, so what was
// decided does not come back. An entry keeps its `key`, and so what was typed in it, as long as one of its proposals
// is there. The keyboard stays where it is; where its entry went, it goes to the next, else to the list's heading.
import { computed, nextTick, ref, shallowRef } from "vue";

import { ApiError, listProposals, type Labels, type ProposalGroup, type ProposalPage } from "@/api";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import { failureNotice, type Notice } from "@/notice";

const PAGE = 20;
const MOST_ASKED = 50; // groups of one answer, the server's cap
export const LIST_ID = "concept-proposals";

/** One concept proposed, as the list holds it. */
export interface Listed {
  key: string;
  group: ProposalGroup;
}

/** What the entries' words and forms need beside them. */
export interface ProposalFacts {
  documents: Record<string, string | null>;
  granularities: string[];
  labels: Labels;
}

export const headingId = (key: string): string => `concept-proposal-${key}`;
const keyOf = (group: ProposalGroup | undefined): string => group?.proposals[0]?.id ?? "";

/** `from`: the key the list begins past, null for its start. */
export function useConceptProposals(from: string | null) {
  const items = shallowRef<Listed[] | null>(null);
  const facts = shallowRef<ProposalFacts>({ documents: {}, granularities: [], labels: {} });
  const next = ref<string | null>(null);
  const start = ref(from);
  /** The key the page loaded last begins past: where a reload of the browser goes on. */
  const place = ref(from);
  /** Nothing came at all; or what is shown may be old, or goes on, and did not come. */
  const failure = ref<Notice | null>(null);
  const partial = ref<{ notice: Notice; retry: () => Promise<void> } | null>(null);
  /** The account is no editor's (any more): no retry changes it. */
  const closed = ref(false);
  const loadingMore = ref(false);
  let serial = 0;
  let asked = 0;
  let current = false;
  let queue: Promise<void> = Promise.resolve();

  function enqueue(task: () => Promise<void>): Promise<void> {
    queue = queue.then(task);
    return queue;
  }

  // --- the keyboard ---

  function focusAt(at: number): void {
    const key = items.value?.[at]?.key;
    document.getElementById(key === undefined ? LIST_ID : headingId(key))?.focus();
  }

  /** The place of the entry that holds the keyboard; -1: none does. */
  function focusedAt(): number {
    return (items.value ?? []).findIndex(({ key }) => document.getElementById(headingId(key))?.closest("article")?.contains(document.activeElement));
  }

  /** Shows `now`; the keyboard, at the entry `at` before, goes on where that went. */
  async function show(now: Listed[], at = focusedAt()): Promise<void> {
    items.value = now;
    await nextTick();
    if (at >= 0 && focusIsFree()) focusAt(at);
  }

  // --- reading ---

  /** The groups as entries, each under the key of the entry before that shares most proposals with it. */
  function entriesOf(groups: ProposalGroup[]): Listed[] {
    const byProposal = new Map(groups.flatMap((group) => group.proposals.map((one) => [one.id, group] as const)));
    const keys = new Map<ProposalGroup, string>();
    for (const { key, group } of items.value ?? []) {
      const shared = new Map<ProposalGroup, number>();
      for (const { id } of group.proposals) {
        const now = byProposal.get(id);
        if (now && !keys.has(now)) shared.set(now, (shared.get(now) ?? 0) + 1);
      }
      const [closest] = [...shared].sort(([, one], [, other]) => other - one);
      if (closest) keys.set(closest[0], key);
    }
    return groups.map((group) => ({ key: keys.get(group) ?? String(++serial), group }));
  }

  /** From the start on: a page at least, as many as are shown, and - `whole` - past the last shown and `sought`. */
  async function readAgain(whole: boolean, sought?: string): Promise<ProposalPage> {
    const before = whole ? (items.value ?? []) : [];
    const want = Math.max(PAGE, before.length);
    const last = keyOf(before[before.length - 1]?.group);
    const all: ProposalPage = { groups: [], next: start.value, documents: {}, granularities: [], labels: {} };
    let missing: boolean;
    do {
      const limit = Math.min(MOST_ASKED, Math.max(PAGE, want - all.groups.length));
      const page = await listProposals({ after: all.next, limit });
      all.groups.push(...page.groups);
      Object.assign(all.documents, page.documents);
      Object.assign(all.labels, page.labels);
      all.granularities = page.granularities;
      all.next = page.next;
      missing = all.groups.length < want || (all.next ?? "") < last || (sought !== undefined && !holds(all.groups, sought));
    } while (all.next !== null && missing);
    return all;
  }

  const holds = (groups: ProposalGroup[], proposal: string) => groups.some((group) => group.proposals.some(({ id }) => id === proposal));

  /** Reads the list again; whether it is as the server has it, once no reading is left to wait for. */
  async function reload({ whole = true, sought }: { whole?: boolean; sought?: string } = {}): Promise<boolean> {
    const mine = ++asked;
    void enqueue(async () => {
      if (mine !== asked) return; // a later one reads it all
      try {
        const all = await readAgain(whole, sought);
        if (mine !== asked) return;
        current = true;
        failure.value = partial.value = null;
        facts.value = all;
        next.value = all.next;
        await show(entriesOf(all.groups));
      } catch (error) {
        if (mine !== asked) return;
        current = false;
        closed.value = error instanceof ApiError && error.code === "not_editor";
        if (items.value === null) failure.value = failureNotice(error, t("conceptReview.list.loadFailed"));
        else partial.value = { notice: failureNotice(error, t("conceptReview.list.reloadFailed")), retry };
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

  /** The next page below, the keyboard to its first entry. */
  async function more(): Promise<void> {
    if (loadingMore.value) return;
    loadingMore.value = true;
    const from = document.activeElement;
    await enqueue(async () => {
      const after = next.value;
      if (after === null) return;
      try {
        const page = await listProposals({ after, limit: PAGE });
        // the rest of a group decided on in part comes once more, further on
        const kept = (items.value ?? []).filter(({ group }) => !group.proposals.some(({ id }) => holds(page.groups, id)));
        const shown = kept.length;
        const entries = entriesOf(page.groups);
        facts.value = {
          documents: { ...facts.value.documents, ...page.documents },
          granularities: page.granularities,
          labels: { ...facts.value.labels, ...page.labels },
        };
        partial.value = null;
        place.value = after;
        next.value = page.next;
        await show([...kept, ...entries]);
        if (document.activeElement === from || focusIsFree()) focusAt(shown);
      } catch (error) {
        partial.value = { notice: failureNotice(error, t("conceptReview.list.moreFailed")), retry: more };
      }
    });
    loadingMore.value = false;
  }

  /** From the first proposal on; `whole`: as far as it is shown, where something typed would go. */
  async function fromStart(whole: boolean): Promise<void> {
    start.value = place.value = null;
    await reload({ whole });
    if (focusIsFree()) focusAt(-1);
  }

  /** The entry goes, decided on. */
  async function remove(key: string): Promise<void> {
    const before = items.value ?? [];
    const at = before.findIndex((item) => item.key === key);
    if (at < 0) return;
    // a press of the mouse leaves no keyboard on the button in some browsers
    const here = focusIsFree() || focusedAt() === at;
    await show(before.filter((item) => item.key !== key), here ? at : -1);
  }

  /** The keyboard to the entry of the proposal `id`, read from the start where it is not shown; whether there is one. */
  async function find(id: string): Promise<boolean> {
    const at = () => (items.value ?? []).findIndex(({ group }) => holds([group], id));
    if (at() < 0) {
      start.value = place.value = null;
      await reload({ sought: id });
    }
    if (at() < 0) return false;
    focusAt(at());
    return true;
  }

  return {
    items,
    facts,
    failure,
    partial,
    closed,
    loadingMore,
    place,
    begun: computed(() => start.value !== null),
    further: computed(() => next.value !== null),
    has: (key: string) => (items.value ?? []).some((item) => item.key === key),
    reload,
    retry,
    more,
    fromStart,
    remove,
    find,
  };
}

export type ConceptProposals = ReturnType<typeof useConceptProposals>;
