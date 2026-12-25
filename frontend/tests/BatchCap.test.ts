import { type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { messages, t } from "@/i18n/de";

import { describeViolations, violations } from "./axe";
import { batchOf, countsOf, heldOf, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, said, settle, wait } from "./batchPage";

const MIO = 1_000_000;
const cap = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>("#batch-cap").element.value;

beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

describe("the cap of a batch", () => {
  it("is not said to hold to the last token: what is asked already is still paid for", async () => {
    const wrapper = await openBatch(heldOf());
    expect(wrapper.text()).not.toMatch(/höchstens 15|Mehr gibt der Stapel nicht aus/);
    expect(wrapper.get("#batch-cap-hint").text()).toContain("ein wenig darüber");
    expect(wrapper.get("[data-test=spent]").text()).toBe("Ausgegeben sind 14\u00a0Mio. gewichtete Token bei einer Obergrenze von 15\u00a0Mio. insgesamt.");
  });

  // typed for the release before, it stood there as if it were proposed
  it("typed once is not proposed at the next release", async () => {
    vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const wrapper = await openBatch(batchOf(), heldOf());
    await wrapper.get("#batch-cap").setValue("15.000.000");
    await press(wrapper, "release");
    await wait(10_000);
    expect(wrapper.get("[data-test=batch-state]").text()).toBe(messages.batches.states.held);
    expect(cap(wrapper)).toBe("20.000.000");
  });

  it("nor where the batch was held again before the page saw it run", async () => {
    const again = heldOf({ spending: { ...heldOf().spending, cap_tokens: 16 * MIO }, proposal: { tokens: 22 * MIO, rest_tokens: 7 * MIO, price: "p" } });
    vi.spyOn(api, "releaseBatch").mockResolvedValue(again);
    const wrapper = await openBatch(heldOf());
    await wrapper.get("#batch-cap").setValue("16.000.000");
    await press(wrapper, "release");
    expect(cap(wrapper)).toBe("22.000.000");
  });
});

describe("a budget that is spent", () => {
  const nothing = batchOf({ account_tokens_left: 0 });

  it("offers no field that takes no number, says who grants more, and reads again on request", async () => {
    const wrapper = await openBatch(nothing, nothing, batchOf());
    expect(wrapper.find("#batch-cap").exists()).toBe(false);
    expect(wrapper.find("[data-test=release]").exists()).toBe(false);
    expect(wrapper.text()).toContain(t("batches.release.budgetSpent"));
    expect(wrapper.text()).not.toContain(t("batches.release.notEnough"));

    await press(wrapper, "reload");
    expect(said(wrapper)).toBe(t("batches.page.readAnew"));
    await press(wrapper, "reload");
    expect(wrapper.find("[data-test=release]").exists()).toBe(true);
    expect(wrapper.find("[data-test=reload]").exists()).toBe(false);
    expect(document.activeElement?.id).toBe("batch-standing");
  });

  it("is not said of a batch held with something left, whose page can be read again", async () => {
    const held = heldOf({ held_code: "no_budget", account_tokens_left: 1 * MIO });
    const wrapper = await openBatch(held, heldOf({ held_code: "no_budget" }));
    expect(wrapper.text()).toContain("reicht für die nächste Quelle nicht");
    expect(wrapper.text()).not.toContain("aufgebraucht");
    expect(cap(wrapper)).toBe("15.000.000");
    await press(wrapper, "reload");
    expect(cap(wrapper)).toBe("20.000.000");
  });

  it("read again says a change of the batch rather than that it was read", async () => {
    const wrapper = await openBatch(nothing, runningOf());
    await press(wrapper, "reload");
    expect(said(wrapper)).toBe(t("batches.sentences.running"));
  });

  it("leaves axe nothing to find", async () => {
    const html = (await openBatch(nothing)).html();
    vi.useRealTimers();
    expect(describeViolations(await violations(html))).toBe("");
  });
});

describe("sources paid for once more that come up while the page is read", () => {
  it.each(["sources_begun_before", "sources_without", "sources_read_since"] as const)("are said, and take no press meant for before: %s", async (what) => {
    const release = vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const moving = { counts: countsOf({ prepared: 47, reckoning: 1 }) };
    const more = batchOf({ ...moving, estimate: { ...batchOf().estimate, [what]: 3 } });
    const wrapper = await openBatch(batchOf(moving), more);
    await wait(10_000);
    expect(said(wrapper)).toContain(t("batches.release.figuresMoved"));
    if (what === "sources_begun_before") expect(said(wrapper)).toContain(t("batches.release.begunBefore", { count: 3 }));
    await press(wrapper, "release");
    expect(release).not.toHaveBeenCalled();
    settle();
    await press(wrapper, "release");
    expect(release).toHaveBeenCalledTimes(1);
  });
});
