import { type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type BatchDetail } from "@/api";
import { t } from "@/i18n/de";

import { describeViolations, violations } from "./axe";
import { batchOf, countsOf, heldOf, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, settle, wait } from "./batchPage";

const MIO = 1_000_000;
const holding = (batch: BatchDetail, reserved_tokens: number): BatchDetail => ({ ...batch, spending: { ...batch.spending, reserved_tokens } });
const hint = (wrapper: VueWrapper) => wrapper.get("#batch-cancel-hint").text();

beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

const UNDER_WAY = "Anfragen, die gerade laufen, werden noch angerechnet, jede mit dem Höchsten, das sie kosten kann.";

describe("what a cancel still costs", () => {
  const more = `Ausgegeben sind 3\u00a0Mio. gewichtete Token. ${UNDER_WAY} Zuletzt waren das bis zu 180.258 gewichtete Token.`;

  it("is said beside the button and in the question, as much as is held for requests under way", async () => {
    const wrapper = await openBatch(holding(runningOf(), 180_258));
    expect(hint(wrapper)).toBe(more);
    // once, beside the button, while the batch still runs
    expect(wrapper.get("section.release").text()).not.toMatch(/Laufende Anfragen|gerade laufen/);
    await press(wrapper, "cancel-batch");
    expect(wrapper.get("[role=dialog]").text()).toContain(more);
    const html = document.body.innerHTML;
    vi.useRealTimers();
    expect(describeViolations(await violations(html))).toBe("");
  });

  it.each([
    ["it runs", holding(runningOf({ counts: countsOf({ prepared: 41, done: 7 }) }), 0), `Ausgegeben sind 3\u00a0Mio. gewichtete Token. ${UNDER_WAY}`],
    ["it was released just now", runningOf({ spending: { cap_tokens: 21 * MIO, spent_tokens: 0, reserved_tokens: 0, left_tokens: 21 * MIO } }), UNDER_WAY],
    ["a source is being read", heldOf({ counts: countsOf({ prepared: 9, extracting: 1 }) }), `Ausgegeben sind 14\u00a0Mio. gewichtete Token. ${UNDER_WAY}`],
    ["a request is not answered yet", holding(heldOf(), 5000), `Ausgegeben sind 14\u00a0Mio. gewichtete Token. ${UNDER_WAY} Zuletzt waren das bis zu 5.000 gewichtete Token.`],
    ["it stands still", heldOf(), "Ausgegeben sind bisher 14\u00a0Mio. gewichtete Token; mehr kommt nicht dazu."],
    ["nothing was asked", batchOf(), "Bisher ist nichts ausgegeben."],
  ])("names what may come, with a number only where one is known: %s", async (_when, batch, words) => {
    expect(hint(await openBatch(batch))).toBe(words);
  });

  it("is read anew as the question opens", async () => {
    const wrapper = await openBatch(holding(runningOf(), 0), holding(runningOf(), 180_258));
    await press(wrapper, "cancel-batch");
    expect(api.getBatch).toHaveBeenCalledTimes(2);
    expect(wrapper.get("[role=dialog]").text()).toContain(more);
  });

  it("is said in the question though that reading fails", async () => {
    const wrapper = await openBatch(holding(runningOf(), 0), new ApiError("network", 0));
    await press(wrapper, "cancel-batch");
    expect(wrapper.get("[role=dialog]").text()).toContain(UNDER_WAY);
  });

  it("is asked about no more where that reading finds the batch at its end, the keyboard at its standing", async () => {
    const wrapper = await openBatch(runningOf(), batchOf({ state: "done", counts: countsOf({ done: 48 }), proposal: null }));
    await press(wrapper, "cancel-batch");
    expect(wrapper.find("[role=dialog]").exists()).toBe(false);
    expect(document.activeElement?.id).toBe("batch-standing");
  });

  it("is followed after it until nothing is held any more", async () => {
    const cancelled = runningOf({ state: "cancelled", counts: countsOf({ skipped: 48 }) });
    vi.spyOn(api, "cancelBatch").mockResolvedValue(holding(cancelled, 180_258));
    const booked = { ...cancelled, spending: { ...cancelled.spending, spent_tokens: 4 * MIO, reserved_tokens: 0 } };
    const wrapper = await openBatch(runningOf(), runningOf(), booked);
    await press(wrapper, "cancel-batch");
    settle();
    await press(wrapper, "confirm");
    expect(wrapper.get("section.release").text()).toContain(t("batches.page.cancelHeld", { held: "180.258" }));
    await wait(10_000);
    expect(wrapper.get("section.release").text()).toContain("Ausgegeben sind 4\u00a0Mio.");
    expect(wrapper.get("section.release").text()).not.toContain("Laufende Anfragen");
    await wait(60_000);
    expect(api.getBatch).toHaveBeenCalledTimes(3);
  });
});
