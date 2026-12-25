// A batch as its page shows it (BatchView.vue): read with a page of its sources, asked for again while anything of it
// moves, and changed by its account's word - a release, a retry, a cancel (batchActions.ts). What came last holds: an
// answer asked for before is dropped. The page's live region says a change of the batch's state, and nothing of its
// sources one by one.
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";

import { getBatch, type BatchDetail, type BatchItemState } from "@/api";
import { openCount, stateText } from "@/batchWords";
import { t } from "@/i18n/de";
import { mayAskAgain } from "@/jobWatch";
import { sayAnew } from "@/liveRegion";
import { failureNotice, type Notice } from "@/notice";

/** Which of its sources are shown. */
export interface SeenSources {
  state?: BatchItemState;
  offset: number;
}

const POLL_MS = 10_000;
/** A window that comes to the front may say so twice. */
const ONCE_MS = 1000;

/** Whether the batch changes without anybody's word: its sources move, its figures are reckoned anew, or requests are to be booked. */
function moves(batch: BatchDetail): boolean {
  if (batch.spending.reserved_tokens > 0) return true;
  switch (batch.state) {
    case "preparing":
    case "running":
      return true;
    case "ready":
    case "held":
      return openCount(batch) > batch.counts.prepared || (batch.waits_for !== null && openCount(batch) > 0);
    case "cancelled":
      return openCount(batch) > 0;
    case "done":
      return false;
  }
}

/** What is consented to: the proposal, and how many sources are paid for once more, or in no figure. */
const consentedTo = ({ proposal, estimate }: BatchDetail): string =>
  [proposal?.tokens, proposal?.rest_tokens, proposal?.price, estimate.sources_begun_before, estimate.sources_without, estimate.sources_read_since].join("|");

/** What changed of it, in words; nothing where there is nothing to consent to. */
function movedText(before: BatchDetail, now: BatchDetail): string[] {
  if (!before.proposal || !now.proposal || consentedTo(before) === consentedTo(now)) return [];
  const twice = now.estimate.sources_begun_before;
  const more = twice > before.estimate.sources_begun_before;
  return [t("batches.release.figuresMoved"), more ? t("batches.release.begunBefore", { count: twice }) : ""];
}

const ALL_SOURCES: SeenSources = { offset: 0 };

export function useBatchPage(id: string) {
  const batch = shallowRef<BatchDetail | null>(null);
  const loading = ref(true);
  /** Another page of its sources is on its way. */
  const turning = ref(false);
  /** It did not load at all; or its newest state did not come, and what is shown is older. */
  const failure = ref<Notice | null>(null);
  const status = ref("");
  /** What is asked for, and what is shown: the same one, but while another page is on its way. */
  const asked = shallowRef(ALL_SOURCES);
  let shown = ALL_SOURCES;

  let generation = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let left = false;
  let readAt = 0;

  function schedule(): void {
    clearTimeout(timer);
    if (!left) timer = setTimeout(() => void read(), POLL_MS);
  }

  function say(...sentences: string[]): void {
    status.value = sayAnew(status.value, sentences.filter(Boolean).join(" "));
  }

  /**
   * The batch as it stands now; `done`: what the reader's action did, said with it. A page of its sources asked for
   * meanwhile, whose answer this one overtakes, is asked for anew.
   */
  function take(now: BatchDetail, done = ""): void {
    generation += 1;
    clearTimeout(timer);
    const before = batch.value;
    batch.value = now;
    failure.value = null;
    const stands = before !== null && (before.state !== now.state || before.held_code !== now.held_code);
    if (done || stands) say(done, stands ? stateText(now) : "");
    // consented to by who heard the old ones: said, though the state is the same
    else if (before) {
      const moved = movedText(before, now);
      if (moved.length) say(...moved);
    }
    if (asked.value !== shown) return void read();
    turning.value = false;
    if (moves(now)) schedule();
  }

  /** The batch read beside the polling, with the page `of` its sources. */
  function takeRead(now: BatchDetail, of: SeenSources, done = ""): void {
    shown = of;
    take(now, done);
  }

  /** An action's answer brings the first page of all sources: where another is shown, that one is read anew. */
  function takeAnswer(now: BatchDetail, done: string): void {
    const before = batch.value;
    const other = shown.state !== undefined || shown.offset > 0;
    const turned = asked.value !== shown;
    take(other && before ? { ...now, items: before.items, total: before.total, offset: before.offset } : now, done);
    if (other && !turned) void read();
  }

  const ask = ({ state, offset }: SeenSources): Promise<BatchDetail> => getBatch(id, { state, offset });

  /** For an action that failed: how the batch stands, and which of its sources that shows; null: not to be read. */
  async function look(): Promise<{ now: BatchDetail; of: SeenSources } | null> {
    const of = asked.value;
    return ask(of).then((now) => ({ now, of }), () => null);
  }

  async function read(): Promise<void> {
    const mine = ++generation;
    readAt = performance.now();
    clearTimeout(timer);
    const wanted = asked.value;
    loading.value = batch.value === null;
    try {
      const now = await ask(wanted);
      if (left || mine !== generation) return;
      if (!now.items.length && now.total > 0 && wanted.offset > 0) {
        // the sources of the page shown went on to another state: the last there is
        asked.value = { ...wanted, offset: Math.floor((now.total - 1) / now.limit) * now.limit };
        return void (await read());
      }
      takeRead(now, wanted);
    } catch (error) {
      if (left || mine !== generation) return;
      failure.value = failureNotice(error, t(batch.value ? "batches.page.reloadFailed" : "batches.page.loadFailed"));
      asked.value = shown;
      turning.value = false;
      if (batch.value && mayAskAgain(error)) schedule();
    } finally {
      if (mine === generation || batch.value) loading.value = false;
    }
  }

  async function see(wanted: SeenSources): Promise<void> {
    asked.value = wanted;
    turning.value = true;
    await read();
  }

  /** Come to the front: the batch may have gone on in another tab, which a page of one at rest does not ask for. */
  function lookAgain(): void {
    if (batch.value && document.visibilityState === "visible" && performance.now() - readAt >= ONCE_MS) void read();
  }

  onMounted(() => {
    window.addEventListener("focus", lookAgain);
    document.addEventListener("visibilitychange", lookAgain);
    return read();
  });
  onBeforeUnmount(() => {
    left = true;
    window.removeEventListener("focus", lookAgain);
    document.removeEventListener("visibilitychange", lookAgain);
    clearTimeout(timer);
  });

  return { batch, loading, turning, failure, status, asked: computed(() => asked.value), read, see, look, say, take, takeRead, takeAnswer, schedule };
}

export type BatchPageState = ReturnType<typeof useBatchPage>;
