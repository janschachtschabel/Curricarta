import { type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api";
import { ApiError, type BatchDetail } from "@/api";
import { t } from "@/i18n/de";

import { describeViolations, violations } from "./axe";
import { batchOf, countsOf, heldOf, itemOf, runningOf } from "./batchFixtures";
import { beginBatchPage, endBatchPage, openBatch, press, said, settle } from "./batchPage";

const MIO = 1_000_000;
const costs = (wrapper: VueWrapper) => wrapper.get("section.release").text();
const estimate = (changes: Partial<BatchDetail["estimate"]>) => ({ estimate: { ...batchOf().estimate, ...changes } });

beforeEach(() => beginBatchPage());
afterEach(endBatchPage);

describe("what a batch costs, to somebody who knows no token", () => {
  it.each([
    [60 * MIO, "Das sind etwa 15 bis 34\u00a0% deines restlichen Kontingents."],
    [20 * MIO, "Das sind etwa 45 bis 100\u00a0% deines restlichen Kontingents."],
    [12 * MIO, "Voraussichtlich sind das mindestens etwa 75\u00a0% deines restlichen Kontingents."],
    [9_000 * MIO, "Das sind etwa 1\u00a0% deines restlichen Kontingents."],
  ])("is a share of what is left: of %s", async (left, words) => {
    const wrapper = await openBatch(batchOf({ account_tokens_left: left }));
    expect(wrapper.get("#batch-figures").text()).toContain(words);
  });

  it.each([
    ["none is left", batchOf({ account_tokens_left: 5 * MIO })],
    ["there is no limit", batchOf({ account_tokens_left: null })],
    ["another pays", batchOf({ mine: false })],
  ])("is no share where %s", async (_why, batch) => {
    expect(costs(await openBatch(batch))).not.toMatch(/restlichen|%/);
  });

  it("says a budget that is certainly too small to be so, and offers to read again", async () => {
    const wrapper = await openBatch(batchOf({ account_tokens_left: 5 * MIO }));
    expect(costs(wrapper)).toContain(t("batches.release.surelyNotEnough"));
    expect(costs(wrapper)).not.toContain(t("batches.release.notEnough"));
    expect(wrapper.find("[data-test=reload]").exists()).toBe(true);
  });

  it("counts what was spent where it says so, and says it once", async () => {
    // 14 spent, 1 left, 2 more expected
    const wrapper = await openBatch(heldOf({ account_tokens_left: 1 * MIO }));
    expect(costs(wrapper)).toContain(t("batches.release.surelyNotEnough"));
    expect(wrapper.find("#batch-cap-short").exists()).toBe(false);
  });

  it("is no share where nothing more is expected", async () => {
    const wrapper = await openBatch(batchOf(estimate({ expected_tokens: 0, unfavourable_tokens: 0 })));
    expect(costs(wrapper)).not.toContain("%");
  });

  it("says of a cap below the expected costs that the batch will halt, and takes it", async () => {
    const release = vi.spyOn(api, "releaseBatch").mockResolvedValue(runningOf());
    const wrapper = await openBatch(heldOf());
    expect(wrapper.find("#batch-cap-short").exists()).toBe(false);
    // 14 spent, 2 more expected
    await wrapper.get("#batch-cap").setValue("16.000.000");
    expect(wrapper.find("#batch-cap-short").exists()).toBe(false);
    await wrapper.get("#batch-cap").setValue("15.999.999");
    expect(wrapper.get("#batch-cap-short").text()).toContain(t("batches.release.capShort"));
    expect(wrapper.get("#batch-cap").attributes("aria-describedby")).toContain("batch-cap-short");
    await press(wrapper, "release");
    expect(release.mock.calls[0][1].cap_tokens).toBe(15_999_999);
  });

  it("names what is proposed though another cap is typed, and why it is more than the figure above", async () => {
    const wrapper = await openBatch(batchOf());
    await wrapper.get("#batch-cap").setValue("7000000");
    expect(wrapper.get("#batch-cap-hint").text()).toContain("Vorgeschlagen sind 21.000.000");
    expect(wrapper.get("#batch-cap-hint").text()).toContain("Spielraum");
  });

  it("says no two limits against each other where the budget is less than the smallest source needs", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(new ApiError("server", 422, "cap_too_low", undefined, { least_tokens: 225_885 }));
    const wrapper = await openBatch(batchOf({ account_tokens_left: 67_308 }));
    await press(wrapper, "release");
    const words = wrapper.get("#batch-cap-error").text();
    expect(wrapper.get("#batch-cap").attributes("aria-describedby")).toContain("batch-cap-error");
    expect(words).toContain(t("batches.release.budgetTooSmall", { count: "225.885", most: "67.308" }));
    expect(wrapper.find("[data-test=reload]").exists()).toBe(true);
  });
});

