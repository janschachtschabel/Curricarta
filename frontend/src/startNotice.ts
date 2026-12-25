// What a page says where a job's start did not go through (plan M4v P2). An answer that stayed away says nothing about
// the start: the job may be running, at the reader's cost. Then `lost` says what to do: `states.startUnknown`, to start
// again, only where the backend gives back or names the job while it waits or runs, and where a start after its end
// does not pay again for what is done - it may run once more: a check or the reading of the catalogue, with no model,
// or an interpretation, which asks about what was left open. Elsewhere words that have the reader look first.
import { isLost } from "@/conceptRefusals";
import { failureNotice, type Notice } from "@/notice";

/**
 * A start's failure: where no answer came, that it may have started; else as failureNotice says it. A server or proxy
 * that failed on the way counts as no answer; what it says - to try again - is left out, as `lost` may say otherwise.
 */
export function startNotice(error: unknown, failed: string, lost: string): Notice {
  return isLost(error) ? { text: lost, failed: true } : failureNotice(error, failed);
}
