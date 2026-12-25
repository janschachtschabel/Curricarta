// A batch of sources in words (backend app/domain/batches.py, app/api/batch_answers.py): its state, what it costs in
// weighted tokens - never as money, which the app does not know -, and where each of its sources stands, with the
// reasons the fetch, the conversion and the reading have already.
import type { Batch, BatchDetail, BatchHeldCode, BatchItem, BatchState, BatchWaits } from "@/api";
import { fetchFailureText } from "@/fetchWords";
import { LOCALE, messages, momentFormat, t } from "@/i18n/de";
import { isJobFailureCode } from "@/jobMessages";
import { refusalText } from "@/refusals";

const NBSP = "\u00a0";
const wholeFormat = new Intl.NumberFormat(LOCALE);
const shortFormat = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 });
/** The largest cap the backend takes (app/api/usage.py, MAX_LIMIT). */
const MOST_TOKENS = 10 ** 15;

type Side = "cost" | "left";

/** A figure and its unit; to a tenth of a million, a cost never said smaller than it is, nor what is left larger. */
function parts(count: number, side: Side): [figure: string, unit: string] {
  const round = side === "cost" ? Math.ceil : Math.floor;
  const tenths = round(count / 100_000);
  if (count < 1_000_000) return [wholeFormat.format(count), ""];
  if (tenths < 10_000) return [shortFormat.format(tenths / 10), t("batches.units.million")];
  return [shortFormat.format(round(count / 100_000_000) / 10), t("batches.units.billion")];
}

export function tokensText(count: number, side: Side = "cost"): string {
  return parts(count, side).filter(Boolean).join(NBSP);
}

/** "9 bis 20 Mio.": the unit once where both have it. */
export function rangeText(from: number, to: number): string {
  const [low, high] = [parts(from, "cost"), parts(to, "cost")];
  if (low.join() === high.join()) return t("batches.about", { count: tokensText(to) });
  return t("batches.range", { from: low[1] === high[1] ? low[0] : low.filter(Boolean).join(NBSP), to: high.filter(Boolean).join(NBSP) });
}

/** A whole per cent. */
export function percentText(count: number): string {
  return `${count}${NBSP}%`;
}

/** A cap as it stands in its field: every digit, in groups. */
export function capText(count: number): string {
  return wholeFormat.format(count);
}

/** The cap typed: a whole number, its thousands in groups or not; null for anything else - "20,5" is no twenty. */
export function capOf(typed: string): number | null {
  const text = typed.trim();
  if (!/^(\d+|\d{1,3}([.\s]\d{3})+)$/.test(text)) return null;
  const count = Number(text.replace(/[.\s]/g, ""));
  return count >= 1 && count <= MOST_TOKENS ? count : null;
}

/** What a token weighs, by the price the figures were reckoned for: "provider|model|cached|answer"; none for another form. */
export function priceText(price: string): string {
  const [, model, cached, answer, ...more] = price.split("|");
  const weights = [cached, answer].map((weight) => (weight ? Number(weight) : NaN));
  if (!model || more.length || weights.some(Number.isNaN)) return "";
  if (weights.every((weight) => weight === 1)) return t("batches.priceEven", { model });
  const [cachedText, answerText] = weights.map((weight) => new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 4 }).format(weight));
  return t("batches.price", { model, cached: cachedText, answer: answerText });
}

/** Sources not at their end. */
export function openCount({ counts }: Pick<Batch, "counts">): number {
  return sourceCount({ counts }) - endedCount({ counts });
}

function endedCount({ counts }: Pick<Batch, "counts">): number {
  return counts.done + counts.failed + counts.skipped;
}

function sourceCount({ counts }: Pick<Batch, "counts">): number {
  return Object.values(counts).reduce((sum, count) => sum + count, 0);
}

/** Which sources are not read, and will not be as it stands: "4 gescheitert, 1 übersprungen"; nothing where there is none. */
function leftOutText({ counts }: Pick<Batch, "counts">): string {
  const { failed, skipped } = counts;
  return [failed && t("batches.failedCount", { count: failed }), skipped && t("batches.skippedCount", { count: skipped })].filter(Boolean).join(", ");
}

/** How far it is: while it prepares, what is prepared; then, what is read. What is neither is named beside it. */
export function farOf({ state, counts }: Pick<Batch, "state" | "counts">): { done: number; total: number; words: string } {
  const total = sourceCount({ counts });
  const preparing = state === "preparing";
  const done = counts.done + (preparing ? counts.prepared : 0);
  const words = t(preparing ? "batches.prepared" : "batches.read", { done, total });
  return { done, total, words: [words, leftOutText({ counts })].filter(Boolean).join("; ") };
}

/** The pill by what the state means (style.css, .status-badge). */
const TONE: Record<BatchState, string> = {
  preparing: "info",
  ready: "warning",
  running: "info",
  held: "warning",
  done: "success",
  cancelled: "neutral",
};

/** Nothing is left to read: the server ends it within moments, without a release. */
export function endsItself(batch: Batch | BatchDetail): boolean {
  return "waits_for" in batch && batch.waits_for?.code === "nothing_to_read" && (batch.state === "ready" || batch.state === "held");
}

/** Its pill. The server calls it ready while a source still waits for its host: no release is possible then. */
export function badgeOf(batch: Batch | BatchDetail): { words: string; tone: string } {
  const releasable = "proposal" in batch ? batch.proposal !== null : openCount(batch) === batch.counts.prepared;
  if (endsItself(batch)) return { words: t("batches.endsItself"), tone: "info" };
  if (batch.state === "held" && batch.held_code === "model_failing") return { words: t("batches.modelFailing"), tone: TONE.held };
  if (batch.state === "ready" && !releasable) return { words: t("batches.notReadyYet"), tone: "info" };
  return { words: messages.batches.states[batch.state], tone: TONE[batch.state] };
}

export function heldText(code: BatchHeldCode | null): string {
  return code ? t(`batches.held.${code}`) : t("batches.sentences.held");
}

/** How the batch stands, in a sentence. */
export function stateText({ state, held_code, counts }: Pick<Batch, "state" | "held_code" | "counts">): string {
  if (state === "held") return heldText(held_code);
  if (state === "done" && counts.failed) return t("batches.sentences.doneSomeFailed", { count: counts.failed });
  const leftOut = state === "ready" ? leftOutText({ counts }) : "";
  return [t(`batches.sentences.${state}`), leftOut && t("batches.sentences.leftOut", { what: leftOut })].filter(Boolean).join(" ");
}

/** Why the costs cannot be consented to yet, and until when where that is known; `resting`: the sources that wait. */
export function waitsText({ code, rests_until }: BatchWaits, resting: number): string {
  if (code === "host_rests") {
    const count = Math.max(1, resting);
    return rests_until ? t("batches.hostRestsUntil", { count, moment: momentFormat.format(new Date(rests_until)) }) : t("batches.waits.host_rests", { count });
  }
  return t(`batches.waits.${code}`);
}

/** Why a source failed, was skipped or waits, or what its estimate is less; nothing without a code. */
export function itemText({ state, code, wait_until }: Pick<BatchItem, "state" | "code" | "wait_until">): string {
  if (!code) return "";
  if (code === "host_resting" && state === "waiting") {
    return wait_until ? t("batches.itemWaitsUntil", { moment: momentFormat.format(new Date(wait_until)) }) : t("batches.itemWaits");
  }
  if (Object.hasOwn(messages.batches.codes, code)) return t(`batches.codes.${code}`);
  if (isJobFailureCode(code)) return fetchFailureText(code);
  return refusalText(code) ?? t("batches.codes.unexpected");
}
