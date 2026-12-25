// What an account does with its batch (BatchView.vue): it releases the costs, has the failed sources tried again, or
// cancels. It is money, so nothing is guessed: whatever goes wrong - an answer lost, a refusal, which may be the
// browser's repeat of a request that went through - the batch is read again before anything is said. Where it cannot
// be read either, the page says it does not know, and offers no second press until it does.
import { nextTick, ref, watch } from "vue";

import { ApiError, cancelBatch, releaseBatch, retryBatch, type BatchDetail, type BatchProposal, type BatchRelease } from "@/api";
import { answerLost } from "@/answerLost";
import type { BatchPageState } from "@/batchPage";
import { refusedFor } from "@/batchCosts";
import { capText } from "@/batchWords";
import { focusIsFree } from "@/focusRescue";
import { t } from "@/i18n/de";
import type { Notice } from "@/notice";
import { startNotice } from "@/startNotice";

interface Action {
  send: () => Promise<BatchDetail>;
  /** Whether the batch, read again, shows it was done. */
  isDone: (now: BatchDetail, before: BatchDetail) => boolean;
  done: string;
  failed: string;
  /** No answer, and it is not done as yet: it may be under way. */
  notYet: string;
  unknown: string;
  /** What is so where somebody else did it, otherwise, meanwhile; nothing where nobody did. */
  instead?: (now: BatchDetail, before: BatchDetail) => string;
  /** The cap sent. */
  cap?: number;
}

/** The proposal a refusal for changed figures brings along. */
function movedTo(error: unknown): BatchProposal | null {
  if (!(error instanceof ApiError) || error.code !== "figures_changed") return null;
  const { tokens, rest_tokens, price } = error.details;
  return typeof tokens === "number" && typeof rest_tokens === "number" && typeof price === "string" ? { tokens, rest_tokens, price } : null;
}

/** The most its account can pay for the batch. */
const mostOf = ({ spending, account_tokens_left: left }: BatchDetail): number => (left === null ? Infinity : spending.spent_tokens + left);

/**
 * Whether the batch, no longer to be released, was released since: it runs, has another cap, or ended with more spent
 * than was spent and held. It may as well have ended by itself, with nothing left to read.
 */
function releasedSince({ state, spending: now }: BatchDetail, { spending: was }: BatchDetail): boolean {
  if (now.cap_tokens === null) return false;
  const other = now.cap_tokens !== was.cap_tokens;
  return state === "running" || (state === "held" && other) || (state === "done" && (other || now.spent_tokens > was.spent_tokens + was.reserved_tokens));
}

export function useBatchActions(page: BatchPageState, heading: () => HTMLElement | null) {
  const { batch } = page;
  const busy = ref(false);
  const problem = ref<Notice | null>(null);
  /** Neither done nor not. */
  const unknown = ref(false);
  /** The least cap the server takes, where the one sent was less. */
  const leastCap = ref<number | null>(null);

  /** What is said is of the release; and a refusal, of the figures it was sent with: it goes as they change. */
  let ofRelease = false;
  let ofFigures = false;

  // read anew, it is known; and what was refused in another state says nothing of this one
  watch(batch, (now, before) => {
    if (busy.value) return;
    const others = ofFigures && now !== null && before !== null && refusedFor(now) !== refusedFor(before);
    if (unknown.value || others || now?.state !== before?.state) problem.value = null;
    unknown.value = false;
  });

  async function failedOf(error: unknown, before: BatchDetail, action: Action): Promise<void> {
    const read = await page.look();
    if (read && action.isDone(read.now, before)) return page.takeRead(read.now, read.of, action.done);
    const moved = movedTo(error);
    if (read) page.takeRead(read.now, read.of);
    else if (moved && batch.value) page.take({ ...batch.value, proposal: moved });
    const least = error instanceof ApiError && error.code === "cap_too_low" ? error.details.least_tokens : null;
    if (typeof least === "number") {
      // the budget the cap came from is another by now: the field proposes one that is taken
      if (read && action.cap === mostOf(before) && mostOf(read.now) >= least) {
        ofFigures = true;
        problem.value = { text: t("batches.release.budgetMoved"), failed: true };
      } else leastCap.value = least;
      return;
    }
    const instead = read && action.instead?.(read.now, before);
    if (instead) {
      problem.value = { text: instead, failed: true };
      return;
    }
    const lost = answerLost(error);
    ofFigures = ofRelease && !lost;
    unknown.value = lost && read === null;
    const stands = !read || read.now.state === before.state ? action.notYet : t("refusals.not_ready");
    problem.value = startNotice(error, action.failed, unknown.value ? action.unknown : stands);
    // on its way for longer than the reading: looked for once more
    if (lost) page.schedule();
  }

  async function act(action: Action): Promise<void> {
    const before = batch.value;
    if (busy.value || !before) return; // the buttons stay focusable while busy, so they can be pressed again
    busy.value = true;
    problem.value = null;
    ofRelease = action.cap !== undefined;
    ofFigures = false;
    unknown.value = false;
    leastCap.value = null;
    try {
      page.takeAnswer(await action.send(), action.done);
    } catch (error) {
      await failedOf(error, before, action);
    }
    await nextTick();
    busy.value = false;
    // the button pressed went with how the batch stood
    if (focusIsFree()) heading()?.focus();
  }

  /** The reader goes on with the form: what was said of the release before is read. */
  function goOn(): void {
    if (ofRelease && !busy.value) problem.value = null;
  }

  const release = (consent: BatchRelease): Promise<void> =>
    act({
      cap: consent.cap_tokens,
      send: () => releaseBatch(batch.value?.id ?? "", consent),
      // held again with the cap just sent, too, it was released; with the cap it had before, nobody can tell
      isDone: (now, before) => now.spending.cap_tokens === consent.cap_tokens && releasedSince(now, before),
      done: t("batches.release.released"),
      failed: t("batches.release.failed"),
      notYet: t("batches.release.notYet"),
      unknown: t("batches.release.unknown"),
      instead: (now, before) => {
        if (releasedSince(now, before)) return t("batches.release.elsewhere", { cap: capText(now.spending.cap_tokens ?? 0) });
        return now.state === "done" ? t("batches.release.endedItself") : "";
      },
    });

  const retry = (): Promise<void> =>
    act({
      send: () => retryBatch(batch.value?.id ?? ""),
      isDone: (now, before) => now.state === "preparing" || now.counts.failed < before.counts.failed,
      done: t("batches.page.retried"),
      failed: t("batches.page.retryFailed"),
      notYet: t("batches.page.retryNotYet"),
      unknown: t("batches.page.retryUnknown"),
    });

  const cancel = (): Promise<void> =>
    act({
      send: () => cancelBatch(batch.value?.id ?? ""),
      isDone: (now) => now.state === "cancelled",
      done: "",
      failed: t("batches.page.cancelFailed"),
      notYet: t("batches.page.cancelNotYet"),
      unknown: t("batches.page.cancelUnknown"),
    });

  return { busy, problem, unknown, leastCap, goOn, release, retry, cancel };
}
