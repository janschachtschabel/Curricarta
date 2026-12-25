// What a batch costs, in sentences (BatchRelease.vue, BatchView.vue): what is still to come, how much that is of what
// the account has left - the one measure somebody has who knows no token; the app knows no price in money -, and what a
// cancel leaves to pay.
import type { BatchDetail } from "@/api";
import { openCount, percentText, rangeText, tokensText } from "@/batchWords";
import { t } from "@/i18n/de";

/** Whether nothing of it is read any more: what it would have cost is of no use. */
export const isOver = ({ state }: BatchDetail): boolean => state === "done" || state === "cancelled";

/** What is still to be read costs; nothing where no source is reckoned. */
export function figuresText(batch: BatchDetail): string {
  const { estimate, account_tokens_left: left, mine } = batch;
  const count = openCount(batch) - estimate.sources_without - estimate.sources_read_since;
  if (count <= 0 || estimate.unfavourable_tokens === 0) return "";
  const cost = { tokens: rangeText(estimate.expected_tokens, estimate.unfavourable_tokens), count };
  if (!mine) return t("batches.release.figuresOfAnother", cost);
  return left === null ? t("batches.release.figuresNoLimit", cost) : t("batches.release.figures", { ...cost, left: tokensText(left, "left") });
}

/** The same as a share of what the paying account has left; nothing for another, without a limit, or where it is more. */
export function shareText({ estimate, account_tokens_left: left, mine }: BatchDetail): string {
  const { expected_tokens: from, unfavourable_tokens: to } = estimate;
  if (!mine || !left || from > left || to === 0) return "";
  const [low, high] = [from, to].map((tokens) => Math.ceil((100 * tokens) / left));
  if (to > left) return t("batches.release.shareAtLeast", { share: percentText(low) });
  return t("batches.release.share", { share: low === high ? percentText(high) : t("batches.range", { from: low, to: percentText(high) }) });
}

/** What requests under way may still cost: one cut off is booked at what is held for it. Nothing where none is held. */
export function heldTokensText({ spending: { reserved_tokens: held } }: BatchDetail): string {
  return held > 0 ? t("batches.page.cancelHeld", { held: tokensText(held) }) : "";
}

/**
 * What a cancel now leaves to pay: what was spent, and, while it runs, what is asked just now. That is always said: the
 * batch was read up to ten seconds ago, so the figure held then may be none yet, or less than it is.
 */
export function cancelText({ state, spending, counts }: BatchDetail): string {
  const [spent, held] = [spending.spent_tokens, spending.reserved_tokens];
  if (state !== "running" && !counts.extracting && !held) {
    return spent ? t("batches.page.cancelSpent", { spent: tokensText(spent) }) : t("batches.page.cancelNothing");
  }
  return [
    spent ? t("batches.release.spentWithoutCap", { spent: tokensText(spent) }) : "",
    t("batches.page.cancelUnderWay"),
    held ? t("batches.page.cancelLast", { held: tokensText(held) }) : "",
  ]
    .filter(Boolean)
    .join(" ");
}

/** What a refusal of the release was said for: with another proposal, price or budget it holds no longer. */
export function refusedFor({ proposal, spending, account_tokens_left: left }: BatchDetail): string {
  return [proposal?.tokens, proposal?.rest_tokens, proposal?.price, spending.spent_tokens, left].join("|");
}
