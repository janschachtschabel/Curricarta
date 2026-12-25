// What an account does with its batch (BatchView.vue): it releases the costs, has the failed sources tried again, or
// cancels. It is money, so nothing is guessed: whatever goes wrong - an answer lost, a refusal, which may be the
// browser's repeat of a request that went through - the batch is read again before anything is said. Where it cannot
// be read either, the page says it does not know, and offers no second press until it does.
import { nextTick, ref, watch } from "vue";

import { ApiError, cancelBatch, releaseBatch, retryBatch, type BatchDetail, type BatchProposal, type BatchRelease } from "@/api";
import { answerLost } from "@/answerLost";
import type { BatchPageState } from "@/batchPage";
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
}

/** The proposal a refusal for changed figures brings along. */
function movedTo(error: unknown): BatchProposal | null {
  if (!(error instanceof ApiError) || error.code !== "figures_changed") return null;
  const { tokens, rest_tokens, price } = error.details;
  return typeof tokens === "number" && typeof rest_tokens === "number" && typeof price === "string" ? { tokens, rest_tokens, price } : null;
}

export function useBatchActions(page: BatchPageState, heading: () => HTMLElement | null) {
  const { batch } = page;
  const busy = ref(false);
  const problem = ref<Notice | null>(null);
  /** Neither done nor not. */
  const unknown = ref(false);
  /** The least cap the server takes, where the one sent was less. */
  const leastCap = ref<number | null>(null);

  // read anew, it is known; and what was refused in another state says nothing of this one
  watch(batch, (now, before) => {
    if (busy.value) return;
    if (unknown.value || now?.state !== before?.state) problem.value = null;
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
      leastCap.value = least;
      return;
    }
    const instead = read && action.instead?.(read.now, before);
    if (instead) {
      problem.value = { text: instead, failed: true };
      return;
    }
    const lost = answerLost(error);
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

  const release = (consent: BatchRelease): Promise<void> =>
    act({
      send: () => releaseBatch(batch.value?.id ?? "", consent),
      // held again with the cap just sent, too, it was released; with the cap it had before, nobody can tell
      isDone: (now, before) =>
        now.spending.cap_tokens === consent.cap_tokens &&
        (now.state === "running" || now.state === "done" || (now.state === "held" && before.spending.cap_tokens !== consent.cap_tokens)),
      done: t("batches.release.released"),
      failed: t("batches.release.failed"),
      notYet: t("batches.release.notYet"),
      unknown: t("batches.release.unknown"),
      instead: ({ state, spending: { cap_tokens: cap } }, before) =>
        cap !== null && (state === "running" || state === "done" || (state === "held" && cap !== before.spending.cap_tokens))
          ? t("batches.release.elsewhere", { cap: capText(cap) })
          : "",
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

  return { busy, problem, unknown, leastCap, release, retry, cancel };
}