describe("sources the figures do not hold", () => {
  it("read by somebody else since are named, and cost nothing", async () => {
    const wrapper = await openBatch(batchOf(estimate({ sources_read_since: 3 })));
    expect(wrapper.get("#batch-figures").text()).toContain("für 45 Quellen");
    expect(wrapper.get("#batch-read-since").text()).toContain("3 Quellen sind inzwischen");
    expect(wrapper.get("[data-test=release]").attributes("aria-describedby")).toContain("batch-read-since");
  });

  it("all read since leave no figure, and the page looks for the batch's end", async () => {
    const all = { ...estimate({ expected_tokens: 0, unfavourable_tokens: 0, sources_read_since: 48 }), proposal: null };
    const done = batchOf({ state: "done", counts: countsOf({ skipped: 48 }), proposal: null });
    const wrapper = await openBatch(batchOf({ ...all, waits_for: { code: "nothing_to_read", rests_until: null } }), done);
    expect(wrapper.find("#batch-figures").exists()).toBe(false);
    expect(wrapper.get("#batch-read-since").text()).toContain("48 Quellen");
    await vi.advanceTimersByTimeAsync(10_000);
    expect(api.getBatch).toHaveBeenCalledTimes(2);
    // nothing is open any more
    await vi.advanceTimersByTimeAsync(60_000);
    expect(api.getBatch).toHaveBeenCalledTimes(2);
  });

  it("not reckoned yet are missing in no number where there is none", async () => {
    const wrapper = await openBatch(
      batchOf({ state: "preparing", counts: countsOf({ converting: 4 }), proposal: null, ...estimate({ sources_without: 4 }) }),
    );
    expect(wrapper.get("#batch-without").text()).toBe("4 Quellen sind noch nicht geschätzt.");
  });

  it("begun already count by their rest, and in the list as a whole", async () => {
    const wrapper = await openBatch(runningOf({ items: [itemOf(1, { state: "extracting", document_id: "d1" }), itemOf(2)] }));
    expect(costs(wrapper)).toContain(t("batches.release.restOnly"));
    const rows = wrapper.findAll("tbody tr");
    expect(rows[0].text()).toContain("ganze Quelle: 200.000 bis 400.000");
    expect(rows[1].text()).not.toContain("ganze Quelle");
  });
});

describe("the costs of a batch cancelled", () => {
  const cancelled = { state: "cancelled" as const, proposal: null, counts: countsOf({ prepared: 2, skipped: 46 }) };

  it("announce nothing more to come", async () => {
    const wrapper = await openBatch(runningOf({ ...cancelled, ...estimate({ sources_begun_before: 1, sources_without: 1 }) }));
    expect(costs(wrapper)).toContain("Ausgegeben sind 3\u00a0Mio.");
    expect(costs(wrapper)).not.toMatch(/Voraussichtlich|brich den Stapel ab|noch nicht geschätzt/);
  });

  it("are no empty heading where nothing was spent", async () => {
    expect((await openBatch(batchOf(cancelled))).find("section.release").exists()).toBe(false);
  });

  it.each([
    ["nothing was asked", batchOf(), "Bisher ist nichts ausgegeben."],
    ["nothing is under way", heldOf(), "Ausgegeben sind bisher 14\u00a0Mio. gewichtete Token; mehr kommt nicht dazu."],
    ["a request is not answered yet", heldOf({ spending: { ...heldOf().spending, reserved_tokens: 1 } }), "Was schon gefragt ist, wird noch bezahlt."],
    ["a source is being read", heldOf({ counts: countsOf({ prepared: 9, extracting: 1 }) }), "Was schon gefragt ist, wird noch bezahlt."],
    ["something is asked", runningOf(), "Was schon gefragt ist, wird noch bezahlt."],
  ])("are said beforehand as they are where %s", async (_when, batch, words) => {
    const wrapper = await openBatch(batch);
    expect(wrapper.get("#batch-cancel-hint").text()).toBe(words);
    await press(wrapper, "cancel-batch");
    expect(wrapper.get("[role=dialog]").text()).toContain(words);
  });
});

describe("costs released already, from elsewhere", () => {
  it("are said, up to which cap, and that the one typed does not hold", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(new ApiError("server", 409, "not_ready", undefined, { state: "running" }));
    const wrapper = await openBatch(batchOf(), runningOf({ spending: { ...runningOf().spending, cap_tokens: 5 * MIO } }));
    await press(wrapper, "release");
    const words = wrapper.get("[data-test=batch-problem]").text();
    expect(words).toBe(t("batches.release.elsewhere", { cap: "5.000.000" }));
    expect(words).not.toContain(t("batches.release.failed"));
  });

  it("are not said to be released where the batch was cancelled there", async () => {
    vi.spyOn(api, "releaseBatch").mockRejectedValue(new ApiError("server", 409, "not_ready"));
    const wrapper = await openBatch(heldOf(), heldOf({ state: "cancelled", held_code: null, proposal: null }));
    await press(wrapper, "release");
    expect(wrapper.get("[data-test=batch-problem]").text()).toContain(t("batches.release.failed"));
  });
});

describe("a page that lay in the background", () => {
  it("is read again as it comes to the front, once, though nothing of the batch moves", async () => {
    const wrapper = await openBatch(heldOf(), runningOf());
    window.dispatchEvent(new Event("focus"));
    document.dispatchEvent(new Event("visibilitychange"));
    await vi.advanceTimersByTimeAsync(0);
    expect(api.getBatch).toHaveBeenCalledTimes(2);
    expect(said(wrapper)).toBe(t("batches.sentences.running"));
    settle(2000);
    wrapper.unmount();
    window.dispatchEvent(new Event("focus"));
    expect(api.getBatch).toHaveBeenCalledTimes(2);
  });

  it("is not read as it goes there", async () => {
    await openBatch(heldOf());
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    document.dispatchEvent(new Event("visibilitychange"));
    expect(api.getBatch).toHaveBeenCalledTimes(1);
  });
});

it("leaves axe nothing to find with every hint shown", async () => {
  const wrapper = await openBatch(batchOf({ account_tokens_left: 12 * MIO, ...estimate({ sources_read_since: 2, sources_without: 1, sources_begun_before: 1 }) }));
  await wrapper.get("#batch-cap").setValue("1000");
  const html = document.body.innerHTML;
  vi.useRealTimers();
  expect(describeViolations(await violations(html))).toBe("");
});
